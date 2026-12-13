from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from .models import Role, UserProfile
from .views import positive_decimal


class PlatformSmokeTests(TestCase):
    def test_guest_can_open_dashboard(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '经营数据看板')

    def test_login_page_is_available(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '创新产品管理平台')

    def test_business_page_requires_login(self):
        response = self.client.get(reverse('products'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_toggle_api_requires_login(self):
        response = self.client.post('/api/toggle/product/P001/', data='{"value":true}',
                                    content_type='application/json')
        self.assertEqual(response.status_code, 302)

    def test_dashboard_template_api_requires_login(self):
        response = self.client.get(reverse('dashboard-template'))
        self.assertEqual(response.status_code, 302)

    def test_api_dashboard_requires_login(self):
        response = self.client.get(reverse('api-dashboard'))
        self.assertEqual(response.status_code, 403)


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

    def test_admin_cannot_create_user(self):
        self.login('admin_test')
        response = self.client.post(
            '/api/users/create/',
            data='{"username":"x","password":"Test1234!","role":"user"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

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
