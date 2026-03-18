"""
Tests for the fraud detection module — rules, scoring engine, transfer integration, and API.
"""
import pytest
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from banking.models import BankAccount, Transaction
from fraud.models import FraudRule, FraudAlert
from fraud.rules import (
    HighAmountRule, NewBeneficiaryRule, VelocityRule,
    OddHourRule, RoundAmountRule,
)
from fraud.engine import score_transaction

User = get_user_model()


# ── Fixtures ──

@pytest.fixture
def customer(db):
    return User.objects.create_user(
        email='fraud_customer@test.com', username='fraud_customer',
        password='TestPass123!', first_name='Fraud', last_name='Customer',
        role=User.Role.CUSTOMER,
    )


@pytest.fixture
def compliance_officer(db):
    return User.objects.create_user(
        email='compliance@test.com', username='compliance',
        password='TestPass123!', first_name='Compliance', last_name='Officer',
        role=User.Role.COMPLIANCE,
    )


@pytest.fixture
def customer_account(customer):
    return BankAccount.objects.create(
        owner=customer, account_type=BankAccount.AccountType.CURRENT,
        balance=Decimal('50000.00'), sort_code='11-22-33',
    )


@pytest.fixture
def receiver_account(db):
    other_user = User.objects.create_user(
        email='fraud_other@test.com', username='fraud_other',
        password='TestPass123!', first_name='Other', last_name='User',
        role=User.Role.CUSTOMER,
    )
    return BankAccount.objects.create(
        owner=other_user, account_type=BankAccount.AccountType.CURRENT,
        balance=Decimal('1000.00'), sort_code='44-55-66',
    )


@pytest.fixture
def auth_client(customer):
    client = APIClient()
    client.force_authenticate(user=customer)
    return client


@pytest.fixture
def compliance_client(compliance_officer):
    client = APIClient()
    client.force_authenticate(user=compliance_officer)
    return client


@pytest.fixture
def fraud_rules(db):
    """Get or create the default set of fraud rules (seed migration may have created them)."""
    rules = {}
    rules['high_amount'], _ = FraudRule.objects.get_or_create(
        name='high_amount', defaults={
            'rule_type': 'builtin', 'parameters': {'threshold': 5000},
            'risk_points': 30, 'is_blocking': True, 'priority': 1,
        },
    )
    rules['new_beneficiary'], _ = FraudRule.objects.get_or_create(
        name='new_beneficiary', defaults={
            'rule_type': 'builtin', 'parameters': {},
            'risk_points': 15, 'is_blocking': False, 'priority': 2,
        },
    )
    rules['velocity_check'], _ = FraudRule.objects.get_or_create(
        name='velocity_check', defaults={
            'rule_type': 'builtin', 'parameters': {'window_hours': 24, 'max_count': 5},
            'risk_points': 25, 'is_blocking': True, 'priority': 3,
        },
    )
    rules['odd_hour'], _ = FraudRule.objects.get_or_create(
        name='odd_hour', defaults={
            'rule_type': 'builtin', 'parameters': {'start_hour': 1, 'end_hour': 5},
            'risk_points': 10, 'is_blocking': False, 'priority': 4,
        },
    )
    rules['round_amount'], _ = FraudRule.objects.get_or_create(
        name='round_amount', defaults={
            'rule_type': 'builtin', 'parameters': {'min_amount': 1000},
            'risk_points': 10, 'is_blocking': False, 'priority': 5,
        },
    )
    rules['ml_anomaly'], _ = FraudRule.objects.get_or_create(
        name='ml_anomaly', defaults={
            'rule_type': 'ml', 'parameters': {'blocking_threshold': 40},
            'risk_points': 50, 'is_blocking': False, 'priority': 10,
        },
    )
    return rules


def _make_context(sender, receiver, amount, hour=12, description=''):
    return {
        'amount': Decimal(str(amount)),
        'sender_account': sender,
        'receiver_account': receiver,
        'user': sender.owner,
        'hour_of_day': hour,
        'description': description,
    }


# ── Unit Tests: Individual Rules ──

