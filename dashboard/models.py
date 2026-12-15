from django.contrib.auth.models import User
from django.db import models


class DashboardTemplate(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='dashboard_templates')
    name = models.CharField(max_length=100, default='我的看板')
    layout = models.TextField(default='{}')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'system_dashboard_template'
