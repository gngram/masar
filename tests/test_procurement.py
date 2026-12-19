from django.test import TestCase, Client
from backend.apps.procurement.models import PurchaseOrder
from backend.apps.identity.models import ProductionUnit, StageFinishedProduct

class ProcurementTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.pu = ProductionUnit.objects.create(
            code="PU_TEST",
            name="Test Production Line",
            description="Testing"
        )

    def test_create_purchase_order(self):
        payload = {
            "po_number": "PO-TEST-001",
            "supplier_name": "Thorlabs Optical",
            "status": "ORDERED",
            "items": [
                {
                    "item_code": "COMP-OPT-001",
                    "name": "1550nm Laser Diode",
                    "quantity": 10,
                    "unit": "pcs",
                    "unit_price": 50.0
                }
            ]
        }
        res = self.client.post('/api/v1/procurement/orders', data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 201)
        data = res.json()['data']
        self.assertEqual(data['po_number'], 'PO-TEST-001')
        self.assertEqual(data['supplier_name'], 'Thorlabs Optical')
        self.assertEqual(data['total_ordered_qty'], 10.0)
        self.assertEqual(data['total_received_qty'], 0.0)
        self.assertEqual(data['fulfillment_percentage'], 0.0)

    def test_receive_purchase_order_partial_and_faulty(self):
        po = PurchaseOrder.objects.create(
            po_number="PO-TEST-002",
            supplier_name="Hamamatsu Photonics",
            status="ORDERED",
            items=[
                {
                    "item_code": "DET-001",
                    "name": "Single Photon Detector",
                    "quantity": 5,
                    "received_quantity": 0,
                    "unit": "pcs"
                }
            ]
        )

        receive_payload = {
            "pu_id": str(self.pu.id),
            "operator": "Receiving Tech",
            "received_items": [
                {
                    "item_code": "DET-001",
                    "name": "Single Photon Detector",
                    "received_qty": 3,
                    "faulty_qty": 1,
                    "defect_reason": "Broken SMA connector",
                    "storage_location": "Inbound Rack B"
                }
            ]
        }

        res = self.client.post(f'/api/v1/procurement/orders/{po.id}/receive', data=receive_payload, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']
        self.assertEqual(data['status'], 'Partially Received')
        self.assertEqual(data['total_received_qty'], 3.0)
        self.assertEqual(data['fulfillment_percentage'], 60.0)

        # Check conforming products created (expanded to 2 individual traceable units)
        conforming_units = StageFinishedProduct.objects.filter(production_unit=self.pu, stage_key='RECEIVE', product_code='DET-001', inspection_status='PENDING')
        self.assertEqual(conforming_units.count(), 2)
        for conf in conforming_units:
            self.assertEqual(conf.immutable_fields['quantity'], 1.0)
            self.assertEqual(conf.immutable_fields['po_number'], 'PO-TEST-002')
            self.assertTrue(conf.serial_number.startswith('SN-DET-001-'))

        # Check faulty product created (1 individual quarantined unit)
        faulty = StageFinishedProduct.objects.filter(production_unit=self.pu, stage_key='RECEIVE', product_code='DET-001', inspection_status='FAULTY').first()
        self.assertIsNotNone(faulty)
        self.assertEqual(faulty.immutable_fields['quantity'], 1.0)
        self.assertTrue(faulty.serial_number.startswith('FAULTY-DET-001-'))
        self.assertIn("Broken SMA connector", faulty.defect_reason)

    def test_receive_purchase_order_full_completion(self):
        po = PurchaseOrder.objects.create(
            po_number="PO-TEST-003",
            supplier_name="Fiber Optic Lab",
            status="Submitted",
            items=[
                {
                    "item_code": "FIBER-01",
                    "name": "Single Mode Patch Cord",
                    "quantity": 4,
                    "received_quantity": 0,
                    "unit": "pcs"
                }
            ]
        )

        receive_payload = {
            "pu_id": str(self.pu.id),
            "operator": "Cleanroom Staff",
            "received_items": [
                {
                    "item_code": "FIBER-01",
                    "name": "Single Mode Patch Cord",
                    "received_qty": 4,
                    "faulty_qty": 0
                }
            ]
        }

        res = self.client.post(f'/api/v1/procurement/orders/{po.po_number}/receive', data=receive_payload, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']
        self.assertEqual(data['status'], 'Received')
        self.assertEqual(data['fulfillment_percentage'], 100.0)

    def test_create_order_defaults_to_opened(self):
        payload = {
            "po_number": "PO-TEST-OPENED-1",
            "supplier_name": "Thorlabs"
        }
        res = self.client.post('/api/v1/procurement/orders', data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 201)
        data = res.json()['data']
        self.assertEqual(data['status'], 'Opened')
        self.assertEqual(data['items'], [])

    def test_add_items_to_opened_order(self):
        po = PurchaseOrder.objects.create(
            po_number="PO-TEST-ADD-1",
            supplier_name="Hamamatsu",
            status="Opened",
            items=[]
        )
        item_payload = {
            "item_code": "COMP-LENS-01",
            "name": "Collimating Lens",
            "quantity": 5,
            "unit": "pcs",
            "unit_price": 25.0
        }
        res = self.client.post(f'/api/v1/procurement/orders/{po.id}/items', data=item_payload, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']
        self.assertEqual(len(data['items']), 1)
        self.assertEqual(data['items'][0]['item_code'], 'COMP-LENS-01')
        self.assertEqual(data['items'][0]['quantity'], 5)
        self.assertEqual(data['total_ordered_qty'], 5.0)

    def test_reject_adding_items_to_non_opened_order(self):
        po = PurchaseOrder.objects.create(
            po_number="PO-TEST-SUBMITTED-1",
            supplier_name="Hamamatsu",
            status="Submitted",
            items=[{"item_code": "COMP-1", "quantity": 1}]
        )
        item_payload = {
            "item_code": "COMP-LENS-02",
            "name": "Achromatic Doublet",
            "quantity": 2
        }
        res = self.client.post(f'/api/v1/procurement/orders/{po.id}/items', data=item_payload, content_type='application/json')
        self.assertEqual(res.status_code, 400)
        self.assertIn("Items can only be added to a purchase order in 'Opened' state", res.json()['error'])

    def test_update_order_status(self):
        po = PurchaseOrder.objects.create(
            po_number="PO-TEST-STATUS-1",
            supplier_name="Laser Components",
            status="Opened",
            items=[{"item_code": "COMP-1", "name": "Diode", "quantity": 2}]
        )
        # Transition to Submitted
        res = self.client.post(f'/api/v1/procurement/orders/{po.id}/status', data={"status": "Submitted"}, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['data']['status'], 'Submitted')

        # Transition to Closed
        res2 = self.client.post(f'/api/v1/procurement/orders/{po.id}/status', data={"status": "Closed"}, content_type='application/json')
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()['data']['status'], 'Closed')

    def test_reject_submitting_empty_order(self):
        po = PurchaseOrder.objects.create(
            po_number="PO-TEST-EMPTY-1",
            supplier_name="Laser Components",
            status="Opened",
            items=[]
        )
        res = self.client.post(f'/api/v1/procurement/orders/{po.id}/status', data={"status": "Submitted"}, content_type='application/json')
        self.assertEqual(res.status_code, 400)
        self.assertIn("Cannot submit an empty purchase order", res.json()['error'])

    def test_get_order_by_po_number_and_procurement_card_kpis(self):
        PurchaseOrder.objects.create(
            po_number="PO-LOOKUP-101",
            supplier_name="Thorlabs",
            status="Submitted",
            total_amount=1500.0,
            items=[{"item_code": "LSR-1", "name": "Laser", "quantity": 1, "unit_price": 1500.0}],
        )
        PurchaseOrder.objects.create(
            po_number="PO-LOOKUP-102",
            supplier_name="Hamamatsu",
            status="Received",
            total_amount=2500.0,
            items=[{"item_code": "DET-1", "name": "Detector", "quantity": 1, "unit_price": 2500.0}],
        )
        # Lookup by non-UUID po_number must return 200 (not raise ValidationError)
        res_get = self.client.get('/api/v1/procurement/orders/PO-LOOKUP-101')
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.json()['data']['po_number'], 'PO-LOOKUP-101')

        # Procurement card KPIs match title-case PurchaseOrderStatus values
        res_card = self.client.get('/api/v1/cards/procurement')
        self.assertEqual(res_card.status_code, 200)
        card = res_card.json()['data']
        self.assertEqual(card['open_orders_count'], 1)
        self.assertEqual(card['pending_delivery_count'], 1)
        self.assertEqual(card['monthly_spend_usd'], 4000.0)
