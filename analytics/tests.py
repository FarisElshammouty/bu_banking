"""
Tests for Phase 3 analytics features.
"""
import pytest
from datetime import date
from decimal import Decimal
from rest_framework.test import APIClient

from analytics.models import SpendingCategory, Budget, SavingsGoal


# ---------- Fixtures ----------

@pytest.fixture
def customer(make_user):
    return make_user('cust@example.com', role='customer')


@pytest.fixture
def admin_user(make_user):
    return make_user('admin@example.com', role='admin')


@pytest.fixture
def customer_client(customer):
    client = APIClient()
    client.force_authenticate(user=customer)
    return client


@pytest.fixture
def admin_client(admin_user):
    client = APIClient()
    client.force_authenticate(user=admin_user)
    return client


@pytest.fixture
def category(db):
    return SpendingCategory.objects.create(
        name='TestGroceries',
        keywords='tesco,sainsburys',
        icon='shopping-cart',
        color='#2ECC71',
    )


# ---------- SpendingCategory tests ----------

class TestSpendingCategory:

    def test_default_categories_seeded(self, db):
        """Data migration seeds default categories."""
        assert SpendingCategory.objects.filter(name='Groceries').exists()
        assert SpendingCategory.objects.filter(name='Transport').exists()

    def test_keyword_list(self, category):
        assert 'tesco' in category.keyword_list()
        assert 'sainsburys' in category.keyword_list()

    def test_matches_keyword(self, category):
        assert category.matches('Tesco Express') is True
        assert category.matches('Some Other Shop') is False
        assert category.matches('') is False

    def test_list_categories_any_user(self, customer_client):
        response = customer_client.get('/api/v1/analytics/categories/')
        assert response.status_code == 200

    def test_create_category_requires_staff(self, customer_client):
        response = customer_client.post('/api/v1/analytics/categories/', {
            'name': 'New Cat',
            'keywords': 'x,y',
            'color': '#000000',
        })
        assert response.status_code == 403

    def test_create_category_as_admin(self, admin_client):
        response = admin_client.post('/api/v1/analytics/categories/', {
            'name': 'New Cat',
            'keywords': 'x,y',
            'color': '#000000',
        })
        assert response.status_code == 201


# ---------- Budget tests ----------

class TestBudget:

    def test_create_budget(self, customer_client, category):
        response = customer_client.post('/api/v1/analytics/budgets/', {
            'category': str(category.id),
            'amount': '500.00',
            'month': '2026-04-01',
        })
        assert response.status_code == 201
        assert Budget.objects.count() == 1

    def test_list_own_budgets_only(self, customer_client, customer, category, make_user):
        other = make_user('other@example.com', role='customer')
        Budget.objects.create(user=customer, category=category, amount=Decimal('100'), month=date(2026, 4, 1))
        Budget.objects.create(user=other, category=category, amount=Decimal('200'), month=date(2026, 4, 1))

        response = customer_client.get('/api/v1/analytics/budgets/')
        assert response.status_code == 200
        data = response.data.get('results', response.data)
        assert len(data) == 1

    def test_filter_by_month(self, customer_client, customer, category):
        Budget.objects.create(user=customer, category=category, amount=Decimal('100'), month=date(2026, 3, 1))
        Budget.objects.create(user=customer, category=category, amount=Decimal('200'), month=date(2026, 4, 1))

        response = customer_client.get('/api/v1/analytics/budgets/?month=2026-04')
        assert response.status_code == 200
        data = response.data.get('results', response.data)
        assert len(data) == 1

    def test_delete_budget(self, customer_client, customer, category):
        b = Budget.objects.create(user=customer, category=category, amount=Decimal('100'), month=date(2026, 4, 1))
        response = customer_client.delete(f'/api/v1/analytics/budgets/{b.id}/')
        assert response.status_code == 204
        assert Budget.objects.count() == 0


# ---------- SavingsGoal tests ----------

