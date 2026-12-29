"""测试业务新增弹框材料识别的文件解析、默认模型获取与识别接口基础路径。"""

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from unittest import mock

from accounts.models import Role, UserProfile
from assistant.models import AssistantConfig
from core import form_extract
from core.form_extract import (
    build_extract_prompt, parse_extract_response, validate_upload,
)


class FormExtractHelperTests(TestCase):
    def test_validate_upload_rejects_bad_extension(self):
        upload = SimpleUploadedFile('test.exe', b'x')
        with self.assertRaises(Exception):
            validate_upload(upload)

    def test_parse_extract_response_normalizes_json(self):
        raw = '```json\n{"main": {"name": "产品A", "price": null}, "details": [{"amount": 2}]}\n```'
        result = parse_extract_response(raw)
        self.assertEqual(result['main']['name'], '产品A')
        self.assertEqual(result['main']['price'], '')
        self.assertEqual(result['details'][0]['amount'], '2')

    def test_build_prompt_contains_field_schema(self):
        prompt = build_extract_prompt(
            '材料内容',
            [{'name': 'name', 'label': '产品名称', 'type': 'text', 'options': [], 'required': True}],
            [],
        )
        self.assertIn('产品名称', prompt)
        self.assertIn('材料内容', prompt)

    def test_build_prompt_describes_lookup_kinds(self):
        prompt = build_extract_prompt(
            '材料内容', [],
            [{'name': 'product_id', 'label': '产品', 'kind': 'products'}],
        )
        self.assertIn('"kind": "products"', prompt)
        self.assertIn('product_code', prompt)

    def test_build_prompt_requests_customer_profile(self):
        prompt = build_extract_prompt(
            '材料内容',
            [{'name': 'customer_id', 'label': '客户', 'kind': 'customers'}],
            [],
        )
        self.assertIn('"customer"', prompt)
        self.assertIn('address_district', prompt)
        self.assertIn('customer_person', prompt)

    def test_parse_extract_response_keeps_customer_object(self):
        raw = (
            '{"main": {"id": "S1"}, "details": [], '
            '"customer": {"customer_name": "玉溪红塔供电局", "number": "15188188723", "empty": ""}}'
        )
        result = parse_extract_response(raw)
        self.assertEqual(result['customer']['customer_name'], '玉溪红塔供电局')
        self.assertEqual(result['customer']['number'], '15188188723')
        self.assertNotIn('empty', result['customer'])

    def test_resolve_lookup_fields_fallback_uses_product_code_from_raw_text(self):
        detail_fields = [{'name': 'product_id', 'label': '产品', 'kind': 'products'}]
        result = {'main': {}, 'details': [{'product_id': '名称不准', 'product_amount': '2'}]}
        raw_text = '商品编号：0001255133\t商户商品编号：gdnhsjy-64'
        product_row = {
            'id': '0001255133',
            'name': '预付费式售电终端（YXDi-220-103）',
            'product_model': 'YXDi-220-103',
        }
        with mock.patch('core.form_extract.business_rows', return_value=[product_row]):
            resolved = form_extract.resolve_lookup_fields(
                result, [], detail_fields, raw_text=raw_text,
            )
        self.assertEqual(resolved['details'][0]['product_id'], '0001255133')
        self.assertEqual(resolved['details'][0]['product_name'], '预付费式售电终端（YXDi-220-103）')
        self.assertNotIn('warnings', resolved)

    def test_resolve_lookup_fields_unmatched_customer_builds_profile(self):
        fields = [{'name': 'customer_id', 'label': '客户', 'kind': 'customers'}]
        result = {
            'main': {'id': '0504EPO202611000382', 'customer_id': '玉溪红塔供电局'},
            'details': [{'product_amount': '40'}],
            'customer': {
                'customer_name': '玉溪红塔供电局',
                'customer_person': '袁绒',
                'number': '15188188723',
                'address_province': '云南',
                'address_city': '玉溪',
                'address_district': '红塔区',
                'address_details': '城区 玉兴路73号玉溪红塔供电局',
            },
        }

        def fake_rows(sql, params=None):
            if 'FROM customer' in sql:
                return []
            if 'level=1' in sql:
                return [{'id': 1, 'name': '云南省'}]
            if 'level=2' in sql:
                self.assertEqual(params, [1])
                return [{'id': 10, 'name': '玉溪市'}]
            if 'level=3' in sql:
                self.assertEqual(params, [10])
                return [{'id': 100, 'name': '红塔区'}]
            return []

        with mock.patch('core.form_extract.business_rows', side_effect=fake_rows):
            resolved = form_extract.resolve_lookup_fields(result, fields, [])
        self.assertEqual(resolved['main']['customer_id'], '')
        self.assertEqual(resolved['main']['customer_name'], '玉溪红塔供电局')
        profile = resolved['customer_profile']
        self.assertEqual(profile['customer_name'], '玉溪红塔供电局')
        self.assertEqual(profile['customer_person'], '袁绒')
        self.assertEqual(profile['number'], '15188188723')
        self.assertEqual(profile['address_province'], '云南省')
        self.assertEqual(profile['address_city'], '玉溪市')
        self.assertEqual(profile['address_district'], '红塔区')
        self.assertEqual(profile['address_details'], '城区 玉兴路73号玉溪红塔供电局')
        self.assertIn('未匹配到客户：玉溪红塔供电局，已填入新增客户区域，请核对后保存', resolved['warnings'])

    def test_resolve_lookup_fields_matches_product_and_customer(self):
        fields = [{'name': 'customer_id', 'label': '客户', 'kind': 'customers'}]
        detail_fields = [{'name': 'product_id', 'label': '产品', 'kind': 'products'}]
        result = {
            'main': {'id': '0504EPO202611000382', 'sales_date': '2026-11-23', 'customer_id': '玉溪红塔供电局'},
            'details': [
                {
                    'product_id': '台架整体防护小动物触碰的隔离式装置-变压器台区',
                    'product_code': '0001225446',
                    'product_amount': '40',
                },
                {'product_id': '不存在的产品', 'product_amount': '2'},
            ],
        }

        def fake_rows(sql, params=None):
            if 'product' in sql:
                return [{
                    'id': '0001225446',
                    'name': '台架整体防护小动物触碰的隔离式装置-变压器台区',
                    'product_model': 'TA-1',
                }]
            return [{'id': 'C001', 'name': '玉溪红塔供电局'}]

        with mock.patch('core.form_extract.business_rows', side_effect=fake_rows):
            resolved = form_extract.resolve_lookup_fields(result, fields, detail_fields)
        self.assertEqual(resolved['main']['customer_id'], 'C001')
        self.assertEqual(resolved['main']['customer_name'], '玉溪红塔供电局')
        self.assertEqual(resolved['details'][0]['product_id'], '0001225446')
        self.assertEqual(
            resolved['details'][0]['product_name'],
            '台架整体防护小动物触碰的隔离式装置-变压器台区',
        )
        self.assertEqual(resolved['details'][1]['product_id'], '')
        self.assertEqual(resolved['details'][1]['product_name'], '不存在的产品')
        self.assertEqual(resolved['details'][1]['product_amount'], '2')
        self.assertIn('未匹配到产品：不存在的产品，请手动选择', resolved['warnings'])

    def test_extract_uploaded_text_closes_temp_file_before_handler(self):
        upload = SimpleUploadedFile('sample.pdf', b'file-bytes', content_type='application/pdf')

        def handler(path):
            with open(path, 'rb') as handle:
                return handle.read().decode('ascii'), None

        with mock.patch('core.form_extract.extract_text_from_pdf', side_effect=handler):
            text, notice = form_extract.extract_uploaded_text(upload, '.pdf')
        self.assertEqual(text, 'file-bytes')
        self.assertIsNone(notice)

    def test_ocr_lines_sorts_by_visual_rows(self):
        result = [
            [[[100, 10], [150, 10], [150, 22], [100, 22]], '右侧', 0.9],
            [[[10, 11], [50, 11], [50, 21], [10, 21]], '左侧', 0.9],
            [[[10, 40], [50, 40], [50, 52], [10, 52]], '第二行', 0.9],
        ]
        text = form_extract._ocr_lines(result)
        self.assertEqual(text.splitlines()[0], '左侧\t右侧')
        self.assertEqual(text.splitlines()[1], '第二行')

    def test_extract_text_from_image_uses_rapidocr(self):
        box = [[0, 0], [10, 0], [10, 10], [0, 10]]
        engine = mock.Mock(return_value=([[box, '识别文字', 0.9]], {}))
        with mock.patch('rapidocr_onnxruntime.RapidOCR', return_value=engine):
            text, notice = form_extract.extract_text_from_image('dummy.png')
        self.assertIn('识别文字', text)
        self.assertIsNone(notice)

    def _make_pdf(self, pages):
        import fitz
        import os
        import tempfile
        directory = tempfile.mkdtemp()
        path = os.path.join(directory, 'sample.pdf')
        self.addCleanup(lambda: (os.path.exists(path) and os.remove(path), os.rmdir(directory)))
        document = fitz.open()
        for _ in range(pages):
            document.new_page()
        document.save(path)
        document.close()
        return path

    def test_extract_text_from_pdf_prefers_text_layer(self):
        import fitz
        path = self._make_pdf(1)
        document = fitz.open(path)
        document[0].insert_text((72, 72), 'This is a sufficiently long text layer content for testing')
        document.saveIncr()
        document.close()
        with mock.patch('rapidocr_onnxruntime.RapidOCR') as constructor:
            text, notice = form_extract.extract_text_from_pdf(path)
        constructor.assert_not_called()
        self.assertIn('sufficiently long', text)
        self.assertIsNone(notice)

    def test_extract_text_from_pdf_ocr_for_scanned_page(self):
        path = self._make_pdf(1)
        box = [[0, 0], [10, 0], [10, 10], [0, 10]]
        engine = mock.Mock(return_value=([[box, '扫描页文字', 0.9]], {}))
        with mock.patch('rapidocr_onnxruntime.RapidOCR', return_value=engine):
            text, notice = form_extract.extract_text_from_pdf(path)
        self.assertIn('扫描页文字', text)
        self.assertIsNone(notice)
        self.assertEqual(engine.call_count, 1)

    def test_extract_text_from_pdf_limits_ocr_pages(self):
        path = self._make_pdf(21)
        engine = mock.Mock(return_value=([[['0', '0', '1', '1'], '文字', 0.9]], {}))
        with mock.patch('rapidocr_onnxruntime.RapidOCR', return_value=engine):
            text, notice = form_extract.extract_text_from_pdf(path)
        self.assertEqual(engine.call_count, form_extract.MAX_OCR_PAGES)
        self.assertIn('仅识别前 20 页', notice)
        self.assertIn('文字', text)


class FormExtractApiTests(TestCase):
    def setUp(self):
        self.role = Role.objects.create(name='一般用户', code='user')
        self.user = User.objects.create_user('extract_user', password='Test1234!')
        self.profile = UserProfile.objects.create(user=self.user, role=self.role)
        self.llm = AssistantConfig.objects.create(
            name='抽取助手', scope='personal', owner=self.user,
            assistant_type='llm', embed_mode='api', enabled=True,
            llm_api_base='https://api.example.com/v1/chat/completions',
            llm_api_key='secret', llm_model='test-model',
        )

    def test_resolve_default_llm_falls_back_to_first_enabled(self):
        request = mock.Mock(user=self.user)
        resolved = form_extract.resolve_default_llm(request)
        self.assertEqual(resolved.id, self.llm.id)

    def test_extract_endpoint_requires_login(self):
        response = self.client.post('/api/form/extract/', {'text': '材料'})
        self.assertIn(response.status_code, (302, 403))

    def test_extract_endpoint_returns_error_without_material(self):
        self.client.force_login(self.user)
        response = self.client.post('/api/form/extract/', {'text': '', 'fields': '[]', 'detail_fields': '[]'})
        self.assertEqual(response.status_code, 400)
