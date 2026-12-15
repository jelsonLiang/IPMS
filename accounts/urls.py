from django.urls import path

from . import views

urlpatterns = [
    path('users/', views.users, name='users'),
    path('audit/', views.audit_log, name='audit'),
    path('account/profile/', views.account_profile, name='account-profile'),
    path('account/password/', views.account_password, name='account-password'),
    path('account/about/', views.account_about, name='account-about'),
    path('account/help/', views.account_help, name='account-help'),
    path('api/account/change-password/', views.api_change_password, name='api-change-password'),
    path('api/account/language/', views.api_change_language, name='api-change-language'),
    path('api/account/verify-password/', views.verify_delete_password, name='verify-delete-password'),
    path('api/users/create/', views.create_user, name='create-user'),
]
