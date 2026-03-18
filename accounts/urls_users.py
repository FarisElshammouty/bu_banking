"""User management URLs - mounted at /api/v1/users/"""
from django.urls import path
from . import views

urlpatterns = [
    path('me/', views.UserProfileView.as_view(), name='user_profile'),
    path('', views.AdminUserListView.as_view(), name='admin_user_list'),
    path('<uuid:pk>/', views.AdminUserDetailView.as_view(), name='admin_user_detail'),
]
