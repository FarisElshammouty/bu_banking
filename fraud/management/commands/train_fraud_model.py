"""
Management command to train the fraud detection ML model (Isolation Forest).
Uses existing transaction data or generates synthetic data for demo purposes.
"""
import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta


class Command(BaseCommand):
    help = 'Train the Isolation Forest fraud detection model on transaction data'

    def add_arguments(self, parser):
        parser.add_argument(
            '--min-samples', type=int, default=100,
            help='Minimum samples required; synthetic data is generated if below this (default: 100)',
        )
        parser.add_argument(
            '--contamination', type=float, default=0.05,
            help='Expected proportion of anomalies (default: 0.05)',
        )

    def handle(self, *args, **options):
        from sklearn.ensemble import IsolationForest
        import joblib
        from banking.models import Transaction

        min_samples = options['min_samples']
        contamination = options['contamination']

        self.stdout.write('Building feature matrix from transactions...')

        features = self._extract_features()

        if len(features) < min_samples:
            self.stdout.write(
                f'Only {len(features)} transactions found (need {min_samples}). '
                f'Generating synthetic training data...'
            )
            features = self._generate_synthetic_data(min_samples)

        self.stdout.write(f'Training Isolation Forest on {len(features)} samples...')

        model = IsolationForest(
            contamination=contamination,
            n_estimators=100,
            random_state=42,
            n_jobs=-1,
        )
        model.fit(features)

        # Save model
        model_path = settings.FRAUD_ML_MODEL_PATH
        model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, model_path)

        self.stdout.write(self.style.SUCCESS(
            f'Model saved to {model_path}\n'
            f'  Samples: {len(features)}\n'
            f'  Contamination: {contamination}\n'
            f'  Features: [amount, hour_of_day, is_new_beneficiary, transfer_count_24h, account_age_days]'
        ))

        # Reload the model in memory
        from fraud import ml_model
        ml_model.reload_model()

    def _extract_features(self) -> np.ndarray:
        """Extract feature vectors from existing completed transactions."""
        from banking.models import Transaction

        transactions = Transaction.objects.filter(
            transaction_type='transfer',
        ).exclude(status='failed').select_related('sender_account', 'receiver_account')

        if not transactions.exists():
            return np.array([])

        features = []
        for txn in transactions:
            if not txn.sender_account or not txn.receiver_account:
                continue

            amount = float(txn.amount)
            hour = txn.created_at.hour

            # Check if this was a first-time transfer to this receiver
            prior = Transaction.objects.filter(
                sender_account=txn.sender_account,
                receiver_account=txn.receiver_account,
                status='completed',
                created_at__lt=txn.created_at,
            ).exists()
            is_new = 0 if prior else 1

            # Count transfers in 24h window before this transaction
            cutoff = txn.created_at - timedelta(hours=24)
            count_24h = Transaction.objects.filter(
                sender_account=txn.sender_account,
                transaction_type='transfer',
                created_at__gte=cutoff,
                created_at__lt=txn.created_at,
            ).count()

            # Account age at time of transaction
            age_days = (txn.created_at - txn.sender_account.created_at).days

            features.append([amount, hour, is_new, count_24h, age_days])

        return np.array(features) if features else np.array([])

    def _generate_synthetic_data(self, n_samples: int) -> np.ndarray:
        """Generate synthetic transaction data with injected anomalies."""
        rng = np.random.RandomState(42)
        n_normal = int(n_samples * 0.95)
        n_anomalous = n_samples - n_normal

        # Normal transactions
        normal = np.column_stack([
            rng.lognormal(5.5, 1.0, n_normal).clip(10, 5000),   # amount: mostly 100-2000
            rng.choice(range(8, 22), n_normal),                   # hour: 8am-10pm
            rng.choice([0, 1], n_normal, p=[0.7, 0.3]),          # is_new_beneficiary
            rng.poisson(1.5, n_normal).clip(0, 4),               # transfer_count_24h
            rng.randint(30, 1000, n_normal),                     # account_age_days
        ])

        # Anomalous transactions (fraud patterns)
        anomalous = np.column_stack([
            rng.uniform(8000, 50000, n_anomalous),               # high amounts
            rng.choice(range(0, 6), n_anomalous),                # odd hours (midnight-5am)
            np.ones(n_anomalous),                                # always new beneficiary
            rng.randint(5, 15, n_anomalous),                     # high velocity
            rng.randint(0, 10, n_anomalous),                     # very new accounts
        ])

        return np.vstack([normal, anomalous])
