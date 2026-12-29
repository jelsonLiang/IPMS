"""测试入库管理分页选项 API 与全量选项接口，覆盖搜索、分页、字段契约与权限约束。"""

from unittest import mock

from accounts.models import Role, UserProfile
from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse


class FakeBusinessRows:
    """基于内存表模拟 business_rows，仅处理选项接口与记录详情接口用到的查询。"""

    def __init__(self, tables):
        self.tables = tables
        self.calls = []

    def __call__(self, sql, params=None):
        params = list(params or [])
        self.calls.append((sql, params))
        import re
        match = re.search(r'\bFROM\s+(\w+)', sql)
        table = match.group(1) if match else None
        if table is None or table not in self.tables:
            return []
        rows = list(self.tables.get(table, []))
        if 'is_on_the_shelf=1' in sql:
            rows = [row for row in rows if row.get('is_on_the_shelf') == 1]
        like_fields = sql.split('WHERE ')[1].split('ORDER BY')[0].split('LIMIT')[0] if 'WHERE ' in sql else ''
        conditions = [
            (field, params[index])
            for index, field in enumerate(re.findall(r'(\w+)\s+LIKE\s+%s', like_fields))
            if index < len(params)
        ]
        if conditions:
            rows = [
                row for row in rows
                if any(str(pattern).strip('%') in str(row.get(field, ''))
                       for field, pattern in conditions)
            ]
        if 'COUNT(*)' in sql:
            return [{'total': len(rows)}]
        if 'ORDER BY ' in sql:
            order_expr = sql.split('ORDER BY ')[1].split('LIMIT')[0].strip()
            order_field, _, direction = order_expr.partition(' ')
            rows.sort(key=lambda row: str(row.get(order_field, '')), reverse=direction.upper() == 'DESC')
        if 'LIMIT %s OFFSET %s' in sql and len(params) >= 2:
            page_size, offset = params[-2], params[-1]
            rows = rows[offset:offset + page_size]
        return rows


