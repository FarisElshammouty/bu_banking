"""Scheduled payments URLs - mounted at /api/v1/scheduled-payments/"""
from django.urls import path
from . import views

urlpatterns = [
    path('', views.ScheduledPaymentListCreateView.as_view(), name='scheduled_payments_list'),
    path('<uuid:pk>/', views.ScheduledPaymentDetailView.as_view(), name='scheduled_payment_detail'),
    path('<uuid:pk>/pause/', views.ScheduledPaymentPauseView.as_view(), name='scheduled_payment_pause'),
    path('<uuid:pk>/resume/', views.ScheduledPaymentResumeView.as_view(), name='scheduled_payment_resume'),
]
