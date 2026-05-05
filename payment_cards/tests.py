"""
Tests for the payment_cards integration.

We mock ``requests.get`` rather than hitting the live payment network —
the upstream is a third-party hosted service and unreliable to depend on
in CI. The client itself is thin enough that a few targeted tests cover
the happy path, the upstream-error pass-through, and the key-not-set
fail-fast.
"""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import pytest
import requests
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from payment_cards.client import (
    PaymentNetworkError, get_bank, get_cards_summary,
)
from payment_cards.terminal import TerminalError

User = get_user_model()


@pytest.fixture
def admin_client(db, settings):
    """Authenticated APIClient as an admin user (the only role allowed)."""
    settings.PAYMENT_API_KEY = 'test-api-key'
    settings.PAYMENT_BANK_ID = 'test-bank-id'
    settings.PAYMENT_NETWORK_URL = 'https://payments.test'
    user = User.objects.create_user(
        email='admin@test.local', password='Pass1234!',
        username='admin_pc', role=User.Role.ADMIN,
        is_staff=True, is_superuser=True,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def customer_client(db, settings):
    """A customer — should be 403'd from these endpoints."""
    settings.PAYMENT_API_KEY = 'test-api-key'
    user = User.objects.create_user(
        email='cust@test.local', password='Pass1234!',
        username='cust_pc', role=User.Role.CUSTOMER,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _mock_response(json_body, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_body
    resp.text = str(json_body)
    return resp


# ── Client unit tests ──────────────────────────────────────────────────


@patch('payment_cards.client.requests.get')
def test_get_bank_happy_path(mock_get, settings):
    settings.PAYMENT_API_KEY = 'k'
    mock_get.return_value = _mock_response(
        {'id': 'b1', 'name': 'Team 5', 'balance': 100},
    )
    data = get_bank()
    assert data['name'] == 'Team 5'
    assert data['balance'] == 100
    # X-API-Key must be on the request
    _, kwargs = mock_get.call_args
    assert kwargs['headers']['X-API-Key'] == 'k'


@patch('payment_cards.client.requests.get')
def test_get_cards_summary_happy_path(mock_get, settings):
    settings.PAYMENT_API_KEY = 'k'
    mock_get.return_value = _mock_response({
        'bank_id': 'b1', 'bank_name': 'Team 5',
        'total_budget': 100, 'issued': 30,
        'remaining_to_issue': 70, 'current_spendable': 23.5,
        'cards': [],
    })
    data = get_cards_summary()
    assert data['total_budget'] == 100
    assert data['cards'] == []


@patch('payment_cards.client.requests.get')
def test_upstream_4xx_is_payment_network_error(mock_get, settings):
    settings.PAYMENT_API_KEY = 'k'
    mock_get.return_value = _mock_response(
        {'error': 'X-API-Key required'}, status_code=401,
    )
    with pytest.raises(PaymentNetworkError) as exc_info:
        get_bank()
    assert exc_info.value.status == 401
    assert 'error' in exc_info.value.body


@patch('payment_cards.client.requests.get')
def test_network_failure_becomes_502(mock_get, settings):
    settings.PAYMENT_API_KEY = 'k'
    mock_get.side_effect = requests.ConnectionError('boom')
    with pytest.raises(PaymentNetworkError) as exc_info:
        get_bank()
    assert exc_info.value.status == 502


def test_missing_api_key_fails_fast(settings):
    settings.PAYMENT_API_KEY = ''
    with pytest.raises(PaymentNetworkError) as exc_info:
        get_bank()
    assert exc_info.value.status == 503
    assert 'PAYMENT_API_KEY' in str(exc_info.value)


# ── View tests (RBAC + proxy behaviour) ────────────────────────────────


@patch('payment_cards.views.get_bank')
def test_bank_endpoint_returns_upstream(mock_get_bank, admin_client):
    mock_get_bank.return_value = {
        'id': 'b1', 'name': 'Team 5', 'balance': 100, 'api_key': 'leak',
    }
    resp = admin_client.get('/api/v1/payment-cards/bank/')
    assert resp.status_code == 200
    # The view must strip api_key even if upstream includes it.
    assert 'api_key' not in resp.json()
    assert resp.json()['balance'] == 100


@patch('payment_cards.views.get_cards_summary')
def test_cards_endpoint_returns_upstream(mock_summary, admin_client):
    mock_summary.return_value = {
        'bank_id': 'b1', 'bank_name': 'Team 5',
        'total_budget': 100, 'issued': 0,
        'remaining_to_issue': 100, 'current_spendable': 0,
        'cards': [],
    }
    resp = admin_client.get('/api/v1/payment-cards/cards/')
    assert resp.status_code == 200
    assert resp.json()['total_budget'] == 100


@patch('payment_cards.views.get_bank')
def test_upstream_error_is_passed_through(mock_get_bank, admin_client):
    mock_get_bank.side_effect = PaymentNetworkError(
        'upstream 403', status=403, body={'error': 'blocked'},
    )
    resp = admin_client.get('/api/v1/payment-cards/bank/')
    assert resp.status_code == 403
    assert resp.json()['upstream']['error'] == 'blocked'


def test_customer_cannot_access_bank_endpoint(customer_client):
    resp = customer_client.get('/api/v1/payment-cards/bank/')
    assert resp.status_code == 403


def test_customer_cannot_access_cards_endpoint(customer_client):
    resp = customer_client.get('/api/v1/payment-cards/cards/')
    assert resp.status_code == 403


def test_unauthenticated_is_401():
    client = APIClient()
    resp = client.get('/api/v1/payment-cards/bank/')
    assert resp.status_code == 401


# ── Local-terminal proxy view tests ────────────────────────────────────


@patch('payment_cards.views.get_readers')
def test_reader_status_returns_terminal_payload(mock_readers, admin_client):
    mock_readers.return_value = {'readers': ['ACR122U'], 'selected': 0}
    resp = admin_client.get('/api/v1/payment-cards/reader/')
    assert resp.status_code == 200
    assert resp.json()['selected'] == 0


@patch('payment_cards.views.get_readers')
def test_reader_status_503_when_terminal_down(mock_readers, admin_client):
    mock_readers.side_effect = TerminalError(
        'NFC terminal is not running.', status=503,
    )
    resp = admin_client.get('/api/v1/payment-cards/reader/')
    assert resp.status_code == 503
    assert 'not running' in resp.json()['detail']


@patch('payment_cards.views.program_card')
def test_program_card_happy_path(mock_program, admin_client, settings):
    settings.PAYMENT_BANK_ID = 'b1'
    settings.PAYMENT_API_KEY = 'k'
    mock_program.return_value = {
        'verified': 'b1|0000000000000011',
        'payload': 'b1|0000000000000011',
        'registration': {'already': False, 'status': 201, 'body': {}},
    }
    resp = admin_client.post(
        '/api/v1/payment-cards/program/',
        {'account_number': '0000000000000011', 'amount': 10},
        format='json',
    )
    assert resp.status_code == 200
    assert resp.json()['verified'].endswith('|0000000000000011')
    # Server-side filled bank_id + api_key from settings (browser never sees them)
    _, kwargs = mock_program.call_args
    assert kwargs['bank_id'] == 'b1'
    assert kwargs['issuer_api_key'] == 'k'
    assert kwargs['amount'] == 10
    assert kwargs['account_number'] == '0000000000000011'


def test_program_card_validates_account_number(admin_client):
    resp = admin_client.post(
        '/api/v1/payment-cards/program/',
        {'account_number': 'abc', 'amount': 10},
        format='json',
    )
    assert resp.status_code == 400
    assert 'account_number' in resp.json()['detail']


def test_program_card_validates_amount_range(admin_client):
    # Over £10 cap
    resp = admin_client.post(
        '/api/v1/payment-cards/program/',
        {'account_number': '1', 'amount': 50},
        format='json',
    )
    assert resp.status_code == 400
    # Zero
    resp = admin_client.post(
        '/api/v1/payment-cards/program/',
        {'account_number': '1', 'amount': 0},
        format='json',
    )
    assert resp.status_code == 400


@patch('payment_cards.views.charge_card')
def test_charge_card_happy_path(mock_charge, admin_client):
    mock_charge.return_value = {
        'card': 'b1|0000000000000001',
        'result': {
            'response_code': '00',
            'authorization_code': '637830',
            'amount': 2.5,
        },
    }
    resp = admin_client.post(
        '/api/v1/payment-cards/charge/',
        {'amount': 2.5},
        format='json',
    )
    assert resp.status_code == 200
    assert resp.json()['result']['authorization_code'] == '637830'


@patch('payment_cards.views.charge_card')
def test_charge_card_propagates_decline(mock_charge, admin_client):
    mock_charge.side_effect = TerminalError(
        'card declined', status=400,
        body={'card': 'b1|0000000000000001',
              'result': {'response_code': '51', 'reason': 'insufficient'}},
    )
    resp = admin_client.post(
        '/api/v1/payment-cards/charge/',
        {'amount': 99},
        format='json',
    )
    assert resp.status_code == 400
    assert resp.json()['upstream']['result']['response_code'] == '51'


@patch('payment_cards.views.charge_card')
def test_charge_card_408_when_no_tap(mock_charge, admin_client):
    mock_charge.side_effect = TerminalError(
        'no tap', status=408,
    )
    resp = admin_client.post(
        '/api/v1/payment-cards/charge/',
        {'amount': 1},
        format='json',
    )
    assert resp.status_code == 408


def test_charge_card_validates_amount(admin_client):
    resp = admin_client.post(
        '/api/v1/payment-cards/charge/',
        {'amount': -5},
        format='json',
    )
    assert resp.status_code == 400


def test_customer_cannot_program_or_charge(customer_client):
    resp = customer_client.post(
        '/api/v1/payment-cards/program/',
        {'account_number': '1', 'amount': 5},
        format='json',
    )
    assert resp.status_code == 403
    resp = customer_client.post(
        '/api/v1/payment-cards/charge/',
        {'amount': 5},
        format='json',
    )
    assert resp.status_code == 403


# ── Customer-linked card flows ─────────────────────────────────────────


import uuid
from decimal import Decimal as _Dec
from django.utils import timezone

import pytest as _pytest

from banking.models import BankAccount as _BankAccount
from payment_cards.models import PaymentCard as _PaymentCard
from payment_cards.models import PaymentCardCharge as _PaymentCardCharge
from payment_cards.services import (
    _next_card_number, sync_charges_from_network, IssuanceError,
    issue_card_to_customer,
)


@_pytest.fixture
def alice(db):
    return User.objects.create_user(
        email='alice_pc@test.local', username='alice_pc',
        password='Pass1234!', role=User.Role.CUSTOMER,
    )


@_pytest.fixture
def alice_account(alice):
    return _BankAccount.objects.create(
        owner=alice,
        account_type=_BankAccount.AccountType.CURRENT,
        balance=_Dec('1000.00'),
        sort_code='12-34-56',
    )


@_pytest.fixture
def admin_user(db, settings):
    settings.PAYMENT_API_KEY = 'k'
    settings.PAYMENT_BANK_ID = 'b1'
    return User.objects.create_user(
        email='admin_pc@test.local', username='admin_pc',
        password='Pass1234!', role=User.Role.ADMIN,
        is_staff=True, is_superuser=True,
    )


def test_next_card_number_picks_lowest_unused():
    assert _next_card_number([]) == '0000000000000001'
    assert _next_card_number(['0000000000000001']) == '0000000000000002'
    # Skips gaps correctly — picks the first hole
    nums = ['0000000000000001', '0000000000000003']
    assert _next_card_number(nums) == '0000000000000002'


@patch('payment_cards.services.program_card')
def test_issue_card_happy_path(mock_program, alice, alice_account, admin_user, settings):
    settings.PAYMENT_API_KEY = 'k'
    settings.PAYMENT_BANK_ID = 'b1'
    mock_program.return_value = {'verified': 'b1|0000000000000001'}

    result = issue_card_to_customer(
        cardholder=alice,
        linked_account=alice_account,
        amount=_Dec('10'),
        issued_by=admin_user,
        nickname='Daily spend',
    )
    # Account debited
    alice_account.refresh_from_db()
    assert alice_account.balance == _Dec('990.00')
    # Card persisted with correct relationships
    assert result.card.cardholder == alice
    assert result.card.linked_account == alice_account
    assert result.card.starting_balance == _Dec('10')
    assert result.card.nickname == 'Daily spend'
    # Internal Transaction booked
    assert result.transaction.amount == _Dec('10')
    assert result.transaction.sender_account_id == alice_account.id
    assert result.transaction.receiver_account_id is None


@patch('payment_cards.services.program_card')
def test_issue_card_rejects_amount_over_10(mock_program, alice, alice_account, admin_user):
    with _pytest.raises(IssuanceError) as exc_info:
        issue_card_to_customer(
            cardholder=alice, linked_account=alice_account,
            amount=_Dec('15'), issued_by=admin_user,
        )
    assert exc_info.value.status == 400
    # Network was NOT called — pre-flight rejected
    assert not mock_program.called


@patch('payment_cards.services.program_card')
def test_issue_card_rejects_insufficient_balance(mock_program, alice, admin_user):
    poor_account = _BankAccount.objects.create(
        owner=alice,
        account_type=_BankAccount.AccountType.CURRENT,
        balance=_Dec('2.00'),
        sort_code='12-34-56',
    )
    with _pytest.raises(IssuanceError) as exc_info:
        issue_card_to_customer(
            cardholder=alice, linked_account=poor_account,
            amount=_Dec('10'), issued_by=admin_user,
        )
    assert 'insufficient' in str(exc_info.value).lower()
    assert not mock_program.called


@patch('payment_cards.services.program_card')
def test_issue_card_rejects_account_owned_by_other_user(
    mock_program, alice, alice_account, admin_user,
):
    bob = User.objects.create_user(
        email='bob_pc@test.local', username='bob_pc',
        password='Pass1234!', role=User.Role.CUSTOMER,
    )
    with _pytest.raises(IssuanceError) as exc_info:
        issue_card_to_customer(
            cardholder=bob, linked_account=alice_account,
            amount=_Dec('5'), issued_by=admin_user,
        )
    assert 'does not belong' in str(exc_info.value)
    assert not mock_program.called


# ── Sync task tests ────────────────────────────────────────────────────


@patch('payment_cards.services.get_cards_summary')
@patch('payment_cards.services.get_transactions')
def test_sync_imports_new_charges(mock_txs, mock_summary, alice, alice_account, admin_user, settings):
    settings.PAYMENT_API_KEY = 'k'
    settings.PAYMENT_BANK_ID = 'b1'
    # Pre-create a card linked to Alice
    card = _PaymentCard.objects.create(
        card_number='0000000000000001',
        starting_balance=_Dec('10'),
        cardholder=alice,
        linked_account=alice_account,
    )
    mock_summary.return_value = {'cards': [
        {'card_number': '0000000000000001', 'starting_balance': 10, 'balance': 7.5},
    ]}
    mock_txs.return_value = [
        {
            'id': 'tx-abc-1', 'amount': 2.5, 'currency': 'USD',
            'status': 'authorized', 'card_number': '0000000000000001',
            'merchant_id': 'Tesco',
            'authorization_code': '637830',
            'created_at': '2026-05-01 10:32:14',
        },
    ]
    result = sync_charges_from_network()
    assert result['imported'] == 1
    assert result['orphans_created'] == 0
    assert result['balances_updated'] == 1
    charge = _PaymentCardCharge.objects.get(network_tx_id='tx-abc-1')
    assert charge.card == card
    assert charge.amount == _Dec('2.5')
    assert charge.merchant_id == 'Tesco'
    assert charge.auth_code == '637830'
    # Balance got cached on the card
    card.refresh_from_db()
    assert card.network_balance == _Dec('7.5')


@patch('payment_cards.services.get_cards_summary')
@patch('payment_cards.services.get_transactions')
def test_sync_is_idempotent(mock_txs, mock_summary, alice, alice_account, settings):
    settings.PAYMENT_API_KEY = 'k'
    _PaymentCard.objects.create(
        card_number='0000000000000001',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
    )
    mock_summary.return_value = {'cards': [
        {'card_number': '0000000000000001', 'starting_balance': 10, 'balance': 7.5},
    ]}
    mock_txs.return_value = [{
        'id': 'tx-abc-1', 'amount': 2.5, 'currency': 'USD',
        'status': 'authorized', 'card_number': '0000000000000001',
        'merchant_id': 'Tesco', 'authorization_code': '637830',
    }]
    sync_charges_from_network()
    second = sync_charges_from_network()
    assert second['imported'] == 0
    assert second['skipped'] == 1
    # No duplicate
    assert _PaymentCardCharge.objects.filter(network_tx_id='tx-abc-1').count() == 1


@patch('payment_cards.services.get_cards_summary')
@patch('payment_cards.services.get_transactions')
def test_sync_creates_orphan_card_for_unknown_number(mock_txs, mock_summary, settings):
    settings.PAYMENT_API_KEY = 'k'
    mock_summary.return_value = {'cards': [
        {'card_number': '0000000000000099', 'starting_balance': 10, 'balance': 7},
    ]}
    mock_txs.return_value = [{
        'id': 'tx-orphan-1', 'amount': 3.0, 'currency': 'USD',
        'status': 'authorized', 'card_number': '0000000000000099',
        'merchant_id': 'Mystery',
    }]
    result = sync_charges_from_network()
    # Both balance-sync AND charge-sync paths see this card; it's
    # created once by whichever runs first, so orphans_created == 1.
    assert result['orphans_created'] == 1
    orphan = _PaymentCard.objects.get(card_number='0000000000000099')
    assert orphan.cardholder is None
    assert orphan.linked_account is None
    # Charge recorded against the orphan
    assert _PaymentCardCharge.objects.filter(network_tx_id='tx-orphan-1').exists()


# ── View tests ─────────────────────────────────────────────────────────


def test_my_cards_returns_only_own_cards(alice, alice_account, db):
    bob = User.objects.create_user(
        email='bobm@test.local', username='bobm',
        password='Pass1234!', role=User.Role.CUSTOMER,
    )
    bob_account = _BankAccount.objects.create(
        owner=bob, account_type=_BankAccount.AccountType.CURRENT,
        balance=_Dec('500'), sort_code='12-34-57',
    )
    _PaymentCard.objects.create(
        card_number='0000000000000001', starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
    )
    _PaymentCard.objects.create(
        card_number='0000000000000002', starting_balance=_Dec('10'),
        cardholder=bob, linked_account=bob_account,
    )
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.get('/api/v1/payment-cards/my-cards/')
    assert resp.status_code == 200
    data = resp.json()
    assert data['count'] == 1
    assert data['cards'][0]['card_number'] == '0000000000000001'


def test_my_cards_unauthenticated_is_401():
    client = APIClient()
    resp = client.get('/api/v1/payment-cards/my-cards/')
    assert resp.status_code == 401


@patch('payment_cards.services.program_card')
def test_issue_view_creates_card(mock_program, alice, alice_account, admin_user, settings):
    settings.PAYMENT_API_KEY = 'k'
    settings.PAYMENT_BANK_ID = 'b1'
    mock_program.return_value = {'verified': 'b1|0000000000000001'}

    client = APIClient()
    client.force_authenticate(user=admin_user)
    resp = client.post(
        '/api/v1/payment-cards/issue/',
        {
            'cardholder_id': str(alice.id),
            'linked_account_id': str(alice_account.id),
            'amount': 10,
            'nickname': 'Daily',
        },
        format='json',
    )
    assert resp.status_code == 200, resp.json()
    assert resp.json()['card']['cardholder']['email'] == 'alice_pc@test.local'
    alice_account.refresh_from_db()
    assert alice_account.balance == _Dec('990.00')


def test_issue_view_404_unknown_cardholder(alice_account, admin_user):
    client = APIClient()
    client.force_authenticate(user=admin_user)
    resp = client.post(
        '/api/v1/payment-cards/issue/',
        {
            'cardholder_id': str(uuid.uuid4()),
            'linked_account_id': str(alice_account.id),
            'amount': 10,
        },
        format='json',
    )
    assert resp.status_code == 404


def test_customer_cannot_issue_cards(alice, alice_account):
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post(
        '/api/v1/payment-cards/issue/',
        {
            'cardholder_id': str(alice.id),
            'linked_account_id': str(alice_account.id),
            'amount': 5,
        },
        format='json',
    )
    assert resp.status_code == 403


# ── Link / unlink existing cards ───────────────────────────────────────


def test_link_existing_card_to_customer(alice, alice_account, admin_user):
    card = _PaymentCard.objects.create(
        card_number='0000000000000005',
        starting_balance=_Dec('10'),
    )
    client = APIClient()
    client.force_authenticate(user=admin_user)
    resp = client.post(
        f'/api/v1/payment-cards/cards/{card.id}/link/',
        {
            'cardholder_id': str(alice.id),
            'linked_account_id': str(alice_account.id),
            'nickname': 'Test',
        },
        format='json',
    )
    assert resp.status_code == 200
    card.refresh_from_db()
    assert card.cardholder == alice
    assert card.linked_account == alice_account
    assert card.nickname == 'Test'
    # No money moved
    alice_account.refresh_from_db()
    assert alice_account.balance == _Dec('1000.00')


def test_link_rejects_account_not_owned_by_cardholder(alice, alice_account, admin_user, db):
    bob = User.objects.create_user(
        email='bob_link@test.local', username='bob_link',
        password='Pass1234!', role=User.Role.CUSTOMER,
    )
    card = _PaymentCard.objects.create(
        card_number='0000000000000006',
        starting_balance=_Dec('10'),
    )
    client = APIClient()
    client.force_authenticate(user=admin_user)
    resp = client.post(
        f'/api/v1/payment-cards/cards/{card.id}/link/',
        {
            'cardholder_id': str(bob.id),  # Bob, not Alice
            'linked_account_id': str(alice_account.id),  # Alice's account
        },
        format='json',
    )
    assert resp.status_code == 400


def test_unlink_card(alice, alice_account, admin_user):
    card = _PaymentCard.objects.create(
        card_number='0000000000000007',
        starting_balance=_Dec('10'),
        cardholder=alice,
        linked_account=alice_account,
    )
    client = APIClient()
    client.force_authenticate(user=admin_user)
    resp = client.post(f'/api/v1/payment-cards/cards/{card.id}/unlink/')
    assert resp.status_code == 200
    card.refresh_from_db()
    assert card.cardholder is None
    assert card.linked_account is None


def test_customer_cannot_link_or_unlink(alice, alice_account):
    card = _PaymentCard.objects.create(
        card_number='0000000000000008',
        starting_balance=_Dec('10'),
    )
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post(
        f'/api/v1/payment-cards/cards/{card.id}/link/',
        {'cardholder_id': str(alice.id), 'linked_account_id': str(alice_account.id)},
        format='json',
    )
    assert resp.status_code == 403


# ── AccountSerializer total_balance / card_balance ─────────────────────


def test_account_serializer_includes_card_balance(alice, alice_account):
    """When an account has a linked card with a cached balance, the
    serializer exposes ``card_balance`` and a summed ``total_balance``."""
    _PaymentCard.objects.create(
        card_number='0000000000000009',
        starting_balance=_Dec('10'),
        cardholder=alice,
        linked_account=alice_account,
        network_balance=_Dec('7.50'),
    )
    from banking.serializers import BankAccountSerializer
    data = BankAccountSerializer(alice_account).data
    assert data['card_balance'] == '7.50'
    # 1000 (bank) + 7.50 (card) = 1007.50
    assert data['total_balance'] == '1007.50'
    assert data['linked_card_number'] == '0000000000000009'


def test_account_serializer_when_no_card(alice, alice_account):
    """No linked card → card_balance is null, total_balance == balance."""
    from banking.serializers import BankAccountSerializer
    data = BankAccountSerializer(alice_account).data
    assert data['card_balance'] is None
    assert data['total_balance'] == '1000.00'
    assert data['linked_card_number'] is None


# ── Cross-team payment + network directory ─────────────────────────────


@patch('payment_cards.views.get_all_banks')
def test_network_banks_excludes_self_by_default(mock_banks, alice, settings):
    settings.PAYMENT_BANK_ID = 'b1'
    mock_banks.return_value = [
        {'id': 'b1', 'name': 'Us', 'balance': 100, 'blocked': 0, 'auto_approve': 1},
        {'id': 'b2', 'name': 'Them', 'balance': 50, 'blocked': 0, 'auto_approve': 1},
    ]
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.get('/api/v1/payment-cards/network/banks/')
    assert resp.status_code == 200
    names = [b['name'] for b in resp.json()['banks']]
    assert 'Us' not in names
    assert 'Them' in names


@patch('payment_cards.views.get_all_banks')
def test_network_banks_include_self_param(mock_banks, alice, settings):
    settings.PAYMENT_BANK_ID = 'b1'
    mock_banks.return_value = [
        {'id': 'b1', 'name': 'Us', 'balance': 100, 'blocked': 0, 'auto_approve': 1},
    ]
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.get('/api/v1/payment-cards/network/banks/?include_self=1')
    data = resp.json()
    assert any(b['name'] == 'Us' and b['is_self'] for b in data['banks'])


@patch('payment_cards.services.post_authorize')
@patch('payment_cards.views.get_all_banks')
def test_pay_view_charges_and_records(mock_banks, mock_authorize, alice, alice_account, settings):
    settings.PAYMENT_BANK_ID = 'b1'
    settings.PAYMENT_API_KEY = 'k'
    card = _PaymentCard.objects.create(
        card_number='0000000000000061',
        starting_balance=_Dec('10'),
        cardholder=alice,
        linked_account=alice_account,
        network_balance=_Dec('10'),
    )
    mock_banks.return_value = [{'id': 'b2', 'name': 'Other Team'}]
    mock_authorize.return_value = {
        'id': 'tx-pay-1', 'authorization_code': '123456',
        'response_code': '00', 'amount': 2.5,
    }
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post('/api/v1/payment-cards/pay/', {
        'card_id': str(card.id),
        'acquiring_bank_id': 'b2',
        'amount': 2.5,
        'note': 'Coffee',
        # No NFC reader available in tests — skip tap verification.
        'require_tap': False,
    }, format='json')
    assert resp.status_code == 200, resp.json()
    # Local charge persisted
    charge = _PaymentCardCharge.objects.get(network_tx_id='tx-pay-1')
    assert charge.amount == _Dec('2.5')
    assert charge.card == card
    assert charge.note == 'Coffee'
    assert charge.acquiring_bank_id == 'b2'
    # Cached balance optimistically decremented
    card.refresh_from_db()
    assert card.network_balance == _Dec('7.5')


@patch('payment_cards.services.post_authorize')
@patch('payment_cards.views.read_tag')
@patch('payment_cards.views.get_all_banks')
def test_pay_with_correct_tap_succeeds(
    mock_banks, mock_read, mock_authorize, alice, alice_account, settings,
):
    """Tapping the cardholder's assigned card lets the payment through."""
    settings.PAYMENT_BANK_ID = 'b1'
    settings.PAYMENT_API_KEY = 'k'
    card = _PaymentCard.objects.create(
        card_number='0000000000000071',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
        network_balance=_Dec('10'),
    )
    mock_banks.return_value = [{'id': 'b2', 'name': 'Other'}]
    # Tap returns the SAME card_number Alice has linked
    mock_read.return_value = {
        'payload': 'b1|0000000000000071',
        'bank_id': 'b1',
        'card_number': '0000000000000071',
    }
    mock_authorize.return_value = {
        'id': 'tx-tap-1', 'authorization_code': '111111',
        'response_code': '00', 'amount': 1.0,
    }
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post('/api/v1/payment-cards/pay/', {
        'card_id': str(card.id),
        'acquiring_bank_id': 'b2',
        'amount': 1.0,
    }, format='json')
    assert resp.status_code == 200, resp.json()
    assert mock_read.called
    assert mock_authorize.called


@patch('payment_cards.services.post_authorize')
@patch('payment_cards.views.read_tag')
@patch('payment_cards.views.get_all_banks')
def test_pay_with_wrong_tap_is_rejected(
    mock_banks, mock_read, mock_authorize, alice, alice_account, settings,
):
    """Tapping ANY card other than the cardholder's assigned card
    rejects the payment WITHOUT calling /api/authorize. Critical so a
    customer's session can't authorise a charge against a stranger's
    card."""
    settings.PAYMENT_BANK_ID = 'b1'
    settings.PAYMENT_API_KEY = 'k'
    card = _PaymentCard.objects.create(
        card_number='0000000000000072',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
        network_balance=_Dec('10'),
    )
    mock_banks.return_value = [{'id': 'b2', 'name': 'Other'}]
    # Tap returns a DIFFERENT card number
    mock_read.return_value = {
        'payload': 'b1|0000000000000099',
        'bank_id': 'b1',
        'card_number': '0000000000000099',
    }
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post('/api/v1/payment-cards/pay/', {
        'card_id': str(card.id),
        'acquiring_bank_id': 'b2',
        'amount': 1.0,
    }, format='json')
    assert resp.status_code == 400
    body = resp.json()
    assert body.get('wrong_card') is True
    # Authorise was NEVER called — the safety guarantee
    assert not mock_authorize.called


def test_pay_rejects_other_users_card(alice, alice_account, db):
    bob = User.objects.create_user(
        email='bob_pay@test.local', username='bob_pay',
        password='Pass1234!', role=User.Role.CUSTOMER,
    )
    card = _PaymentCard.objects.create(
        card_number='0000000000000062',
        starting_balance=_Dec('10'),
        cardholder=alice,  # Alice owns it
        linked_account=alice_account,
        network_balance=_Dec('10'),
    )
    client = APIClient()
    client.force_authenticate(user=bob)  # Bob tries to pay
    resp = client.post('/api/v1/payment-cards/pay/', {
        'card_id': str(card.id),
        'acquiring_bank_id': 'b2',
        'amount': 1,
        'require_tap': False,
    }, format='json')
    assert resp.status_code == 403


# ── Charge note + dispute ──────────────────────────────────────────────


def test_annotate_charge_attaches_note(alice, alice_account):
    card = _PaymentCard.objects.create(
        card_number='0000000000000063',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
    )
    charge = _PaymentCardCharge.objects.create(
        network_tx_id='tx-note-1', card=card, amount=_Dec('1'),
        merchant_id='Tesco',
    )
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post(
        f'/api/v1/payment-cards/charges/{charge.id}/note/',
        {'note': 'Lunch with Bob'}, format='json',
    )
    assert resp.status_code == 200
    charge.refresh_from_db()
    assert charge.note == 'Lunch with Bob'


def test_dispute_charge_flags_status(alice, alice_account):
    card = _PaymentCard.objects.create(
        card_number='0000000000000064',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
    )
    charge = _PaymentCardCharge.objects.create(
        network_tx_id='tx-disp-1', card=card, amount=_Dec('5'),
    )
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post(
        f'/api/v1/payment-cards/charges/{charge.id}/dispute/',
        {'reason': 'I did not authorise this'}, format='json',
    )
    assert resp.status_code == 200
    charge.refresh_from_db()
    assert charge.dispute_status == 'open'
    assert 'authorise' in charge.dispute_reason


def test_resolve_dispute_admin_only(alice, alice_account):
    card = _PaymentCard.objects.create(
        card_number='0000000000000065',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
    )
    charge = _PaymentCardCharge.objects.create(
        network_tx_id='tx-disp-2', card=card, amount=_Dec('5'),
        dispute_status='open',
    )
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.post(
        f'/api/v1/payment-cards/charges/{charge.id}/resolve-dispute/',
        {'refunded': True}, format='json',
    )
    assert resp.status_code == 403


# ── Update card + insights + velocity ──────────────────────────────────


def test_update_card_switch_funding_account(alice, alice_account):
    other = _BankAccount.objects.create(
        owner=alice, account_type=_BankAccount.AccountType.SAVINGS,
        balance=_Dec('500'), sort_code='12-34-56',
    )
    card = _PaymentCard.objects.create(
        card_number='0000000000000066',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
    )
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.patch(
        f'/api/v1/payment-cards/cards/{card.id}/update/',
        {'linked_account_id': str(other.id), 'nickname': 'Backup'},
        format='json',
    )
    assert resp.status_code == 200
    card.refresh_from_db()
    assert card.linked_account == other
    assert card.nickname == 'Backup'


def test_card_detail_returns_charges_and_insights(alice, alice_account):
    card = _PaymentCard.objects.create(
        card_number='0000000000000067',
        starting_balance=_Dec('10'),
        cardholder=alice, linked_account=alice_account,
    )
    _PaymentCardCharge.objects.create(
        network_tx_id='tx-d-1', card=card, amount=_Dec('1'),
        merchant_id='Tesco', occurred_at=timezone.now(),
    )
    _PaymentCardCharge.objects.create(
        network_tx_id='tx-d-2', card=card, amount=_Dec('2'),
        merchant_id='Costa', occurred_at=timezone.now(),
    )
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.get(f'/api/v1/payment-cards/cards/{card.id}/')
    data = resp.json()
    assert resp.status_code == 200
    assert len(data['charges']) == 2
    assert data['insights']['charge_count'] == 2
    assert data['insights']['total_spent'] == '3.00'
    merchants = [m['merchant'] for m in data['insights']['top_merchants']]
    assert 'Tesco' in merchants
    assert 'Costa' in merchants


def test_velocity_endpoint_requires_compliance_or_admin(alice, alice_account):
    client = APIClient()
    client.force_authenticate(user=alice)
    resp = client.get('/api/v1/payment-cards/velocity/')
    assert resp.status_code == 403


