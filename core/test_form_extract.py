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

    def test_extract_uploaded_text_closes_temp_file_before_handler(self):
        upload = SimpleUploadedFile('sample.pdf', b'file-bytes', content_type='application/pdf')

        def handler(path):
            with open(path, 'rb') as handle:
                return handle.read().decode('ascii'), None

        with mock.patch('core.form_extract.extract_text_from_pdf', side_effect=handler):
            text, notice = form_extract.extract_uploaded_text(upload, '.pdf')
        self.assertEqual(text, 'file-bytes')
        self.assertIsNone(notice)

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
