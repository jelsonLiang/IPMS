"""测试平台基础页面的游客访问与登录访问控制在内的冒烟场景。"""

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from unittest import mock
import json
import time

from accounts.models import Role, UserProfile
from assistant.models import AssistantConfig, SQLBotChatMessage, SQLBotChatSession, SQLBotDashboard
from core.middleware import IDLE_SESSION_KEY
from core.services import positive_decimal



class PlatformSmokeTests(TestCase):
    def test_guest_can_open_dashboard(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '经营数据看板')

    def test_login_page_is_available(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '创新产品管理平台')

    def test_business_page_requires_login(self):
        response = self.client.get(reverse('products'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_toggle_api_requires_login(self):
        response = self.client.post('/api/toggle/product/P001/', data='{"value":true}',
                                    content_type='application/json')
        self.assertEqual(response.status_code, 302)

    def test_dashboard_template_api_requires_login(self):
        response = self.client.get(reverse('dashboard-template'))
        self.assertEqual(response.status_code, 302)

    def test_api_dashboard_requires_login(self):
        response = self.client.get(reverse('api-dashboard'))
        self.assertEqual(response.status_code, 403)


