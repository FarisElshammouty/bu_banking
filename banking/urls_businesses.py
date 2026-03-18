"""Business URLs - mounted at /api/v1/businesses/"""
from django.urls import path
from . import views

urlpatterns = [
    path('', views.BusinessListCreateView.as_view(), name='business_list_create'),
    path('<uuid:pk>/', views.BusinessDetailView.as_view(), name='business_detail'),
]
