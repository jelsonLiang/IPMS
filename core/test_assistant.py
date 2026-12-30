"""测试智能助手的增删改查、排序、权限隔离、API 凭据校验以及 SQLBot 配置与问数功能。"""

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



class AssistantCrudTests(TestCase):
    def setUp(self):
        widget_app_patcher = mock.patch(
            'assistant.views._sqlbot_ensure_widget_app',
            return_value='widget-app-test',
        )
        self.ensure_widget_app = widget_app_patcher.start()
        self.addCleanup(widget_app_patcher.stop)

        self.super_role = Role.objects.create(name='超级管理员', code='super_admin')
        self.admin_role = Role.objects.create(name='管理员', code='admin')
        self.user_role = Role.objects.create(name='一般用户', code='user')
        self.super_user = self._create_user('super_assistant', self.super_role)
        self.admin_user = self._create_user('admin_assistant', self.admin_role)
        self.general_user = self._create_user('general_assistant', self.user_role)

    def _create_user(self, username, role):
        user = User.objects.create_user(username, password='Test1234!')
        UserProfile.objects.create(user=user, role=role)
        return user

    def _login(self, username):
        self.client.logout()
        self.assertTrue(self.client.login(username=username, password='Test1234!'))

    def _post(self, url, payload=None):
        return self.client.post(
            url,
            data=json.dumps(payload or {}),
            content_type='application/json',
        )

    def _payload(self, **overrides):
        payload = {
            'scope': 'personal',
            'name': 'SQLBot 测试助手',
            'description': '用于测试的智能助手',
            'assistant_type': 'sqlbot',
            'embed_mode': 'widget',
            'widget_base_url': '127.0.0.1:8000',
            'access_key': 'test-user',
            'secret_key': 'test-password',
            'enabled': True,
        }
        payload.update(overrides)
        return payload

    def test_superadmin_can_create_read_update_and_delete(self):
        self._login('super_assistant')
        self.assertEqual(self.client.get('/assistants/').status_code, 200)

        created = self._post('/api/assistants/create/', self._payload())
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        detail = self.client.get(f'/api/assistants/{assistant_id}/detail/')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()['data']['name'], 'SQLBot 测试助手')
        self.assertEqual(detail.json()['data']['enabled'], 1)

        updated = self._post(f'/api/assistants/{assistant_id}/update/', self._payload(
            name='SQLBot 已更新',
            assistant_type='general',
            entry_url='https://example.com/rag',
            enabled=False,
        ))
        self.assertEqual(updated.status_code, 200)
        config = AssistantConfig.objects.get(id=assistant_id)
        self.assertEqual(config.name, 'SQLBot 已更新')
        self.assertEqual(config.assistant_type, 'general')
        self.assertEqual(config.embed_mode, 'link')
        self.assertFalse(config.enabled)

        deleted = self._post(f'/api/assistants/{assistant_id}/delete/')
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(AssistantConfig.objects.filter(id=assistant_id).exists())

    def test_reorder_assistants(self):
        self._login('super_assistant')
        first = self._post('/api/assistants/create/', self._payload(name='助手甲')).json()['id']
        second = self._post('/api/assistants/create/', self._payload(name='助手乙')).json()['id']

        result = self._post('/api/assistants/reorder/', {'ids': [second, first]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(AssistantConfig.objects.get(id=second).sort_order, 0)
        self.assertEqual(AssistantConfig.objects.get(id=first).sort_order, 1)

    def test_partial_reorder_keeps_unsubmitted_assistant_in_place(self):
        self._login('super_assistant')
        hidden = self._post('/api/assistants/create/', self._payload(
            name='折叠列表外助手', assistant_type='general', embed_mode='link',
            entry_url='https://example.com/hidden',
        )).json()['id']
        first = self._post('/api/assistants/create/', self._payload(
            name='折叠助手甲', assistant_type='general', embed_mode='link',
            entry_url='https://example.com/a',
        )).json()['id']
        second = self._post('/api/assistants/create/', self._payload(
            name='折叠助手乙', assistant_type='general', embed_mode='link',
            entry_url='https://example.com/b',
        )).json()['id']
        self._post('/api/assistants/reorder/', {'ids': [hidden, first, second]})

        result = self._post('/api/assistants/reorder/', {'ids': [second, first]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            list(AssistantConfig.objects.order_by('sort_order', 'id').values_list('id', flat=True)),
            [hidden, second, first],
        )

    def test_create_validates_assistant_fields(self):
        self._login('super_assistant')
        self.assertEqual(self._post('/api/assistants/create/', self._payload(name='')).status_code, 400)
        self.assertEqual(self._post('/api/assistants/create/', self._payload(name='名称' * 9)).status_code, 400)
        self.assertEqual(self._post('/api/assistants/create/', self._payload(description='说明' * 31)).status_code, 400)
        self.assertEqual(self._post('/api/assistants/create/', self._payload(assistant_type='unknown')).status_code, 400)
        self.assertEqual(self._post('/api/assistants/create/', self._payload(embed_mode='unknown')).status_code, 400)
        self.assertEqual(self._post('/api/assistants/create/', self._payload(widget_base_url='not a url')).status_code, 400)
        self.assertEqual(self._post('/api/assistants/create/', self._payload(assistant_type='general', entry_url='')).status_code, 400)

    def test_missing_assistant_returns_404(self):
        self._login('super_assistant')
        self.assertEqual(self.client.get('/api/assistants/999999/detail/').status_code, 404)
        self.assertEqual(self._post('/api/assistants/999999/update/', self._payload()).status_code, 404)
        self.assertEqual(self._post('/api/assistants/999999/delete/').status_code, 404)

    def test_all_authenticated_roles_can_manage_own_assistants(self):
        for username in ('admin_assistant', 'general_assistant'):
            self._login(username)
            self.assertEqual(self.client.get('/assistants/').status_code, 200)
            created = self._post('/api/assistants/create/', self._payload())
            self.assertEqual(created.status_code, 200)
            assistant_id = created.json()['id']
            self.assertEqual(AssistantConfig.objects.get(id=assistant_id).owner.username, username)
            self.assertEqual(self._post(f'/api/assistants/{assistant_id}/update/', self._payload(
                name='我的助手已更新',
            )).status_code, 200)
            self.assertEqual(self._post(f'/api/assistants/{assistant_id}/toggle/', {'enabled': True}).status_code, 200)
            self.assertEqual(self._post(f'/api/assistants/{assistant_id}/delete/').status_code, 200)

    def test_user_cannot_view_or_edit_other_users_assistant(self):
        self._login('general_assistant')
        created = self._post('/api/assistants/create/', self._payload())
        self.assertEqual(created.status_code, 200)
        other_id = created.json()['id']

        self._login('admin_assistant')
        self.assertEqual(self.client.get(f'/api/assistants/{other_id}/detail/').status_code, 404)
        self.assertEqual(self._post(f'/api/assistants/{other_id}/update/', self._payload()).status_code, 404)
        self.assertEqual(self._post(f'/api/assistants/{other_id}/delete/').status_code, 404)

    def test_global_assistant_is_readable_but_not_editable_by_normal_user(self):
        self._login('super_assistant')
        global_config = AssistantConfig.objects.create(
            owner=None,
            scope='shared',
            name='全局 SQLBot',
            description='供所有账号使用的 SQLBot',
            assistant_type='sqlbot',
            embed_mode='api',
            access_key='global-user',
            secret_key='global-password',
            enabled=True,
        )

        self._login('general_assistant')
        detail = self.client.get(f'/api/assistants/{global_config.id}/detail/')
        self.assertEqual(detail.status_code, 200)
        data = detail.json()['data']
        self.assertTrue(data['limited'])
        self.assertIn('description', data)
        self.assertNotIn('api_base_url', data)
        self.assertNotIn('access_key', data)
        self.assertNotIn('access_key_configured', data)
        self.assertNotIn('secret_key_configured', data)
        self.assertEqual(self._post(f'/api/assistants/{global_config.id}/update/', self._payload()).status_code, 403)
        self.assertEqual(self._post(f'/api/assistants/{global_config.id}/delete/').status_code, 403)

        self._login('super_assistant')
        self.assertEqual(self._post(f'/api/assistants/{global_config.id}/update/', self._payload(
            scope='shared',
            embed_mode='api',
            access_key='global-user',
            secret_key='global-password',
        )).status_code, 200)

    def test_only_superadmin_can_create_shared_assistant(self):
        self._login('general_assistant')
        self.assertEqual(self._post('/api/assistants/create/', self._payload(scope='shared')).status_code, 400)

        self._login('admin_assistant')
        self.assertEqual(self._post('/api/assistants/create/', self._payload(scope='shared')).status_code, 400)

        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            scope='shared',
            name='共享 SQLBot',
        ))
        self.assertEqual(created.status_code, 200)
        config = AssistantConfig.objects.get(id=created.json()['id'])
        self.assertEqual(config.scope, 'shared')
        self.assertIsNone(config.owner_id)

        detail = self.client.get(f'/api/assistants/{config.id}/detail/').json()['data']
        self.assertFalse(detail['limited'])
        self.assertNotIn('api_base_url', detail)

    def test_api_mode_requires_keys_and_hides_them(self):
        self._login('super_assistant')
        self.assertEqual(self._post('/api/assistants/create/', self._payload(
            embed_mode='api', access_key='', secret_key='',
        )).status_code, 400)

        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='test-access-key',
            secret_key='test-secret-key',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        detail = self.client.get(f'/api/assistants/{assistant_id}/detail/').json()['data']
        self.assertEqual(detail['access_key'], 'test-access-key')
        self.assertNotIn('secret_key', detail)
        self.assertTrue(detail['access_key_configured'])
        self.assertTrue(detail['secret_key_configured'])
        self.assertNotIn('api_base_url', detail)

        config = AssistantConfig.objects.get(id=assistant_id)
        self.assertEqual(config.entry_url, '')

    def test_widget_url_accepts_ip_port_and_full_url(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            widget_base_url='127.0.0.1:8000',
        ))
        self.assertEqual(created.status_code, 200)
        config = AssistantConfig.objects.get(id=created.json()['id'])
        self.assertEqual(config.widget_base_url, 'http://127.0.0.1:8000')
        self.assertEqual(config.embed_mode, 'widget')

        created = self._post('/api/assistants/create/', self._payload(
            name='完整地址助手',
            widget_base_url='https://sqlbot.example.com',
        ))
        self.assertEqual(created.status_code, 200)
        config = AssistantConfig.objects.get(id=created.json()['id'])
        self.assertEqual(config.widget_base_url, 'https://sqlbot.example.com')

    def test_update_with_blank_keys_preserves_existing_keys(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='test-access-key',
            secret_key='test-secret-key',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        updated = self._post(f'/api/assistants/{assistant_id}/update/', self._payload(
            embed_mode='api',
            name='仅修改名称',
            access_key='',
            secret_key='',
        ))
        self.assertEqual(updated.status_code, 200)
        config = AssistantConfig.objects.get(id=assistant_id)
        self.assertEqual(config.name, '仅修改名称')
        self.assertEqual(config.access_key, 'test-access-key')
        self.assertEqual(config.secret_key, 'test-secret-key')

    def test_test_connection_uses_token_flow(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='test-user',
            secret_key='test-password',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        def fake_response(payload):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token', 'token_type': 'bearer'}),
                fake_response({'data': [{'id': 1, 'name': 'DW'}]}),
            ]
            result = self._post(f'/api/assistants/{assistant_id}/test/', {})

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['datasource_count'], 1)
        self.assertEqual(urlopen.call_count, 2)

        token_request = urlopen.call_args_list[0].args[0]
        self.assertTrue(token_request.full_url.endswith('/api/v1/mcp/access_token'))
        token_body = json.loads(token_request.data.decode('utf-8'))
        self.assertEqual(token_body['username'], 'test-user')
        self.assertEqual(token_body['password'], 'test-password')

        datasource_request = urlopen.call_args_list[1].args[0]
        self.assertTrue(datasource_request.full_url.endswith('/api/v1/mcp/mcp_ds_list'))
        datasource_body = json.loads(datasource_request.data.decode('utf-8'))
        self.assertEqual(datasource_body['token'], 'test-token')

    def test_sqlbot_datasources_and_ask(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='test-user',
            secret_key='test-password',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        def fake_response(payload):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': [{'id': 2, 'name': 'ppsma', 'type_name': 'MySQL'}]}),
            ]
            result = self._post(f'/api/assistants/{assistant_id}/sqlbot/datasources/', {})

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['results'][0]['name'], 'ppsma')

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': {'chat_id': 55}}),
                fake_response({'data': {'answer': '查询完成'}}),
            ]
            result = self._post(f'/api/assistants/{assistant_id}/sqlbot/ask/', {
                'question': '统计产品数量',
                'datasource_id': 2,
            })

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['chat_id'], 55)
        self.assertEqual(result.json()['data']['data']['answer'], '查询完成')
        question_request = urlopen.call_args_list[2].args[0]
        self.assertTrue(question_request.full_url.endswith('/api/v1/mcp/mcp_question'))
        question_body = json.loads(question_request.data.decode('utf-8'))
        self.assertEqual(question_body['chat_id'], 55)
        self.assertEqual(question_body['datasource_id'], 2)
        self.assertFalse(question_body['stream'])

    def test_sqlbot_api_base_url_is_not_stored_on_assistant(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='test-user',
            secret_key='test-password',
        ))
        self.assertEqual(created.status_code, 200)
        config = AssistantConfig.objects.get(id=created.json()['id'])
        self.assertFalse(hasattr(config, 'api_base_url'))

    def test_disabled_assistant_cannot_be_called(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            enabled=False,
            access_key='test-user',
            secret_key='test-password',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']
        self.assertEqual(
            self._post(f'/api/assistants/{assistant_id}/sqlbot/datasources/', {}).status_code, 403)
        self.assertEqual(
            self._post(f'/api/assistants/{assistant_id}/sqlbot/ask/', {'question': '统计产品数量'}).status_code, 403)

    def test_credentials_test_uses_form_password_when_provided(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='saved-user',
            secret_key='saved-password',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        def fake_response(payload):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': []}),
            ]
            result = self._post('/api/assistants/test-credentials/', {
                'assistant_id': assistant_id,
                'embed_mode': 'api',
                'access_key': 'saved-user',
                'secret_key': 'new-password',
            })

        self.assertEqual(result.status_code, 200)
        self.assertIn('results', result.json())
        token_request = urlopen.call_args_list[0].args[0]
        self.assertTrue(token_request.full_url.startswith('http://127.0.0.1:8000/'))
        self.assertEqual(json.loads(token_request.data.decode('utf-8'))['password'], 'new-password')

    def test_credentials_test_falls_back_to_saved_password(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='saved-user',
            secret_key='saved-password',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        def fake_response(payload):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': []}),
            ]
            result = self._post('/api/assistants/test-credentials/', {
                'assistant_id': assistant_id,
                'embed_mode': 'api',
                'access_key': 'saved-user',
                'secret_key': '',
            })

        self.assertEqual(result.status_code, 200)
        token_body = json.loads(urlopen.call_args_list[0].args[0].data.decode('utf-8'))
        self.assertEqual(token_body['password'], 'saved-password')

    def test_credentials_test_without_saved_config(self):
        self._login('super_assistant')

        def fake_response(payload):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': []}),
            ]
            result = self._post('/api/assistants/test-credentials/', {
                'embed_mode': 'api',
                'widget_base_url': '127.0.0.1:8000',
                'access_key': 'new-user',
                'secret_key': 'new-password',
            })

        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()['ok'])

    def test_credentials_test_returns_backend_detail_on_failure(self):
        self._login('super_assistant')

        def fake_response(payload):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [fake_response({'code': 500, 'message': '密码错误'})]
            result = self._post('/api/assistants/test-credentials/', {
                'embed_mode': 'api',
                'widget_base_url': '127.0.0.1:8000',
                'access_key': 'new-user',
                'secret_key': 'wrong-password',
            })

        self.assertEqual(result.status_code, 502)
        self.assertEqual(result.json()['detail'], '密码错误')

    def test_widget_config_syncs_origin_for_current_request(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(embed_mode='widget'))
        self.assertEqual(created.status_code, 200)
        AssistantConfig.objects.filter(id=created.json()['id']).update(widget_app_id='existing-app')
        self.ensure_widget_app.reset_mock()
        self.ensure_widget_app.return_value = 'existing-app'

        response = self.client.get('/api/assistants/sqlbot/widget/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['app_id'], 'existing-app')
        self.ensure_widget_app.assert_called_once()
        call_args, call_kwargs = self.ensure_widget_app.call_args
        self.assertEqual(call_args[3], 'http://testserver')
        self.assertEqual(call_kwargs.get('timeout'), 5)

    def test_widget_config_falls_back_when_origin_sync_fails(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(embed_mode='widget'))
        self.assertEqual(created.status_code, 200)
        AssistantConfig.objects.filter(id=created.json()['id']).update(widget_app_id='existing-app')
        self.ensure_widget_app.side_effect = ValueError('无法连接 SQLBot')

        response = self.client.get('/api/assistants/sqlbot/widget/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['app_id'], 'existing-app')

    def test_widget_config_returns_error_without_existing_app(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(embed_mode='widget'))
        self.assertEqual(created.status_code, 200)
        AssistantConfig.objects.filter(id=created.json()['id']).update(widget_app_id='')
        self.ensure_widget_app.side_effect = ValueError('无法连接 SQLBot')

        response = self.client.get('/api/assistants/sqlbot/widget/')

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()['detail'], '无法连接 SQLBot')

    def test_sqlbot_config_and_dashboards_are_saved(self):
        self._login('super_assistant')
        dashboards = [{
            'name': '销售看板',
            'embed_url': 'http://127.0.0.1:8000/dashboard/sales',
            'sort_order': 2,
        }]
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='widget',
            widget_base_url='127.0.0.1:8000',
            access_key='test',
            secret_key='backend-secret',
            default_datasource_id='3',
            dashboard_config=json.dumps(dashboards),
        ))
        self.assertEqual(created.status_code, 200)
        config = AssistantConfig.objects.get(id=created.json()['id'])
        self.assertEqual(config.widget_app_id, 'widget-app-test')
        self.assertTrue(self.ensure_widget_app.called)
        self.assertFalse(hasattr(config, 'provider'))
        self.assertFalse(hasattr(config, 'api_base_url'))
        self.assertFalse(hasattr(config, 'default_oid'))
        self.assertEqual(config.widget_base_url, 'http://127.0.0.1:8000')
        self.assertEqual(config.default_datasource_id, '3')
        self.assertTrue(SQLBotDashboard.objects.filter(assistant=config, name='销售看板').exists())

    def test_sqlbot_chat_and_multi_turn_ask_persist_messages(self):
        self._login('super_assistant')
        created = self._post('/api/assistants/create/', self._payload(
            embed_mode='api',
            access_key='test-user',
            secret_key='test-password',
        ))
        self.assertEqual(created.status_code, 200)
        assistant_id = created.json()['id']

        def fake_response(payload):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': {'chat_id': 77}}),
            ]
            chat_result = self._post(f'/api/assistants/{assistant_id}/sqlbot/chats/', {})
        self.assertEqual(chat_result.status_code, 200)
        session_id = chat_result.json()['session']['session_id']
        self.assertEqual(chat_result.json()['session']['oid'], '')

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': {'chat_id': 78}}),
            ]
            second_chat = self._post(f'/api/assistants/{assistant_id}/sqlbot/chats/', {})
        self.assertEqual(second_chat.status_code, 200)
        self.assertEqual(second_chat.json()['session']['oid'], '77')

        with mock.patch('assistant.services.urllib.request.urlopen') as urlopen:
            urlopen.side_effect = [
                fake_response({'access_token': 'test-token'}),
                fake_response({'data': {
                    'title': '产品数量统计',
                    'sql': 'SELECT COUNT(*) FROM product',
                    'columns': ['count'],
                    'rows': [{'count': 12}],
                    'summary': '共 12 个产品',
                }}),
            ]
            ask_result = self._post(f'/api/assistants/{assistant_id}/sqlbot/ask/', {
                'session_id': session_id,
                'question': '统计产品数量',
            })
        self.assertEqual(ask_result.status_code, 200)
        self.assertEqual(ask_result.json()['chat_id'], 77)
        self.assertEqual(ask_result.json()['answer']['summary'], '共 12 个产品')
        self.assertEqual(SQLBotChatMessage.objects.filter(session_id=session_id, role='user').count(), 1)
        self.assertEqual(SQLBotChatMessage.objects.filter(session_id=session_id, role='assistant').count(), 1)

        deleted = self._post(f'/api/assistants/{assistant_id}/sqlbot/chats/{session_id}/delete/', {})
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(SQLBotChatSession.objects.filter(id=session_id).exists())
        self.assertFalse(SQLBotChatMessage.objects.filter(session_id=session_id).exists())

    def test_dashboard_sqlbot_subpage_renders_configured_dashboard(self):
        self._login('super_assistant')
        self._post('/api/assistants/create/', self._payload(
            dashboard_config=json.dumps([{
                'name': '销售看板',
                'embed_url': 'http://127.0.0.1:8000/dashboard/sales',
            }]),
        ))
        response = self.client.get('/dashboard/?view=sqlbot')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'SQLBot 仪表板')
        self.assertContains(response, 'http://127.0.0.1:8000/dashboard/sales')
