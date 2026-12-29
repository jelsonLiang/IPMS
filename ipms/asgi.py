"""IPMS 项目的 ASGI 部署入口，设置 Django 配置模块并暴露 application 对象。"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ipms.settings')

application = get_asgi_application()
