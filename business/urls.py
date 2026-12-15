from django.urls import path

from . import views

urlpatterns = [
    path('products/', views.products, name='products'),
    path('suppliers/', views.suppliers, name='suppliers'),
    path('contracts/', views.contracts, name='contracts'),
    path('production/', views.production, name='production'),
    path('inbound/', views.inbound, name='inbound'),
    path('outbound/', views.outbound, name='outbound'),
    path('sales/', views.sales, name='sales'),
    path('inventory/', views.inventory, name='inventory'),
    path('warehouses/', views.warehouses, name='warehouses'),
    path('api/products/', views.api_products, name='api-products'),
    path('api/toggle/product/<str:product_id>/', views.toggle_product, name='toggle-product'),
    path('api/toggle/contract/<str:contract_id>/', views.toggle_contract, name='toggle-contract'),
    path('api/options/', views.api_options, name='api-options'),
    path('api/list-columns/', views.api_list_columns, name='api-list-columns'),
    path('api/options/products/', views.api_product_options, name='api-product-options'),
    path('api/options/suppliers/', views.api_supplier_options, name='api-supplier-options'),
    path('api/contracts/<str:contract_id>/details/', views.api_contract_details, name='api-contract-details'),
    path('api/contracts/save/', views.save_contract, name='save-contract'),
    path('api/business/delete/', views.delete_business_rows, name='delete-business-rows'),
    path('api/records/save/', views.api_record_save, name='api-record-save'),
    path('api/records/delete/', views.api_record_delete, name='api-record-delete'),
    path('api/records/<str:kind>/<str:record_id>/', views.api_record_detail, name='api-record-detail'),
    path('api/inventory/detail/<str:product_id>/', views.api_inventory_detail, name='api-inventory-detail'),
    path('api/production/create/', views.create_production, name='create-production'),
    path('api/inbound/create/', views.create_inbound, name='create-inbound'),
    path('api/sales/create/', views.create_sales, name='create-sales'),
    path('api/outbound/create/', views.create_outbound, name='create-outbound'),
    path('api/master/create/', views.create_master, name='create-master'),
]
