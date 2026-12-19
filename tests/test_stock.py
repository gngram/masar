from django.test import TestCase, Client
from backend.apps.stock.models import StockItem

class StockTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.item = StockItem.objects.create(
            item_code="DET-SNSPD-01",
            name="Single Photon Detector",
            category="Optical",
            quantity_on_hand=8.0,
            reorder_point=4.0,
            status="AVAILABLE"
        )

    def test_list_stock_items(self):
        res = self.client.get('/api/v1/stock/items')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['success'])
        self.assertEqual(len(data['data']), 1)

    def test_update_item_field(self):
        res = self.client.patch(f'/api/v1/stock/items/{self.item.id}/field', {
            'field': 'quantity_on_hand',
            'value': 12.0
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 12.0)

    def test_stock_card(self):
        res = self.client.get('/api/v1/cards/stock')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['data']['total_skus'], 1)
        self.assertEqual(data['data']['total_items_in_stock'], 8)

    def test_stock_tracking_audit_log_on_create_and_adjust(self):
        from backend.apps.stock.models import StockTracking

        res_create = self.client.post('/api/v1/stock/items', {
            'item_code': 'OPT-PATCH-99',
            'name': 'PM Fiber Patch Cord',
            'quantity_on_hand': 10.0,
        }, content_type='application/json')
        self.assertEqual(res_create.status_code, 201)
        item_id = res_create.json()['data']['id']

        res_adj = self.client.patch(f'/api/v1/stock/items/{item_id}/field', {
            'field': 'quantity_on_hand',
            'value': 15.0,
        }, content_type='application/json')
        self.assertEqual(res_adj.status_code, 200)

        logs = list(StockTracking.objects.filter(stock_item_id=item_id).order_by('timestamp'))
        self.assertEqual(len(logs), 2)
        self.assertEqual(logs[0].change_type, 'INITIAL_RECEIPT')
        self.assertEqual(logs[0].quantity_delta, 10.0)
        self.assertEqual(logs[1].change_type, 'ADJUST')
        self.assertEqual(logs[1].quantity_delta, 5.0)
