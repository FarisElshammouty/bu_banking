"""Admin system-health URLs — mounted at /api/v1/admin/."""
from django.urls import path
from .views_admin import (
    AdminDashboardView,
    AdminHealthView,
    OTPOverviewView,
    AdminDisableOTPView,
)

urlpatterns = [
    path('dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),
    path('health/', AdminHealthView.as_view(), name='admin_health'),
    # OTP override console — see view docstrings for the security caveat.
    path('otp-overview/', OTPOverviewView.as_view(), name='admin_otp_overview'),
    path(
        'otp-disable/<uuid:user_id>/',
        AdminDisableOTPView.as_view(),
        name='admin_otp_disable',
    ),
]
