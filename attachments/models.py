from django.contrib.auth.models import User
from django.db import models


class Attachment(models.Model):
    uploaded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    business_object = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100)
    file_name = models.CharField(max_length=255)
    file_url = models.CharField(max_length=1024)
    mime_type = models.CharField(max_length=100, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'system_attachment'
