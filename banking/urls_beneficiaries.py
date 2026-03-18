"""Beneficiary URLs - mounted at /api/v1/beneficiaries/"""
from django.urls import path
from . import views

urlpatterns = [
    path('', views.BeneficiaryListCreateView.as_view(), name='beneficiary_list_create'),
    path('<uuid:pk>/', views.BeneficiaryDetailView.as_view(), name='beneficiary_detail'),
]
