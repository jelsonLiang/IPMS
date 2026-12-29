"""定义智能助手配置及 SQLBot 会话、消息和仪表盘模型。"""

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class AssistantConfig(models.Model):
    """智能助手配置模型，记录助手类型、接入参数、可见范围与启停状态。"""
    SCOPE_CHOICES = [('personal', '个人助手'), ('shared', '全局助手')]

    owner = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name='assistants')
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default='personal')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, verbose_name='助手简介')
    assistant_type = models.CharField(
        max_length=30,
        choices=[
            ('general', '通用'), ('sqlbot', 'SQLBot 智能问数'),
            ('maxkb_extract', 'MaxKB 文档提取'), ('maxkb_rag', 'MaxKB 知识问答'),
            ('llm', '大模型'),
        ],
        default='general',
    )
    embed_mode = models.CharField(
        max_length=30,
        choices=[('link', 'URL 链接'), ('widget', '浮窗与侧边栏'), ('api', 'API 接入')],
        default='link',
    )
    widget_base_url = models.URLField(blank=True)
    widget_app_id = models.CharField(max_length=40, blank=True)
    entry_url = models.URLField(blank=True)
    default_datasource_id = models.CharField(max_length=64, blank=True)
    dashboard_config = models.TextField(default='[]', blank=True)
    access_key = models.CharField(max_length=255, blank=True)
    secret_key = models.CharField(max_length=255, blank=True)
    llm_api_base = models.URLField(blank=True)
    llm_api_key = models.CharField(max_length=500, blank=True)
    llm_model = models.CharField(max_length=100, blank=True)
    enabled = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """指定助手配置表名为 system_assistant_config。"""
        db_table = 'system_assistant_config'


class SQLBotChatSession(models.Model):
    """保存用户在 SQLBot 助手中的会话信息，包括数据源、标题和活跃时间。"""
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sqlbot_chat_sessions')
    assistant = models.ForeignKey(AssistantConfig, on_delete=models.CASCADE, related_name='sqlbot_chat_sessions')
    chat_id = models.CharField(max_length=64)
    title = models.CharField(max_length=100, default='新会话')
    datasource_id = models.CharField(max_length=64, blank=True)
    oid = models.CharField(max_length=64, blank=True)
    last_active_at = models.DateTimeField(default=timezone.now)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """配置会话表名、默认排序、会话唯一约束和查询索引。"""
        db_table = 'system_sqlbot_chat_session'
        ordering = ['-last_active_at']
        unique_together = ('assistant', 'chat_id')
        indexes = [
            models.Index(fields=['owner', 'assistant', '-last_active_at']),
        ]

    def __str__(self):
        """返回会话标题作为字符串表示。

        Returns:
            str: 会话标题。
        """
        return self.title


class SQLBotChatMessage(models.Model):
    """保存 SQLBot 会话中的用户与助手消息及解析结果。"""
    ROLE_USER = 'user'
    ROLE_ASSISTANT = 'assistant'
    ROLE_CHOICES = [(ROLE_USER, '用户'), (ROLE_ASSISTANT, '助手')]

    session = models.ForeignKey(SQLBotChatSession, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    content = models.TextField(blank=True)
    answer_json = models.TextField(default='{}')
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """配置消息表名并按主键升序排列。"""
        db_table = 'system_sqlbot_chat_message'
        ordering = ['id']


class SQLBotDashboard(models.Model):
    """保存 SQLBot 仪表盘嵌入配置，支持按助手管理和排序。"""
    assistant = models.ForeignKey(AssistantConfig, on_delete=models.CASCADE, related_name='sqlbot_dashboards')
    name = models.CharField(max_length=100)
    embed_url = models.URLField(max_length=1000)
    oid = models.CharField(max_length=64, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """配置仪表盘表名、排序规则及助手内名称唯一约束。"""
        db_table = 'system_sqlbot_dashboard'
        ordering = ['sort_order', 'id']
        unique_together = ('assistant', 'name')

    def __str__(self):
        """返回仪表盘名称作为字符串表示。

        Returns:
            str: 仪表盘名称。
        """
        return self.name
