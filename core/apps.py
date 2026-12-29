"""定义 core 应用的 Django 应用配置，负责应用注册与信号处理器加载。"""

from django.apps import AppConfig


class CoreConfig(AppConfig):
    """core 应用的 Django 配置类，声明应用名称与主键字段类型，并在应用就绪时加载信号处理器。"""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        """在应用就绪时导入 signals 模块，完成登出审计等信号处理器的注册。"""
        from . import signals  # noqa: F401
