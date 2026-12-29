"""配置智能助手管理、连接测试及 SQLBot 相关接口路由。"""

from django.urls import path

from . import views

urlpatterns = [
    path('assistants/', views.assistants, name='assistants'),
    path('api/assistants/create/', views.create_assistant, name='create-assistant'),
    path('api/assistants/reorder/', views.reorder_assistants, name='reorder-assistants'),
    path('api/assistants/test-credentials/', views.test_assistant_credentials, name='test-assistant-credentials'),
    path('api/assistants/sqlbot/assistants/', views.sqlbot_assistants, name='sqlbot-assistants'),
    path('api/assistants/sqlbot/widget/', views.sqlbot_widget_config, name='sqlbot-widget-config'),
    path('api/assistants/<int:assistant_id>/detail/', views.assistant_detail, name='assistant-detail'),
    path('api/assistants/<int:assistant_id>/update/', views.update_assistant, name='update-assistant'),
    path('api/assistants/<int:assistant_id>/delete/', views.delete_assistant, name='delete-assistant'),
    path('api/assistants/<int:assistant_id>/test/', views.test_assistant_connection, name='test-assistant'),
    path('api/assistants/<int:assistant_id>/sqlbot/chats/', views.sqlbot_chats, name='sqlbot-chats'),
    path('api/assistants/<int:assistant_id>/sqlbot/chats/<int:session_id>/messages/', views.sqlbot_messages, name='sqlbot-messages'),
    path('api/assistants/<int:assistant_id>/sqlbot/chats/<int:session_id>/delete/', views.sqlbot_delete_chat, name='sqlbot-delete-chat'),
    path('api/assistants/<int:assistant_id>/sqlbot/datasources/', views.sqlbot_datasources, name='sqlbot-datasources'),
    path('api/assistants/<int:assistant_id>/sqlbot/dashboards/', views.sqlbot_dashboards, name='sqlbot-dashboards'),
    path('api/assistants/<int:assistant_id>/sqlbot/ask/', views.sqlbot_ask, name='sqlbot-ask'),
    path('api/assistants/<int:assistant_id>/llm/ask/', views.llm_ask, name='llm-ask'),
    path('api/assistants/<int:assistant_id>/toggle/', views.toggle_assistant, name='toggle-assistant'),
]
