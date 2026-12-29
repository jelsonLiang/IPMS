"""测试库存管理列表的展示列、关联查询、搜索筛选排序与旧版列偏好兼容逻辑。"""

import json
from unittest import mock

from accounts.models import Role, UserProfile
from business.models import ListColumnPreference
from core.constants import DEFAULT_SORT_CONFIG, LIST_COLUMNS
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


class InventoryConfigTests(SimpleTestCase):
    def test_inventory_list_columns_and_default_sort(self):
        """测试库存管理展示列顺序、移除仓库ID且默认按库存数量降序。"""
        self.assertEqual(LIST_COLUMNS['inventory'], [
            ('product_id', '产品编号'),
            ('product_name', '产品名称'),
            ('product_model', '产品型号'),
            ('warehouse_name', '仓库名称'),
            ('warehouse_address', '仓库地址'),
            ('inventory_amount', '库存数量'),
        ])
        self.assertEqual(DEFAULT_SORT_CONFIG['inventory'], (('inventory_amount', 'desc'),))


class InventoryListTests(TestCase):
    def setUp(self):
        self.user_role = Role.objects.create(name='一般用户', code='user')
        self.operator = User.objects.create_user('inventory_operator', password='Test1234!')
        UserProfile.objects.create(user=self.operator, role=self.user_role)
        self.client.login(username='inventory_operator', password='Test1234!')
        self.calls = []

        def fake_rows(sql, params=None):
            params = list(params or [])
            self.calls.append((sql, params))
            if 'FROM warehouses ORDER BY name' in sql:
                return [{'value': 3, 'label': '主仓库'}]
            if 'COUNT(*)' in sql:
                return [{'total': 1}]
            return [{
                'product_id': 'P001', 'product_name': '产品一', 'product_model': 'M1',
                'warehouse_name': '主仓库', 'warehouse_address': '园区一号路',
                'inventory_amount': '12.0000',
            }]

        patcher = mock.patch('business.views.business_rows', side_effect=fake_rows)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_inventory_list_renders_joined_columns(self):
        """测试库存列表展示六列并左连接产品与仓库档案，仓库ID不再出现。"""
        response = self.client.get(reverse('inventory'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        for label in ('产品编号', '产品名称', '产品型号', '仓库名称', '仓库地址', '库存数量'):
            self.assertIn(label, html)
        self.assertNotIn('仓库ID', html)
        self.assertIn('产品一', html)
        self.assertIn('园区一号路', html)
        self.assertIn("openInventoryDialog('P001')", html)
        list_sql = next(sql for sql, _ in self.calls
                        if 'relationship_inventory i' in sql and 'COUNT(*)' not in sql)
        self.assertIn('LEFT JOIN product p ON p.id=i.product_id', list_sql)
        self.assertIn('LEFT JOIN warehouses w ON w.id=i.warehouses_id', list_sql)
        self.assertIn('WHERE i.inventory_amount > 0', list_sql)
        self.assertIn('ORDER BY inventory_amount DESC', list_sql)

    def test_inventory_search_matches_five_fields(self):
        """测试库存搜索按产品编号、产品名称、产品型号、仓库名称、仓库地址五字段模糊匹配。"""
        response = self.client.get(reverse('inventory'), {'q': 'P0'})
        self.assertEqual(response.status_code, 200)
        count_sql, count_params = next(
            (sql, params) for sql, params in self.calls
            if 'COUNT(*)' in sql and 'relationship_inventory' in sql
        )
        self.assertIn(
            'i.product_id LIKE %s OR p.name LIKE %s OR p.product_model LIKE %s '
            'OR w.name LIKE %s OR w.address LIKE %s',
            count_sql,
        )
        self.assertEqual(count_params, ['%P0%'] * 5)

    def test_inventory_filter_and_sort(self):
        """测试仓库筛选继续按仓库编号过滤，且显示列可切换排序。"""
        response = self.client.get(reverse('inventory'), {'filter': '3', 'sort': 'product_name', 'order': 'asc'})
        self.assertEqual(response.status_code, 200)
        list_sql, list_params = next(
            (sql, params) for sql, params in self.calls
            if 'relationship_inventory' in sql and 'COUNT(*)' not in sql
        )
        self.assertIn('i.warehouses_id=%s', list_sql)
        self.assertIn('ORDER BY product_name ASC', list_sql)
        self.assertEqual(list_params, ['3', 15, 0])

    def test_inventory_default_sort_rejects_unknown_column(self):
        """测试非法排序列回退到默认库存数量降序。"""
        response = self.client.get(reverse('inventory'), {'sort': 'id', 'order': 'asc'})
        self.assertEqual(response.status_code, 200)
        list_sql = next(sql for sql, _ in self.calls
                        if 'relationship_inventory' in sql and 'COUNT(*)' not in sql)
        self.assertIn('ORDER BY inventory_amount DESC', list_sql)

    def test_legacy_inventory_column_preference_adds_new_columns(self):
        """测试旧版库存列偏好自动补入新增四列并保留原有隐藏选择。"""
        preference = ListColumnPreference.objects.create(
            user=self.operator, page_key='inventory', columns=json.dumps(['product_id']),
        )
        response = self.client.get(reverse('inventory'))
        self.assertEqual(response.status_code, 200)
        visible = [key for key, _ in response.context['columns']]
        self.assertEqual(visible, [
            'product_id', 'product_name', 'product_model',
            'warehouse_name', 'warehouse_address',
        ])
        preference.refresh_from_db()
        stored = json.loads(preference.columns)
        self.assertIn('warehouse_address', stored)
        self.assertIn('__inventory_v2', stored)

    def test_new_inventory_column_preference_keeps_user_choices(self):
        """测试升级后重新保存的列偏好不会被再次当作旧版偏好处理。"""
        response = self.client.post(
            reverse('api-list-columns'),
            data=json.dumps({
                'page_key': 'inventory', 'columns': ['product_id', 'inventory_amount'],
                'widths': {}, 'width_locked': False,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        preference = ListColumnPreference.objects.get(user=self.operator, page_key='inventory')
        self.assertIn('__inventory_v2', json.loads(preference.columns))
        response = self.client.get(reverse('inventory'))
        self.assertEqual(response.status_code, 200)
        visible = [key for key, _ in response.context['columns']]
        self.assertEqual(visible, ['product_id', 'inventory_amount'])
        response = self.client.get(reverse('api-list-columns'), {'page_key': 'inventory'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['columns'], ['product_id', 'inventory_amount'])
