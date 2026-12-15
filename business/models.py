from django.contrib.auth.models import User
from django.db import models


class ListColumnPreference(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='list_column_preferences')
    page_key = models.CharField(max_length=50)
    columns = models.TextField(default='[]')
    widths = models.TextField(default='{}')
    width_locked = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'system_list_column_preference'
        unique_together = ('user', 'page_key')
