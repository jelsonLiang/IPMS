"""定义 business 应用在 Django 中的配置。指定默认主键字段类型和应用名称。"""

from django.apps import AppConfig


class BusinessConfig(AppConfig):
    """配置 business Django 应用，声明 BigAutoField 为默认自增主键字段类型，并将应用名称设置为 business。"""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'business'