class TestSavingsGoal:

    def test_create_goal(self, customer_client):
        response = customer_client.post('/api/v1/analytics/goals/', {
            'name': 'Holiday',
            'target_amount': '2000.00',
        })
        assert response.status_code == 201
        assert SavingsGoal.objects.count() == 1

    def test_progress_percent(self, customer):
        goal = SavingsGoal.objects.create(
            user=customer, name='Test', target_amount=Decimal('1000'),
            current_amount=Decimal('250'),
        )
        assert goal.progress_percent == 25.0
        assert goal.is_complete is False

    def test_is_complete(self, customer):
        goal = SavingsGoal.objects.create(
            user=customer, name='Done', target_amount=Decimal('100'),
            current_amount=Decimal('100'),
        )
        assert goal.is_complete is True

    def _make_funded_account(self, customer, balance='1000.00'):
        """Helper — the autouse `disable_account_signal` fixture
        prevents the post-save hook from creating accounts, so each
        test that needs one creates it explicitly."""
        from banking.models import BankAccount
        return BankAccount.objects.create(
            owner=customer,
            account_type='current',
            balance=Decimal(balance),
        )

    def test_contribute_to_goal(self, customer_client, customer):
        source = self._make_funded_account(customer, '1000.00')
        goal = SavingsGoal.objects.create(
            user=customer, name='Car', target_amount=Decimal('1000'),
        )
        starting = source.balance
        response = customer_client.post(
            f'/api/v1/analytics/goals/{goal.id}/contribute/',
            {'amount': '100.00', 'source_account_id': str(source.id)},
        )
        assert response.status_code == 200
        goal.refresh_from_db()
        source.refresh_from_db()
        assert goal.current_amount == Decimal('100.00')
        # Balance must have moved out of the source account too.
        assert source.balance == starting - Decimal('100.00')

    def test_contribute_marks_complete(self, customer_client, customer):
        source = self._make_funded_account(customer, '500.00')
        goal = SavingsGoal.objects.create(
            user=customer, name='Car', target_amount=Decimal('100'),
        )
        customer_client.post(
            f'/api/v1/analytics/goals/{goal.id}/contribute/',
            {'amount': '100.00', 'source_account_id': str(source.id)},
        )
        goal.refresh_from_db()
        assert goal.status == SavingsGoal.GoalStatus.COMPLETED

    def test_contribute_invalid_amount(self, customer_client, customer):
        source = self._make_funded_account(customer, '500.00')
        goal = SavingsGoal.objects.create(
            user=customer, name='Car', target_amount=Decimal('1000'),
        )
        response = customer_client.post(
            f'/api/v1/analytics/goals/{goal.id}/contribute/',
            {'amount': '-5', 'source_account_id': str(source.id)},
        )
        assert response.status_code == 400

    def test_contribute_insufficient_funds(self, customer_client, customer):
        """Contributing more than the source account holds must fail
        cleanly without partially mutating either side."""
        source = self._make_funded_account(customer, '50.00')
        goal = SavingsGoal.objects.create(
            user=customer, name='Yacht', target_amount=Decimal('100000'),
        )
        starting_balance = source.balance
        response = customer_client.post(
            f'/api/v1/analytics/goals/{goal.id}/contribute/',
            {'amount': '999.00', 'source_account_id': str(source.id)},
        )
        assert response.status_code == 400
        goal.refresh_from_db()
        source.refresh_from_db()
        assert goal.current_amount == Decimal('0.00')
        assert source.balance == starting_balance

    def test_contribute_fires_budget_alerts(self, customer_client, customer):
        """A goal contribution that pushes the user over a category
        budget should fire BUDGET_EXCEEDED — same as a transfer would.

        Regression for the bug where card payments + goal contributions
        bypassed `check_budget_alerts`, so a customer maxing their
        budget by saving rather than spending got no warning. Once the
        check runs on every money-movement path, this test catches a
        regression on the savings-goal path.
        """
        from datetime import date
        from notifications.models import Notification

        source = self._make_funded_account(customer, '500.00')
        # Create a category whose keywords match our goal description.
        # The contribute path writes a Transaction with description
        # "Saved to: <goal name>", so we put "saved" in the keywords
        # to make the categorization rule fire.
        cat = SpendingCategory.objects.create(
            name='SavingsTransfers',
            keywords='saved',
            color='#2ECC71',
        )
        # Tight budget so the contribution immediately crosses 100%.
        Budget.objects.create(
            user=customer,
            category=cat,
            amount=Decimal('50.00'),
            month=date.today().replace(day=1),
        )
        goal = SavingsGoal.objects.create(
            user=customer, name='Holiday', target_amount=Decimal('1000'),
        )
        before = Notification.objects.filter(user=customer).count()
        response = customer_client.post(
            f'/api/v1/analytics/goals/{goal.id}/contribute/',
            {'amount': '100.00', 'source_account_id': str(source.id)},
        )
        assert response.status_code == 200
        # A BUDGET_EXCEEDED notification should have landed.
        assert Notification.objects.filter(
            user=customer,
            notification_type=Notification.NotificationType.BUDGET_EXCEEDED,
        ).exists(), 'Goal contribution did not fire BUDGET_EXCEEDED'
        assert Notification.objects.filter(user=customer).count() > before

    def test_cannot_view_others_goals(self, customer_client, make_user, customer):
        other = make_user('other@example.com', role='customer')
        goal = SavingsGoal.objects.create(
            user=other, name='Theirs', target_amount=Decimal('500'),
        )
        response = customer_client.get(f'/api/v1/analytics/goals/{goal.id}/')
        assert response.status_code == 404


