"""Audit URLs - mounted at /api/v1/audit/"""
from django.urls import path
from . import views

urlpatterns = [
    path('', views.AuditLogListView.as_view(), name='audit_log_list'),
    path('<uuid:pk>/', views.AuditLogDetailView.as_view(), name='audit_log_detail'),
]