class TestFraudRules:
    def test_high_amount_triggers_above_threshold(self):
        rule = HighAmountRule(parameters={'threshold': 5000}, risk_points=30)
        triggered, points = rule.evaluate({'amount': Decimal('6000')})
        assert triggered is True
        assert points == 30

    def test_high_amount_does_not_trigger_below_threshold(self):
        rule = HighAmountRule(parameters={'threshold': 5000}, risk_points=30)
        triggered, points = rule.evaluate({'amount': Decimal('4999')})
        assert triggered is False
        assert points == 0

    @pytest.mark.django_db
    def test_new_beneficiary_triggers_for_first_transfer(self, customer_account, receiver_account):
        rule = NewBeneficiaryRule(parameters={}, risk_points=15)
        context = _make_context(customer_account, receiver_account, 100)
        triggered, points = rule.evaluate(context)
        assert triggered is True
        assert points == 15

    @pytest.mark.django_db
    def test_new_beneficiary_does_not_trigger_for_repeat(self, customer_account, receiver_account, customer):
        # Create a prior completed transaction
        Transaction.objects.create(
            sender_account=customer_account, receiver_account=receiver_account,
            transaction_type='transfer', amount=Decimal('50'),
            status='completed', initiated_by=customer,
        )
        rule = NewBeneficiaryRule(parameters={}, risk_points=15)
        context = _make_context(customer_account, receiver_account, 100)
        triggered, _ = rule.evaluate(context)
        assert triggered is False

    @pytest.mark.django_db
    def test_velocity_triggers_after_max_count(self, customer_account, receiver_account, customer):
        # Create 5 recent transfers
        for i in range(5):
            Transaction.objects.create(
                sender_account=customer_account, receiver_account=receiver_account,
                transaction_type='transfer', amount=Decimal('100'),
                status='completed', initiated_by=customer,
            )
        rule = VelocityRule(parameters={'window_hours': 24, 'max_count': 5}, risk_points=25)
        context = _make_context(customer_account, receiver_account, 100)
        triggered, points = rule.evaluate(context)
        assert triggered is True
        assert points == 25

    def test_odd_hour_triggers_in_range(self):
        rule = OddHourRule(parameters={'start_hour': 1, 'end_hour': 5}, risk_points=10)
        triggered, points = rule.evaluate({'hour_of_day': 3})
        assert triggered is True
        assert points == 10

    def test_odd_hour_does_not_trigger_outside_range(self):
        rule = OddHourRule(parameters={'start_hour': 1, 'end_hour': 5}, risk_points=10)
        triggered, _ = rule.evaluate({'hour_of_day': 12})
        assert triggered is False

    def test_round_amount_triggers(self):
        rule = RoundAmountRule(parameters={'min_amount': 1000}, risk_points=10)
        triggered, points = rule.evaluate({'amount': Decimal('5000')})
        assert triggered is True
        assert points == 10

    def test_round_amount_does_not_trigger_below_min(self):
        rule = RoundAmountRule(parameters={'min_amount': 1000}, risk_points=10)
        triggered, _ = rule.evaluate({'amount': Decimal('500')})
        assert triggered is False

    def test_round_amount_does_not_trigger_non_round(self):
        rule = RoundAmountRule(parameters={'min_amount': 1000}, risk_points=10)
        triggered, _ = rule.evaluate({'amount': Decimal('1234.56')})
        assert triggered is False


# ── Integration Tests: Scoring Engine ──

class TestScoringEngine:
    @pytest.mark.django_db
    def test_low_risk_transfer_no_flags(self, customer_account, receiver_account, fraud_rules, customer):
        # Create a prior transaction so it's not a "new beneficiary"
        Transaction.objects.create(
            sender_account=customer_account, receiver_account=receiver_account,
            transaction_type='transfer', amount=Decimal('50'),
            status='completed', initiated_by=customer,
        )
        context = _make_context(customer_account, receiver_account, 100, hour=12)
        result = score_transaction(context)
        assert result.risk_score < 50
        assert result.is_flagged is False
        assert result.should_block is False

    @pytest.mark.django_db
    def test_high_amount_triggers_blocking(self, customer_account, receiver_account, fraud_rules):
        context = _make_context(customer_account, receiver_account, 10000, hour=12)
        result = score_transaction(context)
        assert result.should_block is True
        assert result.risk_score >= 30  # at least high_amount points

    @pytest.mark.django_db
    def test_multiple_rules_combine_scores(self, customer_account, receiver_account, fraud_rules):
        # High amount + round amount + new beneficiary = 30 + 10 + 15 = 55
        context = _make_context(customer_account, receiver_account, 10000, hour=12)
        result = score_transaction(context)
        assert result.risk_score >= 55
        assert result.is_flagged is True

    @pytest.mark.django_db
    def test_ml_model_graceful_degradation(self, customer_account, receiver_account, fraud_rules):
        # Without a trained model, ML score should be 0
        context = _make_context(customer_account, receiver_account, 100, hour=12)
        result = score_transaction(context)
        assert result.ml_score == 0

    @pytest.mark.django_db
    def test_inactive_rule_skipped(self, customer_account, receiver_account, fraud_rules):
        fraud_rules['high_amount'].is_active = False
        fraud_rules['high_amount'].save()

        context = _make_context(customer_account, receiver_account, 10000, hour=12)
        result = score_transaction(context)
        # high_amount (30pts, blocking) is disabled — check it's not blocking
        triggered_names = [r.name for r, _ in result.triggered_rules]
        assert 'high_amount' not in triggered_names


# ── E2E Tests: Transfer with Fraud Scoring ──

