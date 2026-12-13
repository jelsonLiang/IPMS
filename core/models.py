from django.contrib.auth.models import User
from django.db import models


class Role(models.Model):
    name = models.CharField(max_length=30, unique=True)
    code = models.CharField(max_length=30, unique=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = 'system_role'

    def __str__(self):
        return self.name


class UserProfile(models.Model):
    LANGUAGE_CHOICES = (
        ('zh-hans', '简体中文'),
        ('en', 'English'),
    )
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    must_change_password = models.BooleanField(default=False)
    language = models.CharField(max_length=10, choices=LANGUAGE_CHOICES, default='zh-hans')

    class Meta:
        db_table = 'system_user_profile'


class AuditLog(models.Model):
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100, blank=True)
    changes = models.TextField(default='{}')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'system_audit_log'
        ordering = ['-created_at']


class AssistantConfig(models.Model):
    name = models.CharField(max_length=100)
    assistant_type = models.CharField(
        max_length=30,
        choices=[('sqlbot', 'SQLBot 智能问数'), ('maxkb_extract', 'MaxKB 文档提取'), ('maxkb_rag', 'MaxKB 知识问答')],
    )
    embed_mode = models.CharField(
        max_length=30,
        choices=[('menu', '菜单 iframe'), ('sidebar', '侧边栏 iframe'), ('floating', '右下角浮窗')],
    )
    entry_url = models.URLField(blank=True)
    domain_allowlist = models.TextField(blank=True)
    token_mapping = models.CharField(max_length=255, blank=True)
    enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'system_assistant_config'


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


class DashboardTemplate(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='dashboard_templates')
    name = models.CharField(max_length=100, default='我的看板')
    layout = models.TextField(default='{}')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'system_dashboard_template'
