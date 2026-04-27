from django.contrib import admin
from .models import SpendingCategory, Budget, SavingsGoal


@admin.register(SpendingCategory)
class SpendingCategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'icon', 'color', 'created_at']
    search_fields = ['name', 'keywords']


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ['user', 'category', 'amount', 'month', 'created_at']
    list_filter = ['category', 'month']
    search_fields = ['user__email', 'category__name']
    date_hierarchy = 'month'


@admin.register(SavingsGoal)
class SavingsGoalAdmin(admin.ModelAdmin):
    list_display = ['user', 'name', 'current_amount', 'target_amount', 'target_date', 'status']
    list_filter = ['status']
    search_fields = ['user__email', 'name']
