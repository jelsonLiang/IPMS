"""IPMS 项目的根 URL 配置，将请求路由到各应用与认证页面。"""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('', include('accounts.urls')),
    path('', include('assistant.urls')),
    path('', include('business.urls')),
    path('', include('dashboard.urls')),
    path('', include('attachments.urls')),
]
