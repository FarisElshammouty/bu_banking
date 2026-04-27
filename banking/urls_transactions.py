"""Transaction URLs - mounted at /api/v1/transactions/"""
from django.urls import path
from . import views

urlpatterns = [
    path('', views.TransactionListView.as_view(), name='transaction_list'),
    path('transfer/', views.TransferView.as_view(), name='transfer'),
    path('deposit/', views.DepositView.as_view(), name='deposit'),
    path('top-spenders/', views.Top10SpendersView.as_view(), name='top_spenders'),
    path('sanctioned-report/', views.SanctionedReportView.as_view(), name='sanctioned_report'),
    # Synchronous export — fine for small ad-hoc downloads.
    path('export.csv', views.TransactionCSVExportView.as_view(), name='transaction_export_csv'),
    # Async export — preferred for any non-trivial date range. Returns 202
    # with a job ID; client polls .../<id>/ then GETs .../<id>/download/.
    path('exports/', views.CsvExportListView.as_view(), name='csv_export_list'),
    path('exports/create/', views.CsvExportCreateView.as_view(), name='csv_export_create'),
    path('exports/<uuid:id>/', views.CsvExportDetailView.as_view(), name='csv_export_detail'),
    path('exports/<uuid:id>/download/', views.CsvExportDownloadView.as_view(), name='csv_export_download'),
    path('<uuid:pk>/', views.TransactionDetailView.as_view(), name='transaction_detail'),
]
