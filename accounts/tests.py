"""
Tests for the accounts app - authentication, registration, and user management.
"""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

User = get_user_model()


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def customer_user(db):
    user = User.objects.create_user(
        email='testcustomer@example.com',
        username='testcustomer',
        password='TestPass123!',
        first_name='Test',
        last_name='Customer',
        role=User.Role.CUSTOMER,
    )
    return user


@pytest.fixture
def admin_user(db):
    user = User.objects.create_user(
        email='testadmin@example.com',
        username='testadmin',
        password='TestPass123!',
        first_name='Test',
        last_name='Admin',
        role=User.Role.ADMIN,
    )
    return user


@pytest.fixture
def auth_client(api_client, customer_user):
    """Returns an authenticated API client for a customer."""
    api_client.force_authenticate(user=customer_user)
    return api_client


@pytest.fixture
def admin_client(api_client, admin_user):
    """Returns an authenticated API client for an admin."""
    api_client.force_authenticate(user=admin_user)
    return api_client


# ── Registration Tests ──

class TestRegistration:
    def test_register_success(self, api_client, db):
        data = {
            'email': 'newuser@example.com',
            'username': 'newuser',
            'first_name': 'New',
            'last_name': 'User',
            'password': 'SecurePass123!',
            'password_confirm': 'SecurePass123!',
        }
        response = api_client.post('/api/v1/auth/register/', data)
        assert response.status_code == status.HTTP_201_CREATED
        assert 'tokens' in response.data
        assert response.data['user']['role'] == 'customer'

    def test_register_password_mismatch(self, api_client, db):
        data = {
            'email': 'newuser@example.com',
            'username': 'newuser',
            'first_name': 'New',
            'last_name': 'User',
            'password': 'SecurePass123!',
            'password_confirm': 'DifferentPass123!',
        }
        response = api_client.post('/api/v1/auth/register/', data)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_register_duplicate_email(self, api_client, customer_user):
        data = {
            'email': customer_user.email,
            'username': 'anotheruser',
            'first_name': 'Another',
            'last_name': 'User',
            'password': 'SecurePass123!',
            'password_confirm': 'SecurePass123!',
        }
        response = api_client.post('/api/v1/auth/register/', data)
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ── Login Tests ──

class TestLogin:
    def test_login_success(self, api_client, customer_user):
        response = api_client.post('/api/v1/auth/login/', {
            'email': 'testcustomer@example.com',
            'password': 'TestPass123!',
        })
        assert response.status_code == status.HTTP_200_OK
        assert 'access' in response.data
        assert 'refresh' in response.data

    def test_login_wrong_password(self, api_client, customer_user):
        response = api_client.post('/api/v1/auth/login/', {
            'email': 'testcustomer@example.com',
            'password': 'WrongPassword!',
        })
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Profile Tests ──

class TestProfile:
    def test_get_profile(self, auth_client, customer_user):
        response = auth_client.get('/api/v1/users/me/')
        assert response.status_code == status.HTTP_200_OK
        assert response.data['email'] == customer_user.email

    def test_update_profile(self, auth_client):
        response = auth_client.patch('/api/v1/users/me/', {
            'phone_number': '07700900099',
        })
        assert response.status_code == status.HTTP_200_OK

    def test_unauthenticated_profile(self, api_client, db):
        response = api_client.get('/api/v1/users/me/')
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Admin User Management Tests ──

class TestAdminUserManagement:
    def test_admin_list_users(self, admin_client, customer_user):
        response = admin_client.get('/api/v1/users/')
        assert response.status_code == status.HTTP_200_OK

    def test_customer_cannot_list_users(self, auth_client):
        response = auth_client.get('/api/v1/users/')
        assert response.status_code == status.HTTP_403_FORBIDDEN


# ── Model Tests ──