# ---------- Wellness summary tests ----------

class TestWellness:

    def test_wellness_empty(self, customer_client):
        response = customer_client.get('/api/v1/analytics/wellness/')
        assert response.status_code == 200
        assert 'month' in response.data
        assert 'savings_summary' in response.data
        assert 'budgets' in response.data
        assert 'category_breakdown' in response.data

    def test_wellness_with_goals(self, customer_client, customer):
        SavingsGoal.objects.create(
            user=customer, name='A', target_amount=Decimal('500'),
            current_amount=Decimal('100'),
        )
        SavingsGoal.objects.create(
            user=customer, name='B', target_amount=Decimal('1000'),
            current_amount=Decimal('200'),
        )
        response = customer_client.get('/api/v1/analytics/wellness/')
        assert response.status_code == 200
        assert response.data['savings_summary']['active_goals'] == 2
        assert Decimal(response.data['savings_summary']['total_saved']) == Decimal('300.00')


# ---------- Budget alert service tests ----------

class TestBudgetAlertService:
    """Ensure check_budget_alerts fires WARNING/EXCEEDED notifications once."""

    def _make_txn(self, customer, description, amount):
        """Create a completed outgoing transaction on customer's account."""
        from banking.models import BankAccount, Transaction
        acc, _ = BankAccount.objects.get_or_create(
            owner=customer,
            account_type=BankAccount.AccountType.CURRENT,
            defaults={'balance': Decimal('10000.00'), 'sort_code': '99-99-99'},
        )
        other, _ = BankAccount.objects.get_or_create(
            owner=customer,
            account_type=BankAccount.AccountType.SAVINGS,
            defaults={'balance': Decimal('0.00'), 'sort_code': '99-99-99'},
        )
        return Transaction.objects.create(
            sender_account=acc,
            receiver_account=other,
            transaction_type=Transaction.TransactionType.PAYMENT,
            amount=Decimal(amount),
            description=description,
            status=Transaction.TransactionStatus.COMPLETED,
            initiated_by=customer,
        )

    def test_no_alert_when_under_80_percent(self, customer, category):
        from analytics.services import check_budget_alerts
        from notifications.models import Notification

        today = date.today()
        Budget.objects.create(
            user=customer, category=category,
            amount=Decimal('100.00'), month=today.replace(day=1),
        )
        self._make_txn(customer, 'Tesco shop', '50.00')  # 50% — under threshold

        check_budget_alerts(customer)
        assert Notification.objects.filter(user=customer).count() == 0

    def test_warning_fires_once_then_idempotent(self, customer, category):
        from analytics.services import check_budget_alerts
        from notifications.models import Notification

        today = date.today()
        Budget.objects.create(
            user=customer, category=category,
            amount=Decimal('100.00'), month=today.replace(day=1),
        )
        self._make_txn(customer, 'Tesco big shop', '85.00')  # 85%

        check_budget_alerts(customer)
        warnings = Notification.objects.filter(
            user=customer,
            notification_type=Notification.NotificationType.BUDGET_WARNING,
        )
        assert warnings.count() == 1

        # Second call in the same month should NOT re-notify
        check_budget_alerts(customer)
        assert warnings.count() == 1

    def test_exceeded_fires_at_100_percent(self, customer, category):
        from analytics.services import check_budget_alerts
        from notifications.models import Notification

        today = date.today()
        Budget.objects.create(
            user=customer, category=category,
            amount=Decimal('100.00'), month=today.replace(day=1),
        )
        self._make_txn(customer, 'Sainsburys haul', '120.00')  # 120%

        check_budget_alerts(customer)
        exceeded = Notification.objects.filter(
            user=customer,
            notification_type=Notification.NotificationType.BUDGET_EXCEEDED,
        )
        assert exceeded.count() == 1
        assert exceeded.first().severity == 'critical'