class InboundOptionsTests(TestCase):
    """入库管理分页选项 API 测试。"""

    def setUp(self):
        self.client = Client()
        self.admin_role = Role.objects.create(name='管理员', code='admin')
        self.admin = User.objects.create_user('admin_test', password='Test1234!')
        UserProfile.objects.create(user=self.admin, role=self.admin_role)
        self.client.login(username='admin_test', password='Test1234!')
        self.fake = FakeBusinessRows({
            'relationship_production': [],
            'warehouses': [],
            'product': [],
            'contract': [],
            'customer': [],
            'relationship_sales': [],
            'relationship_inbound': [],
            'production_details': [],
        })
        patcher = mock.patch('business.views.business_rows', side_effect=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_api_production_options_empty(self):
        """测试生产订单分页选项接口在无数据时正确返回。"""
        url = reverse('api-production-options')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('results', data)
        self.assertIn('total', data)
        self.assertEqual(data['total'], 0)
        self.assertEqual(data['results'], [])

    def test_api_warehouses_options_empty(self):
        """测试仓库分页选项接口在无数据时正确返回。"""
        url = reverse('api-warehouses-options')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('results', data)
        self.assertIn('total', data)
        self.assertEqual(data['total'], 0)
        self.assertEqual(data['results'], [])

    def test_api_production_options_with_data(self):
        """测试生产订单分页选项接口在有数据时按编号倒序返回。"""
        self.fake.tables['relationship_production'] = [
            {'id': 'PO001'}, {'id': 'PO002'},
        ]
        url = reverse('api-production-options')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 2)
        self.assertEqual(len(data['results']), 2)
        self.assertEqual(data['results'][0]['id'], 'PO002')
        self.assertEqual(data['results'][1]['id'], 'PO001')

    def test_api_warehouses_options_with_data(self):
        """测试仓库分页选项接口在有数据时正确返回。"""
        self.fake.tables['warehouses'] = [
            {'id': 'WH001', 'name': '主仓库'},
            {'id': 'WH002', 'name': '分仓库'},
            {'id': 'WH003', 'name': '临时仓库'},
        ]
        url = reverse('api-warehouses-options')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 3)
        self.assertEqual(len(data['results']), 3)
        self.assertEqual(data['results'][0]['name'], '临时仓库')

    def test_api_production_options_search(self):
        """测试生产订单分页选项支持按编号关键字搜索。"""
        self.fake.tables['relationship_production'] = [
            {'id': 'PO_SPECIAL'}, {'id': 'PO_GENERAL'},
        ]
        url = reverse('api-production-options')
        response = self.client.get(url, {'q': 'SPECIAL'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['results'][0]['id'], 'PO_SPECIAL')

    def test_api_warehouses_options_search(self):
        """测试仓库分页选项支持按名称或编号关键字搜索。"""
        self.fake.tables['warehouses'] = [
            {'id': 'WH_A', 'name': 'Alpha仓库'},
            {'id': 'WH_B', 'name': 'Beta仓库'},
        ]
        url = reverse('api-warehouses-options')
        response = self.client.get(url, {'q': 'Beta'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['results'][0]['name'], 'Beta仓库')

    def test_api_production_options_pagination(self):
        """测试生产订单分页选项支持分页。"""
        self.fake.tables['relationship_production'] = [
            {'id': f'PO{i:03d}'} for i in range(15)
        ]
        url = reverse('api-production-options')
        response = self.client.get(url, {'page': 1, 'page_size': 10})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 15)
        self.assertEqual(len(data['results']), 10)
        self.assertEqual(data['page'], 1)
        self.assertEqual(data['results'][0]['id'], 'PO014')
        response = self.client.get(url, {'page': 2, 'page_size': 10})
        data = response.json()
        self.assertEqual(len(data['results']), 5)
        self.assertEqual(data['results'][0]['id'], 'PO004')

    def test_api_warehouses_options_pagination(self):
        """测试仓库分页选项支持分页。"""
        self.fake.tables['warehouses'] = [
            {'id': f'WH{i:03d}', 'name': f'仓库{i}'} for i in range(8)
        ]
        url = reverse('api-warehouses-options')
        response = self.client.get(url, {'page': 1, 'page_size': 5})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 8)
        self.assertEqual(len(data['results']), 5)
        response = self.client.get(url, {'page': 2, 'page_size': 5})
        data = response.json()
        self.assertEqual(len(data['results']), 3)

    def test_api_options_returns_raw_rows(self):
        """测试全量选项接口按 kind 返回原始字段行，兼容现有原生下拉框。"""
        self.fake.tables.update({
            'product': [
                {'id': 'P001', 'name': '产品一', 'product_model': 'M1', 'is_on_the_shelf': 1},
                {'id': 'P002', 'name': '产品二', 'product_model': 'M2', 'is_on_the_shelf': 0},
            ],
            'warehouses': [{'id': 1, 'name': '主仓库'}],
            'customer': [{'id': 'CU001', 'customer_name': '客户一'}],
            'contract': [{'id': 'C001', 'contract_name': '合同一'}],
            'relationship_sales': [{'id': 'SO001', 'sales_date': '2026-12-01'}],
            'relationship_production': [{'id': 'PO001', 'contract_id': 'C001'}],
        })
        url = reverse('api-options')
        expected = {
            'products': [{'id': 'P001', 'name': '产品一', 'product_model': 'M1', 'is_on_the_shelf': 1}],
            'warehouses': [{'id': 1, 'name': '主仓库'}],
            'customers': [{'id': 'CU001', 'customer_name': '客户一'}],
            'contracts': [{'id': 'C001', 'contract_name': '合同一'}],
            'sales': [{'id': 'SO001', 'sales_date': '2026-12-01'}],
            'production': [{'id': 'PO001', 'contract_id': 'C001'}],
        }
        for kind, rows in expected.items():
            with self.subTest(kind=kind):
                response = self.client.get(url, {'kind': kind})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['results'], rows)

    def test_api_options_search_and_unknown_kind(self):
        """测试全量选项接口的关键字筛选与未知类型处理。"""
        self.fake.tables['warehouses'] = [
            {'id': 1, 'name': '主仓库'},
            {'id': 2, 'name': '分仓库'},
        ]
        url = reverse('api-options')
        response = self.client.get(url, {'kind': 'warehouses', 'q': '分'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['results'], [{'id': 2, 'name': '分仓库'}])
        response = self.client.get(url, {'kind': 'unknown'})
        self.assertEqual(response.status_code, 400)

    def test_inbound_record_detail_includes_warehouse_name(self):
        """测试入库记录详情返回仓库名称，供分页选择器回填显示。"""
        self.fake.tables['relationship_inbound'] = [
            {'production_order_id': 'PO001', 'warehouses_id': 1,
             'inbound_time': '2026-12-01', 'warehouse_name': '主仓库'},
        ]
        url = reverse('api-record-detail', args=['inbound', 'PO001'])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['warehouse_name'], '主仓库')
        sql = next(sql for sql, _ in self.fake.calls if 'LEFT JOIN warehouses' in sql)
        self.assertIn('w.name AS warehouse_name', sql)

    def test_production_record_detail_returns_details_for_inbound_autofill(self):
        """测试生产订单详情接口返回产品明细，供入库单自动带出。"""
        self.fake.tables['relationship_production'] = [{'id': 'PO001', 'contract_id': 'C001'}]
        self.fake.tables['production_details'] = [
            {'product_id': 'P001', 'product_name': '产品一', 'amount': '12.5000'},
            {'product_id': 'P002', 'product_name': '产品二', 'amount': '3.0000'},
        ]
        url = reverse('api-record-detail', args=['production', 'PO001'])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['id'], 'PO001')
        self.assertEqual(data['details'], [
            {'product_id': 'P001', 'product_name': '产品一', 'amount': '12.5000'},
            {'product_id': 'P002', 'product_name': '产品二', 'amount': '3.0000'},
        ])

    def test_api_sales_options_search_and_pagination(self):
        """测试销售订单分页选项支持搜索与分页。"""
        self.fake.tables['relationship_sales'] = [
            {'id': f'SO{i:03d}', 'sales_date': '2026-12-01'} for i in range(15)
        ]
        url = reverse('api-sales-options')
        response = self.client.get(url, {'page': 1, 'page_size': 10})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['total'], 15)
        self.assertEqual(len(data['results']), 10)
        self.assertEqual(data['results'][0]['id'], 'SO014')
        response = self.client.get(url, {'page': 2, 'page_size': 10})
        self.assertEqual(len(response.json()['results']), 5)
        response = self.client.get(url, {'q': 'SO00'})
        self.assertEqual(response.json()['total'], 10)
        response = self.client.get(url, {'q': '2026-12-01'})
        self.assertEqual(response.json()['total'], 15)

    def test_unauthenticated_cannot_access_options(self):
        """测试未登录用户无法访问分页选项 API 与全量选项 API。"""
        self.client.logout()
        url = reverse('api-production-options')
        response = self.client.get(url)
        self.assertIn(response.status_code, [302, 403])
        url = reverse('api-warehouses-options')
        response = self.client.get(url)
        self.assertIn(response.status_code, [302, 403])
        response = self.client.get(reverse('api-options'), {'kind': 'warehouses'})
        self.assertIn(response.status_code, [302, 403])
        response = self.client.get(reverse('api-sales-options'))
        self.assertIn(response.status_code, [302, 403])
