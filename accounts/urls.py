"""Authentication URLs - mounted at /api/v1/auth/"""
from django.urls import path
from . import views
from . import views_2fa

urlpatterns = [
    path('login/', views.CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('refresh/', views.CustomTokenRefreshView.as_view(), name='token_refresh'),
    path('register/', views.RegisterView.as_view(), name='register'),
    path('logout/', views.LogoutView.as_view(), name='logout'),

    # Password reset (email-link flow)
    path(
        'password/reset/request/',
        views.PasswordResetRequestView.as_view(),
        name='password_reset_request',
    ),
    path(
        'password/reset/confirm/',
        views.PasswordResetConfirmView.as_view(),
        name='password_reset_confirm',
    ),

    # Email verification
    path(
        'email/verify/request/',
        views.EmailVerificationRequestView.as_view(),
        name='email_verify_request',
    ),
    path(
        'email/verify/confirm/',
        views.EmailVerificationConfirmView.as_view(),
        name='email_verify_confirm',
    ),

    # Two-factor authentication
    path('2fa/enroll/', views_2fa.Enroll2FAView.as_view(), name='2fa_enroll'),
    path('2fa/verify/', views_2fa.Verify2FAView.as_view(), name='2fa_verify'),
    path('2fa/disable/', views_2fa.Disable2FAView.as_view(), name='2fa_disable'),
    path('2fa/status/', views_2fa.Status2FAView.as_view(), name='2fa_status'),
]
