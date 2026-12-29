"""测试仓库档案弹窗表单控件、布局与仓库新增/编辑的服务端校验逻辑。"""

import json
import re
from pathlib import Path
from unittest import mock

from accounts.models import Role, UserProfile
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase


ROOT = Path(__file__).resolve().parents[1]
CORE_STATIC = ROOT / 'core' / 'static' / 'core'
STATICFILES_CORE = ROOT / 'staticfiles' / 'core'


class WarehouseFrontendTests(SimpleTestCase):
    def test_warehouse_form_fields_order_layout_and_title_mapping(self):
        """测试仓库档案弹窗表单控件、行布局、无仓库ID字段及标题到接口类型的映射。"""
        expected = ['仓库名称', '仓库管理员', '联系电话', '仓库地址']
        for base in (CORE_STATIC, STATICFILES_CORE):
            with self.subTest(location=base.parent.name):
                app = (base / 'app.js').read_text(encoding='utf-8')
                match = re.search(
                    r"title === '仓库档案' \|\| title === '仓库管理'\).*?\} else if \(title === '客户管理'\)",
                    app, re.S,
                )
                self.assertIsNotNone(match, '缺少仓库档案表单分支')
                block = match.group(0)
                self.assertEqual(re.findall(r'<label[^>]*>([^<${]+)', block), expected)
                self.assertIn('class="form-grid warehouse-form-grid"', block)
                self.assertIn('<label class="w-col-full">仓库名称<input name="name"', block)
                self.assertIn('<label>仓库管理员<input name="administrator"', block)
                self.assertIn('<label>联系电话<input name="number"', block)
                self.assertIn('<label class="w-col-full">仓库地址<textarea name="address"', block)
                self.assertNotIn('仓库ID', block)
                self.assertNotIn('name="id"', block)
                self.assertIn("data.kind = title === '仓库档案' ? '仓库管理' : title;", app)
                css = (base / 'app.css').read_text(encoding='utf-8')
                self.assertIn('.warehouse-form-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }', css)
                self.assertIn('.warehouse-form-grid .w-col-full { grid-column: 1 / -1; }', css)


