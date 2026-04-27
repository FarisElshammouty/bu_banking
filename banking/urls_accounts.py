"""Bank Account URLs - mounted at /api/v1/accounts/"""
from django.urls import path
from . import views
from .statements import AccountStatementPDFView

urlpatterns = [
    path('', views.BankAccountListCreateView.as_view(), name='account_list_create'),
    path('<uuid:pk>/', views.BankAccountDetailView.as_view(), name='account_detail'),
    path('<uuid:pk>/roundups/', views.RoundUpBalanceView.as_view(), name='roundup_balance'),
    path('<uuid:pk>/enable-roundup/', views.EnableRoundUpView.as_view(), name='enable_roundup'),
    path('<uuid:pk>/reclaim-roundup/', views.ReclaimRoundUpView.as_view(), name='reclaim_roundup'),
    path('<uuid:pk>/spending-trends/', views.SpendingTrendsView.as_view(), name='spending_trends'),
    path('<uuid:pk>/statement/', AccountStatementPDFView.as_view(), name='account_statement_pdf'),
]
