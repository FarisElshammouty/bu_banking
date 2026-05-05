"""User management URLs - mounted at /api/v1/users/"""
from django.urls import path
from . import views
from .views_user_admin import (
    AdminResetPasswordView,
    AdminForceLogoutView,
    AdminUserActivityView,
)

urlpatterns = [
    path('me/', views.UserProfileView.as_view(), name='user_profile'),
    path('', views.AdminUserListView.as_view(), name='admin_user_list'),
    path('<uuid:pk>/', views.AdminUserDetailView.as_view(), name='admin_user_detail'),
    # Admin "Manage Account" actions — mounted under the same /users/<id>/
    # prefix so they live alongside the resource they act on.
    path(
        '<uuid:pk>/password-reset/',
        AdminResetPasswordView.as_view(),
        name='admin_user_password_reset',
    ),
    path(
        '<uuid:pk>/force-logout/',
        AdminForceLogoutView.as_view(),
        name='admin_user_force_logout',
    ),
    path(
        '<uuid:pk>/activity/',
        AdminUserActivityView.as_view(),
        name='admin_user_activity',
    ),
]
