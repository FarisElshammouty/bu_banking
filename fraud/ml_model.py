"""
Machine learning fraud detection model wrapper.
Uses an Isolation Forest trained offline via the train_fraud_model management command.
Gracefully degrades to score=0 if no trained model exists.
"""
import logging
import numpy as np
from django.conf import settings

logger = logging.getLogger(__name__)

_model_instance = None


def _load_model():
    """Load the trained model from disk. Returns None if unavailable."""
    global _model_instance
    if _model_instance is not None:
        return _model_instance

    model_path = getattr(settings, 'FRAUD_ML_MODEL_PATH', None)
    if model_path is None or not model_path.exists():
        logger.info('No trained fraud ML model found at %s — ML scoring disabled.', model_path)
        return None

    try:
        import joblib
        _model_instance = joblib.load(model_path)
        logger.info('Loaded fraud ML model from %s', model_path)
        return _model_instance
    except Exception as e:
        logger.warning('Failed to load fraud ML model: %s', e)
        return None


def reload_model():
    """Force reload the model from disk (after retraining)."""
    global _model_instance
    _model_instance = None
    return _load_model()


def predict(context: dict) -> int:
    """
    Score a transaction using the ML model.

    Returns an anomaly score from 0 (normal) to 50 (highly anomalous).
    Returns 0 if no model is available (graceful degradation).
    """
    model = _load_model()
    if model is None:
        return 0

    features = _build_features(context)
    try:
        # decision_function returns negative values for anomalies
        raw_score = model.decision_function(features.reshape(1, -1))[0]
        # Normalize: more negative = more anomalous → higher score
        # Typical range is roughly -0.5 (anomaly) to 0.2 (normal)
        normalized = max(0, min(50, int((-raw_score + 0.1) * 100)))
        return normalized
    except Exception as e:
        logger.warning('ML model prediction failed: %s', e)
        return 0


def _build_features(context: dict) -> np.ndarray:
    """Build a feature vector from the transaction context."""
    from banking.models import Transaction
    from django.utils import timezone
    from datetime import timedelta

    sender = context['sender_account']
    receiver = context['receiver_account']
    amount = float(context['amount'])

    # Feature 1: Transaction amount
    f_amount = amount

    # Feature 2: Hour of day (0-23)
    f_hour = context.get('hour_of_day', timezone.localtime().hour)

    # Feature 3: Is new beneficiary (0 or 1)
    has_previous = Transaction.objects.filter(
        sender_account=sender,
        receiver_account=receiver,
        status='completed',
    ).exists()
    f_new_beneficiary = 0 if has_previous else 1

    # Feature 4: Number of transfers from sender in last 24h
    cutoff = timezone.now() - timedelta(hours=24)
    f_transfer_count = Transaction.objects.filter(
        sender_account=sender,
        transaction_type='transfer',
        created_at__gte=cutoff,
    ).exclude(status='failed').count()

    # Feature 5: Sender account age in days
    f_account_age = (timezone.now() - sender.created_at).days

    return np.array([f_amount, f_hour, f_new_beneficiary, f_transfer_count, f_account_age], dtype=float)
