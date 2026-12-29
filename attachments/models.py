"""定义业务对象附件信息模型。"""

from django.contrib.auth.models import User
from django.db import models


class Attachment(models.Model):
    """附件模型，记录上传者、关联业务对象及文件 URL、类型和大小等信息。"""
    uploaded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    business_object = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100)
    file_name = models.CharField(max_length=255)
    file_url = models.CharField(max_length=1024)
    mime_type = models.CharField(max_length=100, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """指定附件表名为 system_attachment。"""
        db_table = 'system_attachment'
