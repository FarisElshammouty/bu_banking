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
