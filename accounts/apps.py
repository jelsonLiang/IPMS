"""定义用户与权限应用的 Django 应用配置。"""

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """用户与权限应用的 Django 配置，声明默认主键类型和应用名称。"""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'
