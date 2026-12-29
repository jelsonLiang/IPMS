"""定义用户列表列偏好模型，用于持久化各列表页的可见列、列宽、列宽锁定状态和更新时间。"""

from django.contrib.auth.models import User
from django.db import models


class ListColumnPreference(models.Model):
    """保存单个用户在指定列表页的列显示偏好，包括可见列、列宽、列宽锁定状态和更新时间。用于个性化业务列表展示。"""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='list_column_preferences')
    page_key = models.CharField(max_length=50)
    columns = models.TextField(default='[]')
    widths = models.TextField(default='{}')
    width_locked = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """指定列偏好对应的数据库表为 system_list_column_preference，并约束同一用户与页面关键词组合唯一。"""
        db_table = 'system_list_column_preference'
        unique_together = ('user', 'page_key')
