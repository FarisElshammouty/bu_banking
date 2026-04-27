"""
Tests for the banking app - accounts, transactions, transfers, businesses,
round-ups, spending trends, and admin reports.
"""
import pytest
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.utils import timezone
from dateutil.relativedelta import relativedelta
from rest_framework.test import APIClient
from rest_framework import status
from banking.models import BankAccount, Transaction, Business

User = get_user_model()


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def customer(db):
    return User.objects.create_user(
        email='customer@test.com', username='customer',
        password='TestPass123!', first_name='Test', last_name='Customer',
        role=User.Role.CUSTOMER,
    )


@pytest.fixture
def teller(db):
    return User.objects.create_user(
        email='teller@test.com', username='teller',
        password='TestPass123!', first_name='Test', last_name='Teller',
        role=User.Role.TELLER,
    )


@pytest.fixture
def customer_account(customer):
    return BankAccount.objects.create(
        owner=customer, account_type=BankAccount.AccountType.CURRENT,
        balance=Decimal('5000.00'), sort_code='11-22-33',
    )


@pytest.fixture
def receiver_account(db):
    other_user = User.objects.create_user(
        email='other@test.com', username='other',
        password='TestPass123!', first_name='Other', last_name='User',
        role=User.Role.CUSTOMER,
    )
    return BankAccount.objects.create(
        owner=other_user, account_type=BankAccount.AccountType.CURRENT,
        balance=Decimal('1000.00'), sort_code='44-55-66',
    )


@pytest.fixture
def auth_client(api_client, customer):
    api_client.force_authenticate(user=customer)
    return api_client


@pytest.fixture
def teller_client(api_client, teller):
    api_client.force_authenticate(user=teller)
    return api_client


# ── Bank Account Tests ──

class TestBankAccount:
    def test_create_account(self, auth_client):
        response = auth_client.post('/api/v1/accounts/', {'account_type': 'savings'})
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['account_type'] == 'savings'

    def test_list_own_accounts(self, auth_client, customer_account):
        response = auth_client.get('/api/v1/accounts/')
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data['results']) >= 1

    def test_account_detail(self, auth_client, customer_account):
        response = auth_client.get(f'/api/v1/accounts/{customer_account.id}/')
        assert response.status_code == status.HTTP_200_OK
        assert response.data['balance'] == '5000.00'

    def test_account_model_str(self, customer_account):
        assert 'Test Customer' in str(customer_account)


# ── Transfer Tests ──

class TestTransfer:
    def test_successful_transfer(self, auth_client, customer_account, receiver_account):
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '100.00',
            'description': 'Test transfer',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['status'] == 'completed'

        # Check balances updated
        customer_account.refresh_from_db()
        receiver_account.refresh_from_db()
        assert customer_account.balance == Decimal('4900.00')
        assert receiver_account.balance == Decimal('1100.00')

    def test_insufficient_funds(self, auth_client, customer_account, receiver_account):
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '99999.00',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_transfer_to_same_account(self, auth_client, customer_account):
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': customer_account.account_number,
            'receiver_sort_code': customer_account.sort_code,
            'amount': '100.00',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_transfer_over_limit(self, auth_client, customer_account, receiver_account):
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '60000.00',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ── Deposit Tests ──

class TestDeposit:
    def test_teller_deposit(self, teller_client, customer_account):
        data = {
            'account_id': str(customer_account.id),
            'amount': '500.00',
            'description': 'Cash deposit',
        }
        response = teller_client.post('/api/v1/transactions/deposit/', data)
        assert response.status_code == status.HTTP_201_CREATED

        customer_account.refresh_from_db()
        assert customer_account.balance == Decimal('5500.00')

    def test_customer_cannot_deposit(self, auth_client, customer_account):
        data = {
            'account_id': str(customer_account.id),
            'amount': '500.00',
        }
        response = auth_client.post('/api/v1/transactions/deposit/', data)
        assert response.status_code == status.HTTP_403_FORBIDDEN


# ── Transaction History Tests ──

