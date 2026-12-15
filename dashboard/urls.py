from django.urls import path

from . import views

urlpatterns = [
    path('dashboard/', views.dashboard, name='dashboard'),
    path('api/dashboard/', views.api_dashboard, name='api-dashboard'),
    path('api/dashboard/template/', views.dashboard_template, name='dashboard-template'),
]
