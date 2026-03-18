"""
Shared pytest fixtures for the ChaseGuard test suite.
"""
import pytest
from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture(autouse=True)
def disable_account_signal(db):
    """Disconnect auto-account-creation signal to avoid interference with tests."""
    from accounts.signals import create_default_accounts
    post_save.disconnect(create_default_accounts, sender=User)
    yield
    post_save.connect(create_default_accounts, sender=User)


@pytest.fixture
def enable_account_signal(db):
    """Re-enable the auto-account-creation signal for specific tests."""
    from accounts.signals import create_default_accounts
    post_save.connect(create_default_accounts, sender=User)
    yield
    post_save.disconnect(create_default_accounts, sender=User)


@pytest.fixture
def api_client():
    """Unauthenticated API client."""
    return APIClient()


@pytest.fixture
def make_user(db):
    """Factory fixture to create users with any role."""
    def _make_user(email, role='customer', password='TestPass123!', **kwargs):
        defaults = {
            'username': email.split('@')[0],
            'first_name': 'Test',
            'last_name': role.title(),
            'role': role,
        }
        defaults.update(kwargs)
        user = User.objects.create_user(email=email, password=password, **defaults)
        return user
    return _make_user
