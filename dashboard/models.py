"""定义用户看板布局模板模型。"""

from django.contrib.auth.models import User
from django.db import models


class DashboardTemplate(models.Model):
    """用户看板模板模型，保存用户自定义布局及更新时间。"""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='dashboard_templates')
    name = models.CharField(max_length=100, default='我的看板')
    layout = models.TextField(default='{}')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """指定看板模板表名为 system_dashboard_template。"""
        db_table = 'system_dashboard_template'
