"""测试用户管理的角色权限矩阵与空闲超时自动登出行为。"""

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



class UserPermissionMatrixTests(TestCase):
    def setUp(self):
        self.super_role = Role.objects.create(name='超级管理员', code='super_admin')
        self.legacy_super_role = Role.objects.create(name='超级管理员旧编码', code='superadmin')
        self.admin_role = Role.objects.create(name='管理员', code='admin')
        self.user_role = Role.objects.create(name='一般用户', code='user')
        self.guest_role = Role.objects.create(name='游客', code='guest')

        self.builtin_admin = User.objects.create_superuser('admin', 'admin@example.com', 'Test1234!')
        UserProfile.objects.create(user=self.builtin_admin, role=self.super_role)

        self.manager_a = self._create_user('manager_a', self.admin_role)
        self.manager_b = self._create_user('manager_b', self.admin_role)
        self.super_a = self._create_user('super_a', self.super_role)
        self.super_legacy = self._create_user('super_legacy', self.legacy_super_role)
        self.general_a = self._create_user('general_a', self.user_role)
        self.general_b = self._create_user('general_b', self.user_role)
        self.guest_user = self._create_user('guest_user', self.guest_role)

    def _create_user(self, username, role):
        user = User.objects.create_user(username, password='Test1234!')
        UserProfile.objects.create(user=user, role=role)
        return user

    def _login(self, username):
        self.client.logout()
        self.assertTrue(self.client.login(username=username, password='Test1234!'))

    def _visible_usernames(self, response):
        return {row['username'] for row in response.context['rows']}

    def _create_user_api(self, username, role):
        return self.client.post(
            '/api/users/create/',
            data=json.dumps({'username': username, 'password': 'Test1234!', 'role': role}),
            content_type='application/json',
        )

    def _save_user(self, username, data, password='Test1234!'):
        return self.client.post(
            '/api/records/save/',
            data=json.dumps({'kind': 'users', 'id': username, 'data': data, 'password': password}),
            content_type='application/json',
        )

    def test_admin_sees_self_and_general_users_only(self):
        self._login('manager_a')
        response = self.client.get('/users/?page_size=50')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._visible_usernames(response), {'manager_a', 'general_a', 'general_b'})

    def test_superadmin_sees_self_general_users_and_admins_only(self):
        self._login('super_a')
        response = self.client.get('/users/?page_size=50')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self._visible_usernames(response),
            {'super_a', 'manager_a', 'manager_b', 'general_a', 'general_b'},
        )

    def test_builtin_admin_sees_every_account(self):
        self._login('admin')
        response = self.client.get('/users/?page_size=50')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self._visible_usernames(response),
            {'admin', 'manager_a', 'manager_b', 'super_a', 'super_legacy', 'general_a', 'general_b', 'guest_user'},
        )

    def test_detail_api_hides_users_outside_scope(self):
        self._login('manager_a')
        self.assertEqual(self.client.get('/api/records/users/manager_b/').status_code, 404)
        self.assertEqual(self.client.get('/api/records/users/general_a/').status_code, 200)

        self._login('super_a')
        self.assertEqual(self.client.get('/api/records/users/super_legacy/').status_code, 404)
        self.assertEqual(self.client.get('/api/records/users/manager_b/').status_code, 200)

    def test_create_scope_is_restricted_by_role(self):
        self._login('manager_a')
        self.assertEqual(self._create_user_api('m_created', 'user').status_code, 200)
        self.assertEqual(self._create_user_api('m_admin', 'admin').status_code, 403)
        self.assertEqual(self._create_user_api('m_super', 'superadmin').status_code, 403)

        self._login('super_a')
        self.assertEqual(self._create_user_api('s_admin', 'admin').status_code, 200)
        self.assertEqual(self._create_user_api('s_super', 'superadmin').status_code, 403)

        self._login('admin')
        self.assertEqual(self._create_user_api('a_super', 'superadmin').status_code, 200)

    def test_admin_can_reset_password_and_edit_visible_user(self):
        self._login('manager_a')
        response = self._save_user('general_a', {
            'last_name': '修改后',
            'role': 'user',
            'password': 'NewPass1234!',
        })
        self.assertEqual(response.status_code, 200)
        self.general_a.refresh_from_db()
        self.assertEqual(self.general_a.last_name, '修改后')
        self.assertIsNotNone(authenticate(username='general_a', password='NewPass1234!'))

        self.assertEqual(self._save_user('manager_b', {'last_name': 'x', 'role': 'admin'}).status_code, 404)
        self.assertEqual(self._save_user('general_b', {'last_name': 'x', 'role': 'admin'}).status_code, 403)
        self.assertEqual(self._save_user('manager_a', {'last_name': 'x', 'role': 'user'}).status_code, 403)

    def test_superadmin_can_edit_admins_but_not_other_superadmins(self):
        self._login('super_a')
        self.assertEqual(self._save_user('manager_a', {'role': 'user'}).status_code, 200)
        self.assertEqual(self._save_user('general_a', {'role': 'admin'}).status_code, 200)
        self.assertEqual(self._save_user('super_legacy', {'last_name': 'x'}).status_code, 404)
        self.assertEqual(self._save_user('general_b', {'role': 'superadmin'}).status_code, 403)
        self.assertEqual(self._save_user('super_a', {'role': 'admin'}).status_code, 403)

    def test_builtin_admin_can_edit_any_user(self):
        self._login('admin')
        response = self._save_user('super_a', {
            'role': 'admin',
            'password': 'NewPass1234!',
        })
        self.assertEqual(response.status_code, 200)
        self.super_a.refresh_from_db()
        self.assertIsNotNone(authenticate(username='super_a', password='NewPass1234!'))
        self.assertEqual(self._save_user('super_legacy', {'last_name': '内置管理员可改'}).status_code, 200)

    def test_idle_timeout_field_can_be_created_and_updated(self):
        self._login('manager_a')
        response = self.client.post(
            '/api/users/create/',
            data=json.dumps({
                'username': 'idle_created',
                'password': 'Test1234!',
                'role': 'user',
                'idle_timeout_hours': 3,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(UserProfile.objects.get(user__username='idle_created').idle_timeout_hours, 3)

        detail = self.client.get('/api/records/users/idle_created/')
        self.assertEqual(detail.json()['data']['idle_timeout_hours'], 3)

        self.assertEqual(self._save_user('idle_created', {'idle_timeout_hours': 5}).status_code, 200)
        self.assertEqual(UserProfile.objects.get(user__username='idle_created').idle_timeout_hours, 5)
        self.assertEqual(self._save_user('idle_created', {'idle_timeout_hours': 0}).status_code, 400)


class IdleTimeoutTests(TestCase):
    def setUp(self):
        self.role = Role.objects.create(name='一般用户', code='user')
        self.user = User.objects.create_user('idle_user', password='Test1234!')
        UserProfile.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.client.login(username='idle_user', password='Test1234!'))

    def _set_last_activity(self, seconds_ago):
        session = self.client.session
        session[IDLE_SESSION_KEY] = time.time() - seconds_ago
        session.save()

    def test_default_idle_timeout_is_one_hour(self):
        self.assertEqual(self.user.profile.idle_timeout_hours, 1)

    def test_normal_request_refreshes_activity(self):
        self._set_last_activity(10)
        response = self.client.get('/dashboard/')
        self.assertEqual(response.status_code, 200)
        self.assertGreater(self.client.session[IDLE_SESSION_KEY], time.time() - 5)

    def test_idle_user_is_logged_out_after_default_timeout(self):
        self._set_last_activity(3700)
        response = self.client.get('/dashboard/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_custom_idle_timeout_is_respected(self):
        profile = self.user.profile
        profile.idle_timeout_hours = 2
        profile.save(update_fields=['idle_timeout_hours'])

        self._set_last_activity(5400)
        self.assertEqual(self.client.get('/dashboard/').status_code, 200)

        self._set_last_activity(7300)
        self.assertEqual(self.client.get('/dashboard/').status_code, 302)

    def test_heartbeat_does_not_keep_session_alive(self):
        self._set_last_activity(3700)
        response = self.client.get('/api/system/time/')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['code'], 'idle_timeout')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_heartbeat_does_not_refresh_activity(self):
        self._set_last_activity(60)
        before = self.client.session[IDLE_SESSION_KEY]
        self.assertEqual(self.client.get('/api/system/time/').status_code, 200)
        self.assertEqual(self.client.session[IDLE_SESSION_KEY], before)


