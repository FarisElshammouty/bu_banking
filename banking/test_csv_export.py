"""
Tests for the asynchronous CSV export pipeline.

Celery is configured with `CELERY_TASK_ALWAYS_EAGER = True` in
`settings_local.py`, so `.delay()` runs the task inline and we can
assert on the produced file without spinning up a real worker.
"""
import csv
import io

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from banking.models import BankAccount, CsvExport, Transaction

User = get_user_model()


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def customer(db):
    return User.objects.create_user(
        email='exporter@example.com',
        username='exporter',
        password='ExportPass123!',
        first_name='CSV',
        last_name='Exporter',
        role=User.Role.CUSTOMER,
    )


@pytest.fixture
def other_customer(db):
    return User.objects.create_user(
        email='other@example.com',
        username='other',
        password='OtherPass123!',
        first_name='Other',
        last_name='Customer',
        role=User.Role.CUSTOMER,
    )


@pytest.fixture
def account(customer):
    return BankAccount.objects.create(
        owner=customer,
        account_type=BankAccount.AccountType.CURRENT,
        balance=1000,
    )


@pytest.fixture
def other_account(other_customer):
    return BankAccount.objects.create(
        owner=other_customer,
        account_type=BankAccount.AccountType.CURRENT,
        balance=500,
    )


@pytest.fixture
def transactions(account):
    return [
        Transaction.objects.create(
            sender_account=account,
            transaction_type=Transaction.TransactionType.WITHDRAWAL,
            amount='10.00',
            status=Transaction.TransactionStatus.COMPLETED,
            description=f'Tx {i}',
            initiated_by=account.owner,
        )
        for i in range(5)
    ]


@pytest.fixture
def auth_client(api_client, customer):
    api_client.force_authenticate(user=customer)
    return api_client


class TestCreateExport:
    def test_create_export_returns_completed_status(
        self, auth_client, customer, transactions,
    ):
        response = auth_client.post(
            '/api/v1/transactions/exports/create/', {}, format='json',
        )
        assert response.status_code == 202, response.data
        # Eager Celery means the task already finished by the time the
        # view returns — status should be `completed` and a download_url
        # should be populated.
        assert response.data['status'] == 'completed'
        assert response.data['row_count'] == 5
        assert response.data['download_url'].endswith(
            f"/api/v1/transactions/exports/{response.data['id']}/download/"
        )

    def test_create_export_unauthenticated_rejected(self, api_client):
        response = api_client.post(
            '/api/v1/transactions/exports/create/', {}, format='json',
        )
        assert response.status_code in (401, 403)

    def test_create_export_validates_date_range(self, auth_client, customer):
        response = auth_client.post(
            '/api/v1/transactions/exports/create/',
            {'start': '2026-05-01', 'end': '2026-04-01'},
            format='json',
        )
        assert response.status_code == 400
        assert 'end' in response.data

    def test_create_export_persists_filters(self, auth_client, customer):
        response = auth_client.post(
            '/api/v1/transactions/exports/create/',
            {'start': '2026-01-01', 'end': '2026-04-01'},
            format='json',
        )
        assert response.status_code == 202
        export = CsvExport.objects.get(pk=response.data['id'])
        assert export.filters == {
            'start': '2026-01-01', 'end': '2026-04-01',
        }


class TestExportListAndDetail:
    def test_user_only_sees_own_exports(
        self, auth_client, customer, other_customer,
    ):
        # One export each
        mine = CsvExport.objects.create(user=customer, filters={})
        theirs = CsvExport.objects.create(user=other_customer, filters={})

        response = auth_client.get('/api/v1/transactions/exports/')
        assert response.status_code == 200
        ids = [item['id'] for item in response.data['results']]
        assert str(mine.id) in ids
        assert str(theirs.id) not in ids

    def test_detail_404s_other_users_export(
        self, auth_client, other_customer,
    ):
        theirs = CsvExport.objects.create(user=other_customer, filters={})
        response = auth_client.get(f'/api/v1/transactions/exports/{theirs.id}/')
        assert response.status_code == 404


class TestDownload:
    def test_download_returns_csv_content(
        self, auth_client, customer, transactions,
    ):
        create = auth_client.post(
            '/api/v1/transactions/exports/create/', {}, format='json',
        )
        assert create.status_code == 202
        export_id = create.data['id']

        download = auth_client.get(
            f'/api/v1/transactions/exports/{export_id}/download/',
        )
        assert download.status_code == 200
        assert download['Content-Type'].startswith('text/csv')
        assert 'attachment' in download['Content-Disposition']

        # CSV should have the header + one row per transaction.
        content = download.content.decode('utf-8')
        reader = csv.reader(io.StringIO(content))
        rows = list(reader)
        assert rows[0] == [
            'Reference', 'Date', 'Type', 'Status',
            'Sender Account', 'Receiver Account',
            'Amount (GBP)', 'Description',
            'Risk Score', 'Flagged',
        ]
        assert len(rows) == 1 + len(transactions)

    def test_download_pending_export_returns_409(
        self, auth_client, customer,
    ):
        # Build an export but don't run the task — leave it pending.
        export = CsvExport.objects.create(
            user=customer, filters={}, status=CsvExport.Status.PENDING,
        )
        response = auth_client.get(
            f'/api/v1/transactions/exports/{export.id}/download/',
        )
        assert response.status_code == 409

    def test_download_blocks_other_users_file(
        self, auth_client, other_customer, other_account,
    ):
        # Build a completed export for the OTHER user — current client
        # must not be able to grab it via the URL.
        other_client = APIClient()
        other_client.force_authenticate(user=other_customer)
        create = other_client.post(
            '/api/v1/transactions/exports/create/', {}, format='json',
        )
        assert create.status_code == 202
        their_id = create.data['id']

        # Auth_client (the customer fixture) attempts to download it.
        response = auth_client.get(
            f'/api/v1/transactions/exports/{their_id}/download/',
        )
        assert response.status_code == 404


class TestStaffScope:
    def test_admin_sees_all_transactions_in_export(
        self, api_client, db, account, transactions, other_account,
    ):
        # A second customer makes a transaction too.
        Transaction.objects.create(
            sender_account=other_account,
            transaction_type=Transaction.TransactionType.WITHDRAWAL,
            amount='5.00',
            status=Transaction.TransactionStatus.COMPLETED,
            description='Other customer tx',
            initiated_by=other_account.owner,
        )

        admin = User.objects.create_user(
            email='admin-export@example.com',
            username='adminexport',
            password='AdminPass123!',
            first_name='Admin',
            last_name='Export',
            role=User.Role.ADMIN,
        )
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            '/api/v1/transactions/exports/create/', {}, format='json',
        )
        assert response.status_code == 202
        # 5 transactions from the customer fixture + 1 from other_customer
        assert response.data['row_count'] == 6