class WarehouseApiTests(TestCase):
    def setUp(self):
        self.admin_role = Role.objects.create(name='管理员', code='admin')
        self.user_role = Role.objects.create(name='一般用户', code='user')
        self.admin = User.objects.create_user('warehouse_admin', password='Test1234!')
        UserProfile.objects.create(user=self.admin, role=self.admin_role)
        self.operator = User.objects.create_user('warehouse_operator', password='Test1234!')
        UserProfile.objects.create(user=self.operator, role=self.user_role)
        self.client.login(username='warehouse_admin', password='Test1234!')

    def warehouse_payload(self):
        return {
            'kind': '仓库管理', 'name': '一号仓', 'address': '园区一号路',
            'administrator': '李四', 'number': '13900000000',
        }

    def mock_business_db(self, fetchone_side_effect, lastrowid=None):
        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = fetchone_side_effect
        if lastrowid is not None:
            cursor.lastrowid = lastrowid
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        connections = mock.patch('business.views.connections').start()
        atomic = mock.patch('business.views.transaction.atomic').start()
        audit = mock.patch('business.views._audit').start()
        self.addCleanup(mock.patch.stopall)
        connections.__getitem__.return_value = conn
        atomic.return_value.__enter__.return_value = None
        atomic.return_value.__exit__.return_value = False
        return cursor, audit

    def test_create_warehouse_auto_increment_id(self):
        """测试新增仓库不写仓库ID，由自增主键生成并写入四个字段。"""
        cursor, audit = self.mock_business_db([None, None], lastrowid=8)
        response = self.client.post(
            '/api/master/create/', data=json.dumps(self.warehouse_payload()),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True})
        insert_calls = [call.args for call in cursor.execute.call_args_list
                        if call.args[0].startswith('INSERT INTO warehouses')]
        self.assertEqual(len(insert_calls), 1)
        self.assertIn('INSERT INTO warehouses (name,address,administrator,number)', insert_calls[0][0])
        self.assertEqual(insert_calls[0][1], ['一号仓', '园区一号路', '李四', '13900000000'])
        audit.assert_called_once()
        self.assertEqual(audit.call_args.args[3], 8)

    def test_create_warehouse_accepts_archive_kind_alias(self):
        """测试仓库档案弹窗提交的档案类型别名可正常新增。"""
        cursor, _ = self.mock_business_db([None, None], lastrowid=9)
        payload = self.warehouse_payload()
        payload['kind'] = '仓库档案'
        response = self.client.post(
            '/api/master/create/', data=json.dumps(payload), content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(call.args[0].startswith('INSERT INTO warehouses')
                            for call in cursor.execute.call_args_list))

    def test_create_warehouse_requires_all_fields(self):
        """测试仓库名称、地址、管理员、联系电话均为必填项。"""
        for field, message in (('name', '仓库名称不能为空'), ('address', '仓库地址不能为空'),
                               ('administrator', '仓库管理员不能为空'), ('number', '联系电话不能为空')):
            with self.subTest(field=field):
                payload = self.warehouse_payload()
                payload[field] = '  '
                cursor = mock.MagicMock()
                conn = mock.MagicMock()
                conn.cursor.return_value = cursor
                with mock.patch('business.views.connections') as connections, \
                        mock.patch('business.views.transaction.atomic') as atomic, \
                        mock.patch('business.views._audit'):
                    connections.__getitem__.return_value = conn
                    atomic.return_value.__enter__.return_value = None
                    atomic.return_value.__exit__.return_value = False
                    response = self.client.post(
                        '/api/master/create/', data=json.dumps(payload),
                        content_type='application/json',
                    )
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.json()['detail'])
                cursor.execute.assert_not_called()

    def test_create_warehouse_rejects_duplicate_name_and_address(self):
        """测试仓库名称与地址重复时新增被拒绝。"""
        for side_effect, message in (([(1,)], '仓库名称已存在'), ([None, (2,)], '仓库地址已存在')):
            with self.subTest(message=message):
                self.mock_business_db(side_effect)
                response = self.client.post(
                    '/api/master/create/', data=json.dumps(self.warehouse_payload()),
                    content_type='application/json',
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.json()['detail'])

    def test_general_user_cannot_create_warehouse(self):
        """测试一般用户仍无权新增仓库档案。"""
        self.client.login(username='warehouse_operator', password='Test1234!')
        response = self.client.post(
            '/api/master/create/', data=json.dumps(self.warehouse_payload()),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_update_warehouse_validates_and_excludes_self(self):
        """测试编辑仓库保存时执行必填与唯一校验并排除自身。"""
        cursor, audit = self.mock_business_db([
            ('一号仓', '园区一号路', '李四', '13900000000'),
            None, None,
        ])
        response = self.client.post(
            '/api/records/save/',
            data=json.dumps({
                'kind': 'warehouses', 'id': '5', 'password': 'Test1234!',
                'data': {
                    'name': '一号仓', 'address': '园区二号路',
                    'administrator': '李四', 'number': '13900000000',
                },
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        selects = [call.args for call in cursor.execute.call_args_list
                   if call.args[0].startswith('SELECT ')]
        self.assertEqual(selects[0][0], 'SELECT name,address,administrator,number FROM warehouses WHERE id=%s')
        self.assertEqual(selects[1][0], 'SELECT id FROM warehouses WHERE name=%s AND id<>%s LIMIT 1')
        self.assertEqual(selects[1][1], ['一号仓', '5'])
        self.assertEqual(selects[2][0], 'SELECT id FROM warehouses WHERE address=%s AND id<>%s LIMIT 1')
        self.assertEqual(selects[2][1], ['园区二号路', '5'])
        updates = [call.args for call in cursor.execute.call_args_list
                   if call.args[0].startswith('UPDATE warehouses')]
        self.assertEqual(len(updates), 1)
        self.assertEqual(
            updates[0][0],
            'UPDATE warehouses SET name=%s,address=%s,administrator=%s,number=%s WHERE id=%s',
        )
        self.assertEqual(updates[0][1], ['一号仓', '园区二号路', '李四', '13900000000', '5'])
        audit.assert_called_once()

    def test_update_warehouse_rejects_duplicate_or_empty_fields(self):
        """测试编辑仓库保存时拒绝重复名称或空必填字段。"""
        cursor, _ = self.mock_business_db([
            ('一号仓', '园区一号路', '李四', '13900000000'), (1,),
        ])
        response = self.client.post(
            '/api/records/save/',
            data=json.dumps({
                'kind': 'warehouses', 'id': '5', 'password': 'Test1234!',
                'data': {
                    'name': '二号仓', 'address': '园区一号路',
                    'administrator': '李四', 'number': '13900000000',
                },
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('仓库名称已存在', response.json()['detail'])

        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = [('一号仓', '园区一号路', '李四', '13900000000')]
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch('business.views.connections') as connections, \
                mock.patch('business.views.transaction.atomic') as atomic, \
                mock.patch('business.views._audit'):
            connections.__getitem__.return_value = conn
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            response = self.client.post(
                '/api/records/save/',
                data=json.dumps({
                    'kind': 'warehouses', 'id': '5', 'password': 'Test1234!',
                    'data': {
                        'name': '一号仓', 'address': '园区一号路',
                        'administrator': '李四', 'number': '',
                    },
                }),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn('联系电话不能为空', response.json()['detail'])
