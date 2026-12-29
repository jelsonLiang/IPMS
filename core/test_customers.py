"""测试客户管理模块的导航与字段配置、地区与客户选项接口、创建/编辑/删除校验以及前端集成钩子。"""

import json
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import Role, UserProfile
from business import constants as business_constants
from core.constants import DEFAULT_SORT_CONFIG, LIST_COLUMNS, NAV_ITEMS, default_sort_state


ROOT = Path(__file__).resolve().parents[1]
CORE_STATIC = ROOT / 'core' / 'static' / 'core'
STATICFILES_CORE = ROOT / 'staticfiles' / 'core'


class CustomerConfigTests(SimpleTestCase):
    def test_nav_places_customers_above_sales(self):
        """测试客户管理导航位于销售订单上方且归属业务分组。"""
        keys = [item[0] for item in NAV_ITEMS]
        self.assertIn('customers', keys)
        self.assertEqual(keys.index('customers') + 1, keys.index('sales'))
        item = next(item for item in NAV_ITEMS if item[0] == 'customers')
        self.assertEqual(item[1], '客户管理')
        self.assertEqual(item[3], 'business')

    def test_customer_list_columns_and_default_sort(self):
        """测试客户管理列表列包含客户编号且默认按客户编号降序。"""
        self.assertEqual([key for key, _ in LIST_COLUMNS['customers']], [
            'id', 'customer_name', 'address_province', 'address_city',
            'address_district', 'address_details', 'customer_person', 'number',
        ])
        self.assertEqual(DEFAULT_SORT_CONFIG['customers'], (('id', 'desc'),))
        self.assertEqual(default_sort_state('customers')['key'], 'id')

    def test_customer_record_fields_exclude_id_and_allow_user_role(self):
        """测试客户弹窗字段不含客户编号，且一般用户具备客户写权限与被引用删除保护配置。"""
        self.assertEqual(business_constants.RECORD_FIELDS['customers'], (
            'customer_name', 'address_province', 'address_city', 'address_district',
            'address_details', 'customer_person', 'number',
        ))
        self.assertNotIn('id', business_constants.RECORD_FIELDS['customers'])
        for config in (business_constants.DELETE_KIND_ROLES, business_constants.RECORD_EDIT_ROLES):
            self.assertEqual(config['customers'], ('user', 'admin', 'super_admin'))
        self.assertEqual(
            business_constants.DELETE_REFERENCE_CHECKS['customers'],
            [('relationship_sales', 'customer_id', '销售订单')],
        )