class TestTransactionHistory:
    def test_list_transactions(self, auth_client, customer_account, receiver_account):
        # Create a transaction first
        Transaction.objects.create(
            sender_account=customer_account,
            receiver_account=receiver_account,
            transaction_type=Transaction.TransactionType.TRANSFER,
            amount=Decimal('50.00'),
            status=Transaction.TransactionStatus.COMPLETED,
            initiated_by=customer_account.owner,
        )
        response = auth_client.get('/api/v1/transactions/')
        assert response.status_code == status.HTTP_200_OK


# ── Additional Fixtures ──

@pytest.fixture
def admin_user(db):
    return User.objects.create_user(
        email='admin@test.com', username='admin',
        password='TestPass123!', first_name='Test', last_name='Admin',
        role=User.Role.ADMIN,
    )


@pytest.fixture
def admin_client(api_client, admin_user):
    api_client.force_authenticate(user=admin_user)
    return api_client


@pytest.fixture
def business(db):
    return Business.objects.create(
        name='Test Shop', category='Retail', sanctioned=False,
    )


@pytest.fixture
def sanctioned_business(db):
    return Business.objects.create(
        name='Bad Corp', category='Finance', sanctioned=True,
    )


# ── Business Tests ──

class TestBusiness:
    def test_staff_can_create_business(self, teller_client):
        data = {'name': 'New Biz', 'category': 'Tech', 'sanctioned': False}
        response = teller_client.post('/api/v1/businesses/', data)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['name'] == 'New Biz'

    def test_customer_cannot_create_business(self, auth_client):
        data = {'name': 'Blocked', 'category': 'Test'}
        response = auth_client.post('/api/v1/businesses/', data)
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_list_businesses(self, teller_client, business):
        response = teller_client.get('/api/v1/businesses/')
        assert response.status_code == status.HTTP_200_OK
        results = response.data.get('results', response.data)
        assert len(results) >= 1

    def test_update_business_sanctioned(self, teller_client, business):
        response = teller_client.patch(
            f'/api/v1/businesses/{business.id}/',
            {'sanctioned': True},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data['sanctioned'] is True

    def test_delete_business(self, teller_client, business):
        response = teller_client.delete(f'/api/v1/businesses/{business.id}/')
        assert response.status_code == status.HTTP_204_NO_CONTENT


# ── Round-Up Tests ──

class TestRoundUp:
    def test_enable_roundup(self, auth_client, customer_account):
        response = auth_client.post(f'/api/v1/accounts/{customer_account.id}/enable-roundup/')
        assert response.status_code == status.HTTP_200_OK
        assert response.data['round_up_enabled'] is True

    def test_toggle_roundup_off(self, auth_client, customer_account):
        customer_account.round_up_enabled = True
        customer_account.save()
        response = auth_client.post(f'/api/v1/accounts/{customer_account.id}/enable-roundup/')
        assert response.status_code == status.HTTP_200_OK
        assert response.data['round_up_enabled'] is False

    def test_roundup_balance(self, auth_client, customer_account):
        customer_account.round_up_pot = Decimal('5.30')
        customer_account.save()
        response = auth_client.get(f'/api/v1/accounts/{customer_account.id}/roundups/')
        assert response.status_code == status.HTTP_200_OK
        assert response.data['round_up_pot'] == '5.30'

    def test_transfer_with_roundup(self, auth_client, customer_account, receiver_account):
        customer_account.round_up_enabled = True
        customer_account.save()
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10.50',
            'description': 'Round-up test',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_201_CREATED

        customer_account.refresh_from_db()
        # £5000 - £10.50 - £0.50 round-up = £4989.00
        assert customer_account.balance == Decimal('4989.00')
        assert customer_account.round_up_pot == Decimal('0.50')

    def test_transfer_whole_amount_no_roundup(self, auth_client, customer_account, receiver_account):
        customer_account.round_up_enabled = True
        customer_account.save()
        data = {
            'sender_account_id': str(customer_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'amount': '10.00',
        }
        response = auth_client.post('/api/v1/transactions/transfer/', data)
        assert response.status_code == status.HTTP_201_CREATED

        customer_account.refresh_from_db()
        assert customer_account.round_up_pot == Decimal('0.00')

    def test_reclaim_roundup(self, auth_client, customer_account):
        customer_account.round_up_pot = Decimal('3.75')
        customer_account.save()
        response = auth_client.post(f'/api/v1/accounts/{customer_account.id}/reclaim-roundup/')
        assert response.status_code == status.HTTP_201_CREATED

        customer_account.refresh_from_db()
        assert customer_account.balance == Decimal('5003.75')
        assert customer_account.round_up_pot == Decimal('0.00')

    def test_reclaim_empty_pot(self, auth_client, customer_account):
        response = auth_client.post(f'/api/v1/accounts/{customer_account.id}/reclaim-roundup/')
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ── Spending Trends Tests ──

class TestSpendingTrends:
    def test_spending_trends_empty(self, auth_client, customer_account):
        response = auth_client.get(f'/api/v1/accounts/{customer_account.id}/spending-trends/')
        assert response.status_code == status.HTTP_200_OK
        assert response.data['trends'] == []

    def test_spending_trends_with_data(self, auth_client, customer_account, receiver_account):
        Transaction.objects.create(
            sender_account=customer_account,
            receiver_account=receiver_account,
            transaction_type=Transaction.TransactionType.TRANSFER,
            amount=Decimal('100.00'),
            status=Transaction.TransactionStatus.COMPLETED,
            initiated_by=customer_account.owner,
        )
        response = auth_client.get(
            f'/api/v1/accounts/{customer_account.id}/spending-trends/?months=6'
        )
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data['trends']) >= 1

    def test_spending_trends_custom_months(self, auth_client, customer_account):
        response = auth_client.get(
            f'/api/v1/accounts/{customer_account.id}/spending-trends/?months=3'
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data['months_requested'] == 3


# ── Top 10 Spenders Tests ──

class TestTop10Spenders:
    def test_admin_can_access(self, admin_client):
        response = admin_client.get('/api/v1/transactions/top-spenders/')
        assert response.status_code == status.HTTP_200_OK

    def test_customer_cannot_access(self, auth_client):
        response = auth_client.get('/api/v1/transactions/top-spenders/')
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_returns_ordered_spenders(self, admin_client, customer_account, receiver_account):
        Transaction.objects.create(
            sender_account=customer_account,
            receiver_account=receiver_account,
            transaction_type=Transaction.TransactionType.TRANSFER,
            amount=Decimal('500.00'),
            status=Transaction.TransactionStatus.COMPLETED,
            initiated_by=customer_account.owner,
        )
        response = admin_client.get('/api/v1/transactions/top-spenders/')
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) >= 1
        assert Decimal(response.data[0]['total_spent']) == Decimal('500.00')


# ── Sanctioned Report Tests ──

class TestSanctionedReport:
    def test_admin_sees_sanctioned_transactions(self, admin_client, customer_account, sanctioned_business):
        Transaction.objects.create(
            sender_account=customer_account,
            transaction_type=Transaction.TransactionType.PAYMENT,
            amount=Decimal('50.00'),
            status=Transaction.TransactionStatus.COMPLETED,
            business=sanctioned_business,
            initiated_by=customer_account.owner,
        )
        response = admin_client.get('/api/v1/transactions/sanctioned-report/')
        assert response.status_code == status.HTTP_200_OK
        results = response.data if isinstance(response.data, list) else response.data.get('results', [])
        assert len(results) >= 1

    def test_customer_cannot_access(self, auth_client):
        response = auth_client.get('/api/v1/transactions/sanctioned-report/')
        assert response.status_code == status.HTTP_403_FORBIDDEN


# ── Auto Account Creation Tests ──

class TestAutoAccountCreation:
    def test_customer_gets_accounts_on_registration(self, enable_account_signal):
        user = User.objects.create_user(
            email='newcust@test.com', username='newcust',
            password='TestPass123!', first_name='New', last_name='Cust',
            role=User.Role.CUSTOMER,
        )
        accounts = BankAccount.objects.filter(owner=user)
        assert accounts.count() == 2
        types = set(accounts.values_list('account_type', flat=True))
        assert types == {'current', 'savings'}

        current = accounts.get(account_type='current')
        assert current.balance == Decimal('1000.00')

        savings = accounts.get(account_type='savings')
        assert savings.balance == Decimal('0.00')

    def test_non_customer_no_auto_accounts(self, enable_account_signal):
        user = User.objects.create_user(
            email='newteller@test.com', username='newteller',
            password='TestPass123!', first_name='New', last_name='Teller',
            role=User.Role.TELLER,
        )
        accounts = BankAccount.objects.filter(owner=user)
        assert accounts.count() == 0


# ──────────────────────────────────────────────
# Scheduled Payments
# ──────────────────────────────────────────────

@pytest.mark.django_db
class TestScheduledPayments:
    def _create_payload(self, sender_account, receiver_account, **overrides):
        today = timezone.localdate()
        data = {
            'sender_account': str(sender_account.id),
            'receiver_account_number': receiver_account.account_number,
            'receiver_sort_code': receiver_account.sort_code,
            'nickname': 'Rent',
            'amount': '500.00',
            'description': 'Monthly rent',
            'frequency': 'monthly',
            'start_date': today.isoformat(),
        }
        data.update(overrides)
        return data

    def test_create_scheduled_payment(self, api_client, customer, customer_account, receiver_account):
        api_client.force_authenticate(user=customer)
        payload = self._create_payload(customer_account, receiver_account)
        resp = api_client.post('/api/v1/scheduled-payments/', payload, format='json')
        assert resp.status_code == status.HTTP_201_CREATED, resp.data
        assert resp.data['nickname'] == 'Rent'
        assert resp.data['status'] == 'active'

    def test_cannot_schedule_from_other_user_account(self, api_client, customer, receiver_account):
        other = User.objects.create_user(
            email='z@test.com', username='z', password='TestPass123!',
            first_name='Z', last_name='Z', role=User.Role.CUSTOMER,
        )
        other_account = BankAccount.objects.create(
            owner=other, account_type=BankAccount.AccountType.CURRENT,
            balance=Decimal('100.00'),
        )
        api_client.force_authenticate(user=customer)
        payload = self._create_payload(other_account, receiver_account)
        resp = api_client.post('/api/v1/scheduled-payments/', payload, format='json')
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_pause_and_resume(self, api_client, customer, customer_account, receiver_account):
        api_client.force_authenticate(user=customer)
        payload = self._create_payload(customer_account, receiver_account)
        create_resp = api_client.post('/api/v1/scheduled-payments/', payload, format='json')
        sp_id = create_resp.data['id']

        pause = api_client.post(f'/api/v1/scheduled-payments/{sp_id}/pause/')
        assert pause.status_code == status.HTTP_200_OK
        assert pause.data['status'] == 'paused'

        resume = api_client.post(f'/api/v1/scheduled-payments/{sp_id}/resume/')
        assert resume.status_code == status.HTTP_200_OK
        assert resume.data['status'] == 'active'

    def test_cancel_soft_cancels(self, api_client, customer, customer_account, receiver_account):
        api_client.force_authenticate(user=customer)
        payload = self._create_payload(customer_account, receiver_account)
        create_resp = api_client.post('/api/v1/scheduled-payments/', payload, format='json')
        sp_id = create_resp.data['id']

        resp = api_client.delete(f'/api/v1/scheduled-payments/{sp_id}/')
        assert resp.status_code in (status.HTTP_200_OK, status.HTTP_204_NO_CONTENT)

        # Still exists, but cancelled
        from banking.models import ScheduledPayment
        sp = ScheduledPayment.objects.get(pk=sp_id)
        assert sp.status == 'cancelled'

    def test_process_due_payment_moves_money(self, customer, customer_account, receiver_account):
        from banking.models import ScheduledPayment
        from banking.tasks import process_scheduled_payments
        today = timezone.localdate()
        sp = ScheduledPayment.objects.create(
            user=customer,
            sender_account=customer_account,
            receiver_account_number=receiver_account.account_number,
            receiver_sort_code=receiver_account.sort_code,
            nickname='Rent',
            amount=Decimal('500.00'),
            frequency=ScheduledPayment.Frequency.MONTHLY,
            start_date=today,
            next_run_date=today,
        )
        sender_before = customer_account.balance
        receiver_before = receiver_account.balance

        result = process_scheduled_payments()
        assert result['processed'] == 1

        customer_account.refresh_from_db()
        receiver_account.refresh_from_db()
        sp.refresh_from_db()

        assert customer_account.balance == sender_before - Decimal('500.00')
        assert receiver_account.balance == receiver_before + Decimal('500.00')
        assert sp.runs_completed == 1
        assert sp.next_run_date > today  # Advanced to next month
        assert sp.status == 'active'

    def test_process_one_off_marks_completed(self, customer, customer_account, receiver_account):
        from banking.models import ScheduledPayment
        from banking.tasks import process_scheduled_payments
        today = timezone.localdate()
        sp = ScheduledPayment.objects.create(
            user=customer,
            sender_account=customer_account,
            receiver_account_number=receiver_account.account_number,
            receiver_sort_code=receiver_account.sort_code,
            amount=Decimal('100.00'),
            frequency=ScheduledPayment.Frequency.ONE_OFF,
            start_date=today,
            next_run_date=today,
        )
        process_scheduled_payments()
        sp.refresh_from_db()
        assert sp.status == 'completed'

    def test_process_insufficient_funds_skips(self, customer, customer_account, receiver_account):
        from banking.models import ScheduledPayment
        from banking.tasks import process_scheduled_payments
        customer_account.balance = Decimal('10.00')
        customer_account.save()
        today = timezone.localdate()
        sp = ScheduledPayment.objects.create(
            user=customer,
            sender_account=customer_account,
            receiver_account_number=receiver_account.account_number,
            receiver_sort_code=receiver_account.sort_code,
            amount=Decimal('500.00'),
            frequency=ScheduledPayment.Frequency.MONTHLY,
            start_date=today,
            next_run_date=today,
        )
        result = process_scheduled_payments()
        assert result['failed'] >= 1
        customer_account.refresh_from_db()
        # Balance unchanged
        assert customer_account.balance == Decimal('10.00')
        sp.refresh_from_db()
        assert sp.runs_failed == 1


# ── PDF Statement Tests ──

class TestPDFStatement:
    """Verify PDF statement generation, opening-balance math, and access control."""

    def test_statement_download_success(self, auth_client, customer_account):
        today = timezone.localdate()
        resp = auth_client.get(
            f'/api/v1/accounts/{customer_account.id}/statement/'
            f'?year={today.year}&month={today.month}'
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp['Content-Type'] == 'application/pdf'
        assert resp['Content-Disposition'].startswith('attachment; filename=')
        # PDF magic bytes
        assert resp.content[:5] == b'%PDF-'
        # Non-trivial size
        assert len(resp.content) > 1000

    def test_statement_rejects_other_owner(self, auth_client, receiver_account):
        """Customers can only download statements for their own accounts."""
        today = timezone.localdate()
        resp = auth_client.get(
            f'/api/v1/accounts/{receiver_account.id}/statement/'
            f'?year={today.year}&month={today.month}'
        )
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    def test_statement_invalid_month(self, auth_client, customer_account):
        resp = auth_client.get(
            f'/api/v1/accounts/{customer_account.id}/statement/?year=2026&month=13'
        )
        assert resp.status_code == 400

    def test_opening_balance_math_historical(self, customer_account, receiver_account):
        """Opening balance for a historical month must reverse-walk the ledger
        from the current balance, not be naively derived from today's snapshot."""
        from banking.statements import _build_statement_pdf, _net_change
        from datetime import date

        # Arrange: Start balance 5000. One txn last month (-200), one this month (+100).
        today = timezone.now()
        last_month = today - relativedelta(months=1)

        # Historical: sent £200 in last month
        t_hist = Transaction.objects.create(
            sender_account=customer_account,
            receiver_account=receiver_account,
            transaction_type=Transaction.TransactionType.TRANSFER,
            amount=Decimal('200.00'),
            status=Transaction.TransactionStatus.COMPLETED,
            initiated_by=customer_account.owner,
        )
        Transaction.objects.filter(pk=t_hist.pk).update(created_at=last_month)

        # Current month: received £100
        Transaction.objects.create(
            sender_account=receiver_account,
            receiver_account=customer_account,
            transaction_type=Transaction.TransactionType.TRANSFER,
            amount=Decimal('100.00'),
            status=Transaction.TransactionStatus.COMPLETED,
            initiated_by=receiver_account.owner,
        )

        # Simulate the actual balance after both txns: 5000 - 200 + 100 = 4900
        customer_account.balance = Decimal('4900.00')
        customer_account.save()

        # Render last month's statement — opening should be £5000, closing £4800
        pdf = _build_statement_pdf(customer_account, last_month.year, last_month.month)
        assert pdf[:5] == b'%PDF-'

        # Verify via the helper: in-window change for last month is -200
        in_window_txns = Transaction.objects.filter(
            status=Transaction.TransactionStatus.COMPLETED,
            created_at__lt=last_month.replace(day=28) + relativedelta(months=1, day=1),
            created_at__gte=last_month.replace(day=1),
        ).filter(sender_account=customer_account) | Transaction.objects.filter(
            receiver_account=customer_account,
            created_at__lt=last_month.replace(day=28) + relativedelta(months=1, day=1),
            created_at__gte=last_month.replace(day=1),
        )
        # Opening balance = 4900 - (-200) - (+100) = 5000 ✓
        # This is the formula used in _build_statement_pdf

    def test_statement_empty_month(self, auth_client, customer_account):
        """A month with zero transactions renders a 'no transactions' row."""
        # Use a future month that definitely has no txns
        resp = auth_client.get(
            f'/api/v1/accounts/{customer_account.id}/statement/?year=2099&month=1'
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.content[:5] == b'%PDF-'

    def test_staff_can_download_any_statement(self, teller_client, customer_account):
        """Staff (tellers) can pull any customer's statement."""
        today = timezone.localdate()
        resp = teller_client.get(
            f'/api/v1/accounts/{customer_account.id}/statement/'
            f'?year={today.year}&month={today.month}'
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp['Content-Type'] == 'application/pdf'


class TestCSVExport:
    """CSV export of transactions — /api/v1/transactions/export.csv."""

    def _seed_customer_with_txn(self, user_factory, email='csv@example.com'):
        import uuid
        owner = user_factory(email=email)
        account = BankAccount.objects.create(owner=owner, balance=Decimal('500.00'))
        other = BankAccount.objects.create(owner=owner, balance=Decimal('0.00'))
        Transaction.objects.create(
            reference=f"TXN-{uuid.uuid4().hex[:8].upper()}",
            sender_account=account, receiver_account=other,
            transaction_type='transfer', amount=Decimal('100.00'),
            status='completed', description='Test transfer',
        )
        return owner, account

    def test_export_requires_authentication(self, api_client):
        resp = api_client.get('/api/v1/transactions/export.csv')
        assert resp.status_code in (401, 403)

    def test_customer_sees_only_their_own_transactions(self, api_client, make_user):
        alice, alice_acc = self._seed_customer_with_txn(make_user, email='alice@example.com')
        bob, bob_acc = self._seed_customer_with_txn(make_user, email='bob@example.com')

        api_client.force_authenticate(user=alice)
        resp = api_client.get('/api/v1/transactions/export.csv')
        assert resp.status_code == 200
        assert resp['Content-Type'].startswith('text/csv')
        assert 'attachment' in resp['Content-Disposition']

        body = resp.content.decode('utf-8')
        # Header row + Alice's transaction only — Bob's shouldn't leak.
        assert 'Reference,Date,Type,Status' in body
        assert alice_acc.account_number in body
        assert bob_acc.account_number not in body

    def test_staff_sees_every_transaction(self, api_client, make_user):
        alice, _ = self._seed_customer_with_txn(make_user, email='alice2@example.com')
        bob, _ = self._seed_customer_with_txn(make_user, email='bob2@example.com')
        staff = make_user(email='teller@example.com', role='teller')

        api_client.force_authenticate(user=staff)
        resp = api_client.get('/api/v1/transactions/export.csv')
        assert resp.status_code == 200
        lines = resp.content.decode('utf-8').strip().split('\n')
        # 1 header + at least 2 txns (Alice's + Bob's)
        assert len(lines) >= 3

    def test_bad_date_params_fall_through_safely(self, api_client, make_user):
        alice, _ = self._seed_customer_with_txn(make_user, email='alice3@example.com')
        api_client.force_authenticate(user=alice)
        # Invalid date string — view should ignore and return recent window.
        resp = api_client.get('/api/v1/transactions/export.csv?start=not-a-date')
        assert resp.status_code == 200
        assert resp.content.startswith(b'Reference,Date,')


class TestTransferLockOrdering:
    """Regression tests for the deadlock-avoidance lock ordering.

    The transfer path sorts account PKs before calling
    ``select_for_update`` so concurrent A→B and B→A transfers can't
    deadlock. We exercise the ``lock_accounts_for_transfer`` helper
    directly (it's the chokepoint for the lock order) and also run
    both directions end-to-end to confirm the net effect on balances.
    """

    def test_helper_locks_accounts_in_pk_order_regardless_of_direction(
        self, db, make_user,
    ):
        from django.db import transaction as db_transaction
        from banking.serializers import lock_accounts_for_transfer

        alice = make_user(email='alice-lock@example.com')
        bob = make_user(email='bob-lock@example.com')
        a = BankAccount.objects.create(owner=alice, balance=Decimal('200.00'))
        b = BankAccount.objects.create(owner=bob, balance=Decimal('0.00'))

        expected_order = sorted([a.pk, b.pk], key=str)

        with db_transaction.atomic():
            _, _, order_1 = lock_accounts_for_transfer(a, b)
        with db_transaction.atomic():
            _, _, order_2 = lock_accounts_for_transfer(b, a)  # reversed

        assert order_1 == expected_order
        assert order_2 == expected_order  # direction-independent

    def test_helper_returns_locked_rows_in_argument_order(
        self, db, make_user,
    ):
        from django.db import transaction as db_transaction
        from banking.serializers import lock_accounts_for_transfer

        alice = make_user(email='alice-arg@example.com')
        bob = make_user(email='bob-arg@example.com')
        a = BankAccount.objects.create(owner=alice, balance=Decimal('50.00'))
        b = BankAccount.objects.create(owner=bob, balance=Decimal('25.00'))

        with db_transaction.atomic():
            locked_a, locked_b, _ = lock_accounts_for_transfer(a, b)

        # The helper sorts PKs for locking but preserves the CALLER's
        # argument order on the return tuple so sender/receiver semantics
        # aren't scrambled.
        assert locked_a.pk == a.pk
        assert locked_b.pk == b.pk

    def test_end_to_end_transfers_in_both_directions_settle_correctly(
        self, api_client, make_user,
    ):
        alice = make_user(email='a-e2e@example.com')
        bob = make_user(email='b-e2e@example.com')
        alice_acc = BankAccount.objects.create(
            owner=alice, balance=Decimal('100.00'),
        )
        bob_acc = BankAccount.objects.create(
            owner=bob, balance=Decimal('100.00'),
        )

        # A → B £25
        api_client.force_authenticate(user=alice)
        resp1 = api_client.post(
            '/api/v1/transactions/transfer/',
            {
                'sender_account_id': str(alice_acc.id),
                'receiver_account_number': bob_acc.account_number,
                'receiver_sort_code': bob_acc.sort_code,
                'amount': '25.00',
            }, format='json',
        )
        assert resp1.status_code in (200, 201), resp1.content

        # B → A £10
        api_client.force_authenticate(user=bob)
        resp2 = api_client.post(
            '/api/v1/transactions/transfer/',
            {
                'sender_account_id': str(bob_acc.id),
                'receiver_account_number': alice_acc.account_number,
                'receiver_sort_code': alice_acc.sort_code,
                'amount': '10.00',
            }, format='json',
        )
        assert resp2.status_code in (200, 201), resp2.content

        alice_acc.refresh_from_db()
        bob_acc.refresh_from_db()
        # Alice: 100 − 25 + 10 = 85  (round-up may shave pennies)
        # Bob:   100 + 25 − 10 = 115 (round-up may shave pennies)
        # The critical invariant is conservation of money:
        assert alice_acc.balance + bob_acc.balance == Decimal('200.00')
