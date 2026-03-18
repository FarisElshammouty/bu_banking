"""
URL routing for fraud detection API endpoints.
Mounted at /api/v1/fraud/
"""
from django.urls import path
from . import views

urlpatterns = [
    # Rules
    path('rules/', views.FraudRuleListView.as_view(), name='fraud_rule_list'),
    path('rules/<uuid:pk>/', views.FraudRuleDetailView.as_view(), name='fraud_rule_detail'),

    # Alerts
    path('alerts/', views.FraudAlertListView.as_view(), name='fraud_alert_list'),
    path('alerts/<uuid:pk>/', views.FraudAlertDetailView.as_view(), name='fraud_alert_detail'),
    path('alerts/<uuid:pk>/resolve/', views.FraudAlertResolveView.as_view(), name='fraud_alert_resolve'),

    # Pending transaction management
    path('pending/<uuid:txn_id>/approve/', views.PendingTransactionApproveView.as_view(), name='pending_approve'),
    path('pending/<uuid:txn_id>/reject/', views.PendingTransactionRejectView.as_view(), name='pending_reject'),

    # Dashboard
    path('dashboard/', views.FraudDashboardView.as_view(), name='fraud_dashboard'),
]
