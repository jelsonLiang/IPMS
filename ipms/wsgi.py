"""IPMS 项目的 WSGI 部署入口，设置 Django 配置模块并暴露 application 对象。"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ipms.settings')

application = get_wsgi_application()
