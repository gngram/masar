from django.urls import path
from backend.apps.procurement import views

urlpatterns = [
    path('procurement/orders', views.PurchaseOrderListView.as_view(), name='procurement_orders'),
    path('procurement/orders/<str:po_id>', views.PurchaseOrderDetailView.as_view(), name='procurement_order_detail'),
    path('procurement/orders/<str:po_id>/items', views.PurchaseOrderItemAddView.as_view(), name='procurement_order_add_item'),
    path('procurement/orders/<str:po_id>/status', views.PurchaseOrderStatusUpdateView.as_view(), name='procurement_order_update_status'),
    path('procurement/orders/<str:po_id>/receive', views.PurchaseOrderReceiveView.as_view(), name='procurement_order_receive'),
    path('procurement/suppliers', views.SupplierListView.as_view(), name='procurement_suppliers'),
    path('cards/procurement', views.ProcurementCardView.as_view(), name='cards_procurement'),
]
