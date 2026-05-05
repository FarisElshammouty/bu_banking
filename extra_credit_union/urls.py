"""
ChaseGuard URL Configuration
All API endpoints are versioned under /api/v1/
"""
from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

urlpatterns = [
    # Admin
    path('admin/', admin.site.urls),

    # API v1 endpoints
    path('api/v1/auth/', include('accounts.urls')),
    path('api/v1/users/', include('accounts.urls_users')),
    path('api/v1/accounts/', include('banking.urls_accounts')),
    path('api/v1/transactions/', include('banking.urls_transactions')),
    path('api/v1/beneficiaries/', include('banking.urls_beneficiaries')),
    path('api/v1/businesses/', include('banking.urls_businesses')),
    path('api/v1/audit/', include('compliance.urls')),
    path('api/v1/fraud/', include('fraud.urls')),
    path('api/v1/analytics/', include('analytics.urls')),
    path('api/v1/notifications/', include('notifications.urls')),
    path('api/v1/scheduled-payments/', include('banking.urls_scheduled')),
    path('api/v1/admin/', include('accounts.urls_admin')),
    path('api/v1/payment-cards/', include('payment_cards.urls')),
    path('api/v1/chatbot/', include('chatbot.urls')),

    # API Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/swagger/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),

    # DRF browsable API auth (dev only)
    path('api-auth/', include('rest_framework.urls')),
]
