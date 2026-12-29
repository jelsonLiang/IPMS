#!/usr/bin/env python
"""Django 管理命令行入口，设置默认配置模块并执行管理命令。"""
import os
import sys


def main():
    """设置默认 Django 配置并执行管理命令行任务。

    Raises:
        ImportError: 无法导入 Django、未设置 PYTHONPATH 或未激活虚拟环境时抛出。
    """
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ipms.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
