"""测试前端模块化加载、静态文件可用性以及 services 兼容层的导出。"""

import re
from pathlib import Path

from django.test import SimpleTestCase

from business.constants import PRODUCT_UNITS


ROOT = Path(__file__).resolve().parents[1]
CORE_STATIC = ROOT / 'core' / 'static' / 'core'
STATICFILES_CORE = ROOT / 'staticfiles' / 'core'
BASE_TEMPLATE = ROOT / 'core' / 'templates' / 'core' / 'base.html'

MODULE_NAMES = [
    'core-utils.js',
    'i18n-theme.js',
    'top-shortcuts.js',
    'table-list.js',
    'assistant-panel.js',
    'forms-dialogs.js',
    'shell-tabs.js',
]


def frontend_sources():
    sources = [CORE_STATIC / 'app.js']
    sources.extend(sorted((CORE_STATIC / 'js').glob('*.js')))
    return '\n'.join(path.read_text(encoding='utf-8') for path in sources)


class FrontendModuleTests(SimpleTestCase):
    def test_base_template_loads_app_as_module(self):
        text = BASE_TEMPLATE.read_text(encoding='utf-8')
        self.assertIn('type="module" src="{% static_v \'core/app.js\' %}"', text)

    def test_module_files_exist_in_both_static_locations(self):
        for name in MODULE_NAMES:
            with self.subTest(module=name):
                self.assertTrue((CORE_STATIC / 'js' / name).is_file())
                self.assertTrue((STATICFILES_CORE / 'js' / name).is_file())

    def test_app_entry_imports_all_modules(self):
        text = (CORE_STATIC / 'app.js').read_text(encoding='utf-8')
        for name in MODULE_NAMES:
            with self.subTest(module=name):
                self.assertIn(name, text)

    def test_global_api_hooks_are_preserved(self):
        text = frontend_sources()
        for hook in (
            'window.IPMSAssistant',
            'window.IPMS_syncTheme',
            'window.showToast',
            'window.changeListPage',
            'window.syncPageHScroll',
            'window.openFormDialog',
            'window.formDataFromDialog',
            'window.IPMS_openTab',
            'window.IPMS_closeAllTabs',
        ):
            with self.subTest(hook=hook):
                self.assertIn(hook, text)

    def test_inbound_form_field_order(self):
        expected = ['生产订单', '入库时间', '仓库', '送货人', '送货人联系方式', '收货人', '收货复核人']
        for base in (CORE_STATIC, STATICFILES_CORE):
            with self.subTest(location=base.name):
                text = (base / 'js' / 'forms-dialogs.js').read_text(encoding='utf-8')
                match = re.search(r"title\.includes\('入库'\).*?showRelation\('新增入库单', `(.*?)`, submitInbound\)", text, re.S)
                self.assertIsNotNone(match, '缺少新增入库单表单')
                labels = re.findall(r'<label>([^<${]+)', match.group(1))
                self.assertEqual(labels, expected)
                css = (base / 'app.css').read_text(encoding='utf-8')
                self.assertIn('.inbound-form-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }', css)
                self.assertIn('.inbound-form-grid label:has([name="warehouses_id"]) { grid-column: 1 / -1; }', css)

    def test_inbound_production_autofills_details(self):
        for base in (CORE_STATIC, STATICFILES_CORE):
            with self.subTest(location=base.name):
                text = (base / 'js' / 'forms-dialogs.js').read_text(encoding='utf-8')
                self.assertIn('function bindInboundProductionDetails(dialog)', text)
                self.assertIn("if (!record) bindInboundProductionDetails(document.getElementById('formDialog'));", text)
                self.assertIn("[data-paged-select][data-name=\"production_order_id\"]", text)
                self.assertIn("host.addEventListener('pagedchange'", text)
                self.assertIn('/api/records/production/', text)
                self.assertIn('inbound_num: detail.amount', text)
                self.assertIn("toast('该生产订单暂无产品明细'", text)

    def test_sales_form_field_order_and_grid(self):
        expected = ['销售订单编号', '客户', '下单时间', '开票时间', '完成时间']
        for base in (CORE_STATIC, STATICFILES_CORE):
            with self.subTest(location=base.name):
                text = (base / 'js' / 'forms-dialogs.js').read_text(encoding='utf-8')
                match = re.search(r"title\.includes\('销售'\).*?showRelation\('新增销售订单', `(.*?)`, submitSales\)", text, re.S)
                self.assertIsNotNone(match, '缺少新增销售订单表单')
                body = match.group(1)
                labels = re.findall(r'<label>([^<${]+)', body)
                self.assertEqual(labels, expected)
                self.assertIn('class="form-grid sales-form-grid"', body)
                self.assertIn('${customerCell}', body)
                self.assertIn('data-customer-quick-add', body)
                css = (base / 'app.css').read_text(encoding='utf-8')
                self.assertIn('.sales-form-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }', css)
                self.assertIn('.sales-form-grid label:has([name="id"]) { grid-column: 1; }', css)
                self.assertIn('.sales-form-grid label:has([name="customer_id"]) { grid-column: 2; }', css)
                self.assertIn('.sales-form-grid label:has([name="sales_date"]) { grid-column: 1; }', css)
                self.assertIn('.sales-form-grid label:has([name="invoice_date"]) { grid-column: 1; }', css)
                self.assertIn('.sales-form-grid label:has([name="done_date"]) { grid-column: 2; }', css)

    def test_outbound_form_order_details_and_autofill(self):
        expected = ['销售订单', '出库时间', '收货人', '收货人电话', '发货人', '发货复核人']
        for base in (CORE_STATIC, STATICFILES_CORE):
            with self.subTest(location=base.name):
                text = (base / 'js' / 'forms-dialogs.js').read_text(encoding='utf-8')
                match = re.search(r"title\.includes\('出库'\).*?showRelation\('新增出库单', `(.*?)`, submitOutbound\)", text, re.S)
                self.assertIsNotNone(match, '缺少新增出库单表单')
                body = match.group(1)
                labels = re.findall(r'<label>([^<${]+)', body)
                self.assertEqual(labels, expected)
                self.assertIn('class="form-grid outbound-form-grid"', body)
                self.assertIn('${outboundSalesCell}', body)
                self.assertIn('<div class="detail-head"><span>产品</span><span>数量</span>', body)
                self.assertNotIn('name="contract_id"', body)
                self.assertNotIn('name="warehouses_id"', body)
                self.assertIn("data.details = detailPayload(['product_id','outbound_num']);", text)
                self.assertIn('sales: [\'id\', \'id\']', text)
                self.assertIn('outbound: [\'product_id\', \'outbound_num\']', text)
                self.assertIn('function bindSalesOutboundDetails(dialog)', text)
                self.assertIn("if (!record) bindSalesOutboundDetails(document.getElementById('formDialog'));", text)
                self.assertIn('/api/records/sales/', text)
                self.assertIn('outbound_num: detail.product_amount', text)
                css = (base / 'app.css').read_text(encoding='utf-8')
                self.assertIn('.outbound-form-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }', css)


class ProductUnitTests(SimpleTestCase):
    def test_product_unit_options_match_backend_constant(self):
        expected = list(PRODUCT_UNITS)
        self.assertEqual(expected[0], '套')
        for path in (CORE_STATIC / 'app.js', STATICFILES_CORE / 'app.js'):
            with self.subTest(path=path):
                text = path.read_text(encoding='utf-8')
                match = re.search(r'<select name="unit">(.*?)</select>', text)
                self.assertIsNotNone(match, '产品表单中缺少单位下拉框')
                options = re.findall(r'<option value="([^"]+)">', match.group(1))
                self.assertEqual(options, expected)


class RefactorShimTests(SimpleTestCase):
    def test_services_shim_exports_all_public_names(self):
        from core import services

        for name in services.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(services, name))

    def test_assistant_context_helper_is_available(self):
        from assistant.context import assistant_shortcut_context

        self.assertTrue(callable(assistant_shortcut_context))
