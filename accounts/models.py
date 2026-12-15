from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Role(models.Model):
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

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
    idle_timeout_hours = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(720)],
        verbose_name='账号无操作登出时间（小时）',
    )

    class Meta:
        db_table = 'system_user_profile'


class AuditLog(models.Model):
    CATEGORY_BUSINESS = 'business'
    CATEGORY_SYSTEM = 'system'
    CATEGORY_CHOICES = (
        (CATEGORY_BUSINESS, '业务日志'),
        (CATEGORY_SYSTEM, '系统日志'),
    )
    RESULT_SUCCESS = '成功'
    RESULT_FAILURE = '失败'

    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100, blank=True)
    changes = models.TextField(default='{}')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_BUSINESS, db_index=True)
    role_snapshot = models.CharField(max_length=30, default='', db_index=True)
    result = models.CharField(max_length=10, default=RESULT_SUCCESS)
    error = models.TextField(default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'system_audit_log'
        ordering = ['-created_at']
