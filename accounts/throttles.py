"""
Custom throttles for sensitive banking operations.
"""
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle, AnonRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    """Throttle login attempts by IP (5/min)."""
    scope = 'login'


class RegisterRateThrottle(AnonRateThrottle):
    """Throttle registration attempts by IP (3/min)."""
    scope = 'register'


class TransferRateThrottle(UserRateThrottle):
    """Throttle transfers per user (20/min)."""
    scope = 'transfer'
