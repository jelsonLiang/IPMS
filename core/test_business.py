"""测试业务校验与权限约束，包括正数小数校验及主数据创建限制。"""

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



class BusinessLogicTests(TestCase):
    def setUp(self):
        self.admin_role = Role.objects.create(name='管理员', code='admin')
        self.user_role = Role.objects.create(name='一般用户', code='user')
        self.super_role = Role.objects.create(name='超级管理员', code='super_admin')

        self.general = User.objects.create_user('operator', password='Test1234!')
        UserProfile.objects.create(user=self.general, role=self.user_role)

        self.admin = User.objects.create_user('admin_test', password='Test1234!')
        UserProfile.objects.create(user=self.admin, role=self.admin_role)

    def login(self, username):
        self.client.logout()
        self.client.login(username=username, password='Test1234!')

    def test_positive_decimal_rejects_zero_and_too_many_places(self):
        with self.assertRaises(ValueError):
            positive_decimal('0', '生产数量', 4)
        with self.assertRaises(ValueError):
            positive_decimal('1.23456', '生产数量', 4)
        self.assertEqual(str(positive_decimal('1.2345', '生产数量', 4)), '1.2345')

    def test_general_user_cannot_toggle_product(self):
        self.login('operator')
        response = self.client.post(
            '/api/toggle/product/P001/',
            data='{"value":true}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_create_admin_user(self):
        self.login('admin_test')
        response = self.client.post(
            '/api/users/create/',
            data='{"username":"x","password":"Test1234!","role":"admin"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_general_user(self):
        self.login('admin_test')
        response = self.client.post(
            '/api/users/create/',
            data='{"username":"new_operator","password":"Test1234!","role":"user"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.filter(username='new_operator').exists())

    def test_general_user_cannot_create_master_data(self):
        self.login('operator')
        response = self.client.post(
            '/api/master/create/',
            data='{"kind":"产品管理","id":"P999","name":"测试产品"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_create_production_rejects_invalid_detail_before_database(self):
        self.login('operator')
        response = self.client.post(
            '/api/production/create/',
            data='{"id":"PO999","contract_id":"C001","supplier_bank_account":"6222","agreement_delivery_time":"2026-12-31","details":[{"product_id":"P001","amount":0}]}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('detail', response.json())

    def test_create_outbound_accepts_product_and_quantity_only_details(self):
        self.login('admin_test')
        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = [(1,), None, (1,)]
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch('business.views.connections') as connections, \
                mock.patch('business.views.transaction.atomic') as atomic, \
                mock.patch('business.views._audit'):
            connections.__getitem__.return_value = conn
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            response = self.client.post(
                '/api/outbound/create/',
                data=json.dumps({
                    'sale_order_id': 'SO001', 'outbound_time': '2026-12-01',
                    'details': [{'product_id': 'P001', 'outbound_num': '2.0000'}],
                }),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['id'], 'SO001')
        insert_sqls = [call.args[0] for call in cursor.execute.call_args_list
                       if 'INSERT INTO outbound_details' in call.args[0]]
        self.assertEqual(len(insert_sqls), 1)
        self.assertNotIn('contract_id', insert_sqls[0])
        self.assertNotIn('warehouses_id', insert_sqls[0])