class CustomerApiTests(TestCase):
    def setUp(self):
        self.user_role = Role.objects.create(name='一般用户', code='user')
        self.operator = User.objects.create_user('customer_operator', password='Test1234!')
        UserProfile.objects.create(user=self.operator, role=self.user_role)
        self.client.login(username='customer_operator', password='Test1234!')

    def customer_payload(self):
        return {
            'kind': '客户管理', 'customer_name': '测试客户',
            'address_province': '广东省', 'address_city': '深圳市',
            'address_district': '南山区', 'address_details': '科技园1号',
            'customer_person': '张三', 'number': '13800000000',
        }

    def test_region_options_paginated_search_and_children(self):
        """测试地区选项接口支持分页、名称/拼音/首字母搜索与按父级过滤。"""
        url = reverse('api-region-options')
        province_rows = [{'id': 1, 'name': '广东省'}]
        with mock.patch('business.views.business_rows', side_effect=[
            [{'total': 34}], province_rows,
        ]) as rows:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'results': province_rows, 'total': 34, 'page': 1, 'page_size': 10,
        })
        count_sql, count_params = rows.call_args_list[0].args
        select_sql, select_params = rows.call_args_list[1].args
        self.assertEqual(count_sql, 'SELECT COUNT(*) AS total FROM region WHERE level=1')
        self.assertEqual(count_params, [])
        self.assertEqual(
            select_sql,
            'SELECT id, name FROM region WHERE level=1 ORDER BY id LIMIT %s OFFSET %s',
        )
        self.assertEqual(select_params, [10, 0])

        with mock.patch('business.views.business_rows', side_effect=[
            [{'total': 6}], [{'id': 2, 'name': '深圳市'}],
        ]) as rows:
            response = self.client.get(url, {'pid': '1', 'page': 2, 'page_size': 5})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['page'], 2)
        self.assertEqual(response.json()['page_size'], 5)
        count_sql, count_params = rows.call_args_list[0].args
        select_sql, select_params = rows.call_args_list[1].args
        self.assertEqual(count_sql, 'SELECT COUNT(*) AS total FROM region WHERE pid=%s')
        self.assertEqual(count_params, [1])
        self.assertEqual(
            select_sql,
            'SELECT id, name FROM region WHERE pid=%s ORDER BY id LIMIT %s OFFSET %s',
        )
        self.assertEqual(select_params, [1, 5, 5])

        with mock.patch('business.views.business_rows', side_effect=[
            [{'total': 0}], [],
        ]) as rows:
            response = self.client.get(url, {'pid': '1', 'q': '深圳'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['results'], [])
        count_sql, count_params = rows.call_args_list[0].args
        select_sql, select_params = rows.call_args_list[1].args
        self.assertEqual(
            count_sql,
            'SELECT COUNT(*) AS total FROM region WHERE pid=%s AND '
            '(name LIKE %s OR pinyin LIKE %s OR first LIKE %s)',
        )
        self.assertEqual(count_params, [1, '%深圳%', '%深圳%', '%深圳%'])
        self.assertEqual(
            select_sql,
            'SELECT id, name FROM region WHERE pid=%s AND '
            '(name LIKE %s OR pinyin LIKE %s OR first LIKE %s) ORDER BY id LIMIT %s OFFSET %s',
        )
        self.assertEqual(select_params, [1, '%深圳%', '%深圳%', '%深圳%', 10, 0])

        with mock.patch('business.views.business_rows') as rows:
            response = self.client.get(url, {'pid': 'abc'})
        self.assertEqual(response.status_code, 400)
        rows.assert_not_called()

    def test_customer_options_pagination_and_search(self):
        """测试客户分页选项接口按编号倒序分页并支持按名称搜索。"""
        url = reverse('api-customer-options')
        page_rows = [{'id': 15 - index, 'customer_name': f'客户{15 - index}'} for index in range(10)]
        with mock.patch('business.views.business_rows', side_effect=[
            [{'total': 15}], page_rows,
        ]) as rows:
            response = self.client.get(url, {'page': 1, 'page_size': 10})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 15)
        self.assertEqual(len(data['results']), 10)
        self.assertEqual(data['results'][0]['customer_name'], '客户15')
        select_sql, select_params = rows.call_args_list[1].args
        self.assertIn('ORDER BY id DESC LIMIT %s OFFSET %s', select_sql)
        self.assertEqual(select_params, [10, 0])
        with mock.patch('business.views.business_rows', side_effect=[
            [{'total': 1}], [{'id': 3, 'customer_name': '特殊客户'}],
        ]) as rows:
            response = self.client.get(url, {'q': '特殊'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['total'], 1)
        search_sql, search_params = rows.call_args_list[0].args
        self.assertIn('customer_name LIKE %s OR id LIKE %s', search_sql)
        self.assertEqual(search_params, ['%特殊%', '%特殊%'])

    def test_general_user_creates_customer(self):
        """测试一般用户可创建客户，返回新增客户编号与名称。"""
        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = [None, (1,), (11,), (111,)]
        cursor.lastrowid = 7
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch('business.views.connections') as connections, \
                mock.patch('business.views.transaction.atomic') as atomic, \
                mock.patch('business.views._audit') as audit:
            connections.__getitem__.return_value = conn
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            response = self.client.post(
                '/api/master/create/', data=json.dumps(self.customer_payload()),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True, 'id': 7, 'customer_name': '测试客户'})
        insert_calls = [call.args for call in cursor.execute.call_args_list
                        if call.args[0].startswith('INSERT INTO customer')]
        self.assertEqual(len(insert_calls), 1)
        self.assertEqual(insert_calls[0][1], [
            '测试客户', '广东省', '深圳市', '南山区', '科技园1号', '张三', '13800000000',
        ])
        audit.assert_called_once()

    def test_create_customer_rejects_duplicate_name(self):
        """测试客户名称重复时创建被拒绝。"""
        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = [(1,)]
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch('business.views.connections') as connections, \
                mock.patch('business.views.transaction.atomic') as atomic, \
                mock.patch('business.views._audit'):
            connections.__getitem__.return_value = conn
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            response = self.client.post(
                '/api/master/create/', data=json.dumps(self.customer_payload()),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn('客户名称已存在', response.json()['detail'])

    def test_create_customer_rejects_city_mismatch(self):
        """测试城市不属于所选省份时创建被拒绝。"""
        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = [None, (1,), None]
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch('business.views.connections') as connections, \
                mock.patch('business.views.transaction.atomic') as atomic, \
                mock.patch('business.views._audit'):
            connections.__getitem__.return_value = conn
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            response = self.client.post(
                '/api/master/create/', data=json.dumps(self.customer_payload()),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn('城市与所选省份不匹配', response.json()['detail'])

    def test_general_user_updates_customer(self):
        """测试一般用户可通过记录保存接口修改客户。"""
        normalized = self.customer_payload()
        normalized.pop('kind')
        cursor = mock.MagicMock()
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch('business.views.connections') as connections, \
                mock.patch('business.views.transaction.atomic') as atomic, \
                mock.patch('business.views._prepare_customer_record', return_value=normalized) as prepare, \
                mock.patch('business.views._audit'):
            connections.__getitem__.return_value = conn
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            response = self.client.post(
                '/api/records/save/',
                data=json.dumps({
                    'kind': 'customers', 'id': '7', 'data': normalized, 'password': 'Test1234!',
                }),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 200)
        prepare.assert_called_once()
        update_sqls = [call.args[0] for call in cursor.execute.call_args_list
                       if call.args[0].startswith('UPDATE customer')]
        self.assertEqual(len(update_sqls), 1)
        self.assertIn('customer_name=%s', update_sqls[0])
        self.assertNotIn('id=%s', update_sqls[0].split('WHERE')[0])

    def test_delete_customer_blocked_when_referenced_by_sales(self):
        """测试被销售订单引用的客户禁止删除。"""
        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = [(1,), (1,)]
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch('business.views.connections') as connections, \
                mock.patch('business.views.transaction.atomic') as atomic, \
                mock.patch('business.views._audit'):
            connections.__getitem__.return_value = conn
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            response = self.client.post(
                '/api/records/delete/',
                data=json.dumps({'kind': 'customers', 'id': '7', 'password': 'Test1234!'}),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn('客户已被销售订单引用，不能删除', response.json()['detail'])

    def test_sales_record_detail_includes_customer_name(self):
        """测试销售订单详情返回客户名称，供编辑弹窗回填分页选择器标签。"""
        with mock.patch('business.views.business_rows', return_value=[
            {'id': 'SO001', 'customer_id': 7, 'order_amount': '10.00', 'order_revenue': '8.00',
             'sales_date': '2026-12-01', 'invoice_date': None, 'done_date': None,
             'customer_name': '测试客户'},
        ]) as rows:
            response = self.client.get(reverse('api-record-detail', args=['sales', 'SO001']))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['customer_name'], '测试客户')
        sql = rows.call_args_list[0].args[0]
        self.assertIn('LEFT JOIN customer', sql)
        self.assertIn('c.customer_name', sql)

    def test_customer_list_page_renders_for_general_user(self):
        """测试一般用户可访问客户管理列表页并看到新增、删除入口与客户编号列。"""
        def fake_rows(sql, params=None):
            if 'COUNT(*)' in sql:
                return [{'total': 1}]
            return [{
                'id': 7, 'customer_name': '测试客户', 'address_province': '广东省',
                'address_city': '深圳市', 'address_district': '南山区',
                'address_details': '科技园1号', 'customer_person': '张三', 'number': '13800000000',
            }]
        with mock.patch('business.views.business_rows', side_effect=fake_rows):
            response = self.client.get(reverse('customers'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn('客户管理', html)
        self.assertIn('客户编号', html)
        self.assertIn('openSimpleCreate', html)
        self.assertIn('deleteSelectedBtn', html)
        self.assertIn('data-default-sort-key="id"', html)


class CustomerFrontendTests(SimpleTestCase):
    def test_customer_frontend_hooks_present_in_static_locations(self):
        """测试客户前端表单、地区分页选择器、销售订单客户下拉与快捷新增钩子在两处静态目录一致存在。"""
        for base in (CORE_STATIC, STATICFILES_CORE):
            with self.subTest(location=base.parent.name):
                dialogs = (base / 'js' / 'forms-dialogs.js').read_text(encoding='utf-8')
                app = (base / 'app.js').read_text(encoding='utf-8')
                css = (base / 'app.css').read_text(encoding='utf-8')
                self.assertIn("customers: ['id', 'customer_name']", dialogs)
                self.assertIn('data-kind="customers" data-name="customer_id"', dialogs)
                self.assertIn('data-customer-quick-add-panel', dialogs)
                self.assertIn('data-customer-quick-add', dialogs)
                self.assertIn('/api/options/regions/', dialogs)
                self.assertIn('window.bindRegionSelects = function', dialogs)
                self.assertIn('data-region-select', dialogs)
                self.assertIn('ps-menu-up', dialogs)
                self.assertIn('page_size=${REGION_PAGE_SIZE}${pidParam}', dialogs)
                self.assertNotIn('initRegionCascade', dialogs)
                self.assertIn('function bindCustomerQuickAdd(dialog)', dialogs)
                self.assertNotIn("option('customers')", dialogs)
                self.assertIn("title === '客户管理'", app)
                self.assertIn('window.bindRegionSelects?.', app)
                self.assertNotIn('initRegionCascade', app)
                self.assertIn('.customer-form-grid', css)
                self.assertIn('.quick-add-panel', css)
                self.assertIn('.ps-menu.ps-menu-up', css)

    def test_customer_form_has_no_customer_id_field(self):
        """测试客户表单不包含客户编号字段，省市区使用可搜索分页选择器占位。"""
        for base in (CORE_STATIC, STATICFILES_CORE):
            with self.subTest(location=base.parent.name):
                dialogs = (base / 'js' / 'forms-dialogs.js').read_text(encoding='utf-8')
                start = dialogs.index('const REGION_FIELD_PLACEHOLDERS =')
                end = dialogs.index('window.customerFormHtml = customerFormHtml;')
                form_source = dialogs[start:end]
                self.assertIn('name="${name}"', form_source)
                self.assertIn('class="ps-search"', form_source)
                self.assertIn('class="ps-pager"', form_source)
                self.assertNotIn('<select', form_source)
                for field in ('address_province', 'address_city', 'address_district'):
                    self.assertIn(f"regionFieldHtml('{field}'", form_source)
                for name in ('customer_name', 'address_details', 'customer_person', 'number'):
                    self.assertIn(f'name="{name}"', form_source)
                self.assertNotIn('客户编号', form_source)
                self.assertNotIn('name="id"', form_source)