class TestUserModel:
    def test_user_str(self, customer_user):
        assert 'Customer' in str(customer_user)

    def test_role_properties(self, customer_user, admin_user):
        assert customer_user.is_customer is True
        assert customer_user.is_bank_admin is False
        assert admin_user.is_bank_admin is True
        assert admin_user.is_staff_role is True


# ──────────────────────────────────────────────
# 2FA (TOTP) Tests
# ──────────────────────────────────────────────

class TestTwoFactorAuth:
    def test_enroll_returns_qr_and_secret(self, api_client, customer_user):
        api_client.force_authenticate(user=customer_user)
        resp = api_client.post('/api/v1/auth/2fa/enroll/')
        assert resp.status_code == status.HTTP_200_OK
        assert 'secret' in resp.data
        assert 'qr_code' in resp.data
        assert resp.data['qr_code'].startswith('data:image/png;base64,')

        customer_user.refresh_from_db()
        assert customer_user.totp_secret != ''
        # Not enabled until verified
        assert customer_user.totp_enabled is False

    def test_verify_enables_2fa_and_returns_backup_codes(self, api_client, customer_user):
        import pyotp
        api_client.force_authenticate(user=customer_user)
        api_client.post('/api/v1/auth/2fa/enroll/')
        customer_user.refresh_from_db()
        valid_code = pyotp.TOTP(customer_user.totp_secret).now()

        resp = api_client.post('/api/v1/auth/2fa/verify/', {'code': valid_code}, format='json')
        assert resp.status_code == status.HTTP_200_OK
        assert len(resp.data['backup_codes']) == 10

        customer_user.refresh_from_db()
        assert customer_user.totp_enabled is True

    def test_verify_rejects_invalid_code(self, api_client, customer_user):
        api_client.force_authenticate(user=customer_user)
        api_client.post('/api/v1/auth/2fa/enroll/')
        resp = api_client.post('/api/v1/auth/2fa/verify/', {'code': '000000'}, format='json')
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_status_endpoint(self, api_client, customer_user):
        api_client.force_authenticate(user=customer_user)
        resp = api_client.get('/api/v1/auth/2fa/status/')
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data['totp_enabled'] is False

    def test_login_requires_otp_when_2fa_enabled(self, api_client, customer_user):
        import pyotp
        # Enable 2FA directly
        customer_user.totp_secret = pyotp.random_base32()
        customer_user.totp_enabled = True
        customer_user.save()

        # Login without OTP should fail
        resp = api_client.post('/api/v1/auth/login/', {
            'email': customer_user.email,
            'password': 'TestPass123!',
        }, format='json')
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert 'otp' in resp.data or 'otp_required' in resp.data

        # Login with OTP should succeed
        code = pyotp.TOTP(customer_user.totp_secret).now()
        resp = api_client.post('/api/v1/auth/login/', {
            'email': customer_user.email,
            'password': 'TestPass123!',
            'otp': code,
        }, format='json')
        assert resp.status_code == status.HTTP_200_OK
        assert 'access' in resp.data

    def test_backup_code_consumed_on_login(self, api_client, customer_user):
        import pyotp
        customer_user.totp_secret = pyotp.random_base32()
        customer_user.totp_enabled = True
        customer_user.backup_codes = ['ABCD1234', 'EFGH5678']
        customer_user.save()

        resp = api_client.post('/api/v1/auth/login/', {
            'email': customer_user.email,
            'password': 'TestPass123!',
            'otp': 'ABCD1234',
        }, format='json')
        assert resp.status_code == status.HTTP_200_OK

        customer_user.refresh_from_db()
        assert 'ABCD1234' not in customer_user.backup_codes
        assert 'EFGH5678' in customer_user.backup_codes

    def test_disable_2fa_requires_password_and_code(self, api_client, customer_user):
        import pyotp
        customer_user.totp_secret = pyotp.random_base32()
        customer_user.totp_enabled = True
        customer_user.backup_codes = ['BACKUP01', 'BACKUP02']
        customer_user.save()
        api_client.force_authenticate(user=customer_user)

        # Wrong password
        resp = api_client.post('/api/v1/auth/2fa/disable/', {
            'password': 'wrong',
            'code': pyotp.TOTP(customer_user.totp_secret).now(),
        }, format='json')
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

        # Wrong OTP
        resp = api_client.post('/api/v1/auth/2fa/disable/', {
            'password': 'TestPass123!',
            'code': '000000',
        }, format='json')
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

        # Correct password + OTP disables it
        resp = api_client.post('/api/v1/auth/2fa/disable/', {
            'password': 'TestPass123!',
            'code': pyotp.TOTP(customer_user.totp_secret).now(),
        }, format='json')
        assert resp.status_code == status.HTTP_200_OK
        customer_user.refresh_from_db()
        assert customer_user.totp_enabled is False
        assert customer_user.totp_secret == ''
        assert customer_user.backup_codes == []

    def test_disable_2fa_accepts_backup_code(self, api_client, customer_user):
        import pyotp
        customer_user.totp_secret = pyotp.random_base32()
        customer_user.totp_enabled = True
        customer_user.backup_codes = ['BACKUP99']
        customer_user.save()
        api_client.force_authenticate(user=customer_user)

        resp = api_client.post('/api/v1/auth/2fa/disable/', {
            'password': 'TestPass123!',
            'code': 'backup99',  # case-insensitive consumption
        }, format='json')
        assert resp.status_code == status.HTTP_200_OK
        customer_user.refresh_from_db()
        assert customer_user.totp_enabled is False

    def test_disable_2fa_when_not_enabled(self, api_client, customer_user):
        api_client.force_authenticate(user=customer_user)
        resp = api_client.post('/api/v1/auth/2fa/disable/', {
            'password': 'TestPass123!',
            'code': '123456',
        }, format='json')
        assert resp.status_code == status.HTTP_400_BAD_REQUEST


