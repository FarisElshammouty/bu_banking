"""Transaction URLs - mounted at /api/v1/transactions/"""
from django.urls import path
from . import views

urlpatterns = [
    path('', views.TransactionListView.as_view(), name='transaction_list'),
    path('transfer/', views.TransferView.as_view(), name='transfer'),
    path('deposit/', views.DepositView.as_view(), name='deposit'),
    path('top-spenders/', views.Top10SpendersView.as_view(), name='top_spenders'),
    path('sanctioned-report/', views.SanctionedReportView.as_view(), name='sanctioned_report'),
    path('<uuid:pk>/', views.TransactionDetailView.as_view(), name='transaction_detail'),
]
