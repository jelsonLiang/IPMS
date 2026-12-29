"""配置 core 应用的 URL 路由，包括入口、登录、登出与主机时间接口。"""

from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path('', views.entry, name='entry'),
    path('login/', views.login_view, name='login'),
    path('logout/', LogoutView.as_view(next_page='login'), name='logout'),
    path('api/system/time/', views.api_host_time, name='api-host-time'),
    path('api/form/extract/', views.api_form_extract, name='api-form-extract'),
]
