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
