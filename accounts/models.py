"""定义角色、用户资料与审计日志模型，存储账号权限和审计信息。"""

from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Role(models.Model):
    """系统角色模型，记录角色编码、名称和描述。"""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    class Meta:
        """指定角色表名为 system_role。"""
        db_table = 'system_role'

    def __str__(self):
        """返回角色名称作为字符串表示。

        Returns:
            str: 角色名称。
        """
        return self.name


class UserProfile(models.Model):
    """用户资料模型，扩展用户角色、语言、强制改密和空闲超时设置。"""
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
    default_llm_assistant = models.ForeignKey(
        'assistant.AssistantConfig',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='默认大模型',
    )

    class Meta:
        """指定用户资料表名为 system_user_profile。"""
        db_table = 'system_user_profile'


class AuditLog(models.Model):
    """审计日志模型，记录操作者、动作、对象、结果、分类和错误等审计信息。"""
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
        """指定审计日志表名并按创建时间倒序排列。"""
        db_table = 'system_audit_log'
        ordering = ['-created_at']