class TestAdminDashboard:
    """Admin system-health dashboard & quick health probe."""

    def _make_admin(self):
        return User.objects.create_user(
            email='sysadmin@example.com', username='sysadmin',
            password='TestPass123!', role=User.Role.ADMIN,
        )

    def _make_customer(self):
        return User.objects.create_user(
            email='cx@example.com', username='cx',
            password='TestPass123!', role=User.Role.CUSTOMER,
        )

    def test_dashboard_requires_authentication(self, api_client):
        resp = api_client.get('/api/v1/admin/dashboard/')
        assert resp.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    def test_dashboard_rejects_non_admin(self, api_client):
        customer = self._make_customer()
        api_client.force_authenticate(user=customer)
        resp = api_client.get('/api/v1/admin/dashboard/')
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    def test_dashboard_admin_gets_full_snapshot(self, api_client):
        admin = self._make_admin()
        self._make_customer()
        api_client.force_authenticate(user=admin)
        resp = api_client.get('/api/v1/admin/dashboard/')
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        # Headline shape — the admin UI depends on every one of these keys.
        for key in (
            'users', 'accounts', 'transactions', 'fraud',
            'audit', 'activity_30d', 'alerts_curve_30d',
            'top_risky_accounts', 'generated_at',
        ):
            assert key in data, f"missing key: {key}"
        # We should see at least the admin + the customer we created.
        assert data['users']['total'] >= 2
        assert data['users']['customers'] >= 1
        assert data['users']['staff'] >= 1

    def test_health_probe_admin_only(self, api_client):
        customer = self._make_customer()
        api_client.force_authenticate(user=customer)
        assert api_client.get('/api/v1/admin/health/').status_code == status.HTTP_403_FORBIDDEN

    def test_health_probe_returns_ok_for_admin(self, api_client):
        admin = self._make_admin()
        api_client.force_authenticate(user=admin)
        resp = api_client.get('/api/v1/admin/health/')
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data['status'] == 'ok'
        assert data['database'] == 'ok'
        assert isinstance(data['users_total'], int)
