"""
Analytics URLs - Phase 3.
"""
from django.urls import path
from . import views

urlpatterns = [
    # Categories
    path('categories/', views.SpendingCategoryListCreateView.as_view(), name='category_list'),
    path('categories/<uuid:pk>/', views.SpendingCategoryDetailView.as_view(), name='category_detail'),

    # Budgets
    path('budgets/', views.BudgetListCreateView.as_view(), name='budget_list'),
    path('budgets/<uuid:pk>/', views.BudgetDetailView.as_view(), name='budget_detail'),

    # Savings goals
    path('goals/', views.SavingsGoalListCreateView.as_view(), name='goal_list'),
    path('goals/<uuid:pk>/', views.SavingsGoalDetailView.as_view(), name='goal_detail'),
    path('goals/<uuid:pk>/contribute/', views.ContributeSavingsGoalView.as_view(), name='goal_contribute'),

    # Wellness summary
    path('wellness/', views.FinancialWellnessView.as_view(), name='wellness'),

    # Smart insights — forecast, anomalies, budget recommendations
    path('insights/', views.SmartInsightsView.as_view(), name='insights'),

    # Subscription detector
    path('subscriptions/', views.SubscriptionsView.as_view(), name='subscriptions'),

    # Spending comparison (this period vs last)
    path('comparison/', views.SpendingComparisonView.as_view(), name='comparison'),
]