class TestTransferFraudIntegration:
    @pytest.mark.django_db
    def test_normal_transfer_completes(self, auth_client, customer_account, receiver_account, fraud_rules, customer):
        # Pre-create a prior transfer so new_beneficiary doesn't trigger
        Transaction.objects.create(
            sender_account=customer_account, receiver_account=receiver_account,
            transaction_type='transfer', amount=Decimal('50'),
            status='completed', initiated_by=customer,
        )
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '100.00',
            'description': 'Normal transfer',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['status'] == 'completed'

    @pytest.mark.django_db
    def test_high_amount_transfer_blocked(self, auth_client, customer_account, receiver_account, fraud_rules):
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10000.00',
            'description': 'Large transfer',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['status'] == 'pending'
        assert response.data['is_flagged'] is True

        # Balances should NOT have changed
        customer_account.refresh_from_db()
        receiver_account.refresh_from_db()
        assert customer_account.balance == Decimal('50000.00')
        assert receiver_account.balance == Decimal('1000.00')

        # Fraud alerts should be created
        txn_id = response.data['id']
        alerts = FraudAlert.objects.filter(transaction_id=txn_id)
        assert alerts.count() > 0

    @pytest.mark.django_db
    def test_pending_transfer_approve(
        self, auth_client, compliance_client, customer_account, receiver_account, fraud_rules
    ):
        # Create a blocked transfer
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10000.00',
        }
        resp = auth_client.post('/api/v1/transactions/transfer/', data)
        txn_id = resp.data['id']

        # Compliance approves
        approve_resp = compliance_client.post(f'/api/v1/fraud/pending/{txn_id}/approve/')
        assert approve_resp.status_code == status.HTTP_200_OK
        assert approve_resp.data['status'] == 'completed'

        # Balances should now be updated
        customer_account.refresh_from_db()
        receiver_account.refresh_from_db()
        assert customer_account.balance == Decimal('40000.00')
        assert receiver_account.balance == Decimal('11000.00')

    @pytest.mark.django_db
    def test_pending_transfer_reject(
        self, auth_client, compliance_client, customer_account, receiver_account, fraud_rules
    ):
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10000.00',
        }
        resp = auth_client.post('/api/v1/transactions/transfer/', data)
        txn_id = resp.data['id']

        # Compliance rejects
        reject_resp = compliance_client.post(f'/api/v1/fraud/pending/{txn_id}/reject/')
        assert reject_resp.status_code == status.HTTP_200_OK
        assert reject_resp.data['status'] == 'failed'

        # Balances unchanged
        customer_account.refresh_from_db()
        receiver_account.refresh_from_db()
        assert customer_account.balance == Decimal('50000.00')
        assert receiver_account.balance == Decimal('1000.00')

    @pytest.mark.django_db
    def test_approve_requires_compliance_role(
        self, auth_client, customer_account, receiver_account, fraud_rules
    ):
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10000.00',
        }
        resp = auth_client.post('/api/v1/transactions/transfer/', data)
        txn_id = resp.data['id']

        # Customer tries to approve — should be denied
        approve_resp = auth_client.post(f'/api/v1/fraud/pending/{txn_id}/approve/')
        assert approve_resp.status_code == status.HTTP_403_FORBIDDEN


# ── API Tests: Fraud Alert Management ──

class TestFraudAlertAPI:
    @pytest.mark.django_db
    def test_list_alerts_compliance_only(
        self, auth_client, compliance_client, customer_account, receiver_account, fraud_rules
    ):
        # Customer cannot access alerts
        resp = auth_client.get('/api/v1/fraud/alerts/')
        assert resp.status_code == status.HTTP_403_FORBIDDEN

        # Compliance can access alerts
        resp = compliance_client.get('/api/v1/fraud/alerts/')
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.django_db
    def test_resolve_alert(
        self, auth_client, compliance_client, customer_account, receiver_account, fraud_rules
    ):
        # Create a flagged transfer to generate alerts
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10000.00',
        }
        auth_client.post('/api/v1/transactions/transfer/', data)

        # Get the alert
        alerts_resp = compliance_client.get('/api/v1/fraud/alerts/')
        alert_id = alerts_resp.data['results'][0]['id']

        # Resolve it
        resolve_resp = compliance_client.post(
            f'/api/v1/fraud/alerts/{alert_id}/resolve/',
            {'status': 'resolved', 'resolution_notes': 'Verified legitimate transaction'},
        )
        assert resolve_resp.status_code == status.HTTP_200_OK
        assert resolve_resp.data['status'] == 'resolved'

    @pytest.mark.django_db
    def test_customer_cannot_access_rules(self, auth_client, fraud_rules):
        resp = auth_client.get('/api/v1/fraud/rules/')
        assert resp.status_code == status.HTTP_403_FORBIDDEN


# ── Dashboard Tests ──

class TestFraudDashboard:
    @pytest.mark.django_db
    def test_dashboard_returns_stats(
        self, auth_client, compliance_client, customer_account, receiver_account, fraud_rules
    ):
        # Create a flagged transfer
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10000.00',
        }
        auth_client.post('/api/v1/transactions/transfer/', data)

        resp = compliance_client.get('/api/v1/fraud/dashboard/')
        assert resp.status_code == status.HTTP_200_OK
        assert 'open_alerts' in resp.data
        assert 'pending_transactions' in resp.data
        assert resp.data['open_alerts'] > 0
        assert resp.data['pending_transactions'] > 0

    @pytest.mark.django_db
    def test_customer_cannot_access_dashboard(self, auth_client):
        resp = auth_client.get('/api/v1/fraud/dashboard/')
        assert resp.status_code == status.HTTP_403_FORBIDDEN
