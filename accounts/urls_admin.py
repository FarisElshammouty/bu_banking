"""Admin system-health URLs — mounted at /api/v1/admin/."""
from django.urls import path
from .views_admin import AdminDashboardView, AdminHealthView

urlpatterns = [
    path('dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),
    path('health/', AdminHealthView.as_view(), name='admin_health'),
]
