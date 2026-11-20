from django.test import TestCase, Client

class CardsTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_cards_dashboard(self):
        res = self.client.get('/api/v1/cards/dashboard')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['success'])
        self.assertIn('total_units_in_production', data['data'])
        self.assertIn('first_pass_yield_pct', data['data'])
        self.assertIn('stages_status', data['data'])
        self.assertIn('inventory', data['data'])
        self.assertIn('available_units', data['data']['inventory'])
        self.assertIn('faulty', data['data'])
        self.assertIn('total_faulty_items', data['data']['faulty'])
        self.assertIn('procurement', data['data'])
        self.assertIn('open_purchase_orders', data['data']['procurement'])
        self.assertIn('build_categories', data['data'])
        self.assertIn('qa_metrics', data['data'])
        self.assertIn('devices_under_test', data['data']['qa_metrics'])
        self.assertIn('devices_pass_rates', data['data']['qa_metrics'])
        self.assertIn('packaging_and_release', data['data'])
        self.assertIn('packaged_devices_count', data['data']['packaging_and_release'])
        self.assertIn('released_devices_count', data['data']['packaging_and_release'])

    def test_cards_settings(self):
        res = self.client.get('/api/v1/cards/settings')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('auth_mode', data['data'])
        self.assertEqual(data['data']['auth_mode'], 'Local bcrypt database')

