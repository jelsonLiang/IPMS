"""集中定义业务模块的删除配置、角色权限、引用检查、记录表与字段配置、明细配置、记录标签和编辑角色。还提供列表分页选项与固定列配置，供视图层统一使用。"""

PRODUCT_UNITS = ('套', '个', '件', '台', '只', '支', '本', '米', '公斤', '箱', '组', '批', '项', '份', '平方米', '桶')

DELETE_KIND_CONFIG = {
    'products': {'table': 'product', 'key': 'id', 'label': '产品'},
    'suppliers': {'table': 'supplier', 'key': 'bank_account', 'label': '供应商'},
    'contracts': {
        'table': 'contract', 'key': 'id', 'label': '合同',
        'cascades': [
            ('relationship_supply', 'contract_id'),
            ('relationship_contract_constraint', 'contract_id'),
            ('inventory_details', 'contract_id'),
        ],
    },
    'production': {'table': 'relationship_production', 'key': 'id', 'label': '生产订单'},
    'inbound': {'table': 'relationship_inbound', 'key': 'production_order_id', 'label': '入库单'},
    'outbound': {'table': 'relationship_outbound', 'key': 'sale_order_id', 'label': '出库单'},
    'customers': {'table': 'customer', 'key': 'id', 'label': '客户'},
    'sales': {'table': 'relationship_sales', 'key': 'id', 'label': '销售订单'},
    'warehouses': {'table': 'warehouses', 'key': 'id', 'label': '仓库'},
}

DELETE_KIND_ROLES = {
    'production': ('user', 'admin', 'super_admin'),
    'inbound': ('user', 'admin', 'super_admin'),
    'outbound': ('user', 'admin', 'super_admin'),
    'customers': ('user', 'admin', 'super_admin'),
    'sales': ('user', 'admin', 'super_admin'),
    'products': ('admin', 'super_admin'),
    'suppliers': ('admin', 'super_admin'),
    'contracts': ('admin', 'super_admin'),
    'warehouses': ('admin', 'super_admin'),
}

DELETE_REFERENCE_CHECKS = {
    'products': [
        ('relationship_contract_constraint', 'product_id', '合同约束明细'),
        ('production_details', 'product_id', '生产明细'),
        ('inbound_details', 'product_id', '入库明细'),
        ('outbound_details', 'product_id', '出库明细'),
        ('sales_order_details', 'product_id', '销售明细'),
        ('relationship_inventory', 'product_id', '库存记录'),
    ],
    'suppliers': [
        ('relationship_supply', 'supplier_bank_account', '供应关系明细'),
        ('relationship_production', 'supplier_bank_account', '生产订单'),
    ],
    'contracts': [
        ('relationship_production', 'contract_id', '生产订单'),
        ('outbound_details', 'contract_id', '出库明细'),
    ],
    'production': [
        ('production_details', 'production_order_id', '生产明细'),
        ('relationship_inbound', 'production_order_id', '入库单'),
        ('inbound_details', 'production_order_id', '入库明细'),
    ],
    'inbound': [
        ('inbound_details', 'production_order_id', '入库明细'),
    ],
    'outbound': [
        ('outbound_details', 'sale_order_id', '出库明细'),
    ],
    'customers': [
        ('relationship_sales', 'customer_id', '销售订单'),
    ],
    'sales': [
        ('sales_order_details', 'sales_id', '销售明细'),
        ('relationship_outbound', 'sale_order_id', '出库单'),
        ('outbound_details', 'sale_order_id', '出库明细'),
    ],
    'warehouses': [
        ('relationship_inbound', 'warehouses_id', '入库单'),
        ('outbound_details', 'warehouses_id', '出库明细'),
        ('relationship_inventory', 'warehouses_id', '库存记录'),
    ],
}

RECORD_TABLE_CONFIG = {
    'products': {'table': 'product', 'keys': ('id',)},
    'suppliers': {'table': 'supplier', 'keys': ('bank_account',)},
    'contracts': {'table': 'contract', 'keys': ('id',)},
    'warehouses': {'table': 'warehouses', 'keys': ('id',)},
    'production': {'table': 'relationship_production', 'keys': ('id',)},
    'inbound': {'table': 'relationship_inbound', 'keys': ('production_order_id',)},
    'outbound': {'table': 'relationship_outbound', 'keys': ('sale_order_id',)},
    'customers': {'table': 'customer', 'keys': ('id',)},
    'sales': {'table': 'relationship_sales', 'keys': ('id',)},
    'inventory': {'table': 'relationship_inventory', 'keys': ('product_id', 'warehouses_id')},
}

RECORD_FIELDS = {
    'products': ('id', 'name', 'product_model', 'loading_batch', 'price', 'net_price', 'unit',
                 'is_on_the_shelf', 'description', 'is_self_developed'),
    'suppliers': ('bank_account', 'opening_bank', 'name', 'address', 'person', 'number'),
    'contracts': ('id', 'contract_name', 'signing_day', 'deadline', 'scale', 'rate',
                  'contract_batch', 'is_active'),
    'warehouses': ('id', 'name', 'address', 'administrator', 'number'),
    'production': ('id', 'contract_id', 'supplier_bank_account', 'delivery_point', 'sign_date',
                   'agreement_delivery_time', 'order_amount', 'consignor', 'reviewer', 'consignee'),
    'inbound': ('production_order_id', 'warehouses_id', 'inbound_time', 'inbound_order_amount',
                'delivery_person', 'delivery_person_number', 'consignee', 'reviewer'),
    'outbound': ('sale_order_id', 'outbound_time', 'outbound_order_amount', 'outbound_order_revenue',
                 'outbound_order_cost', 'outbound_order_profit', 'consignee', 'consignee_number',
                 'consigner', 'reviewer'),
    'customers': ('customer_name', 'address_province', 'address_city', 'address_district',
                  'address_details', 'customer_person', 'number'),
    'sales': ('id', 'customer_id', 'order_amount', 'order_revenue', 'sales_date', 'invoice_date',
              'done_date'),
    'inventory': ('product_id', 'warehouses_id', 'inventory_amount'),
}

RECORD_DETAIL_CONFIG = {
    'production': {
        'table': 'production_details', 'key': 'production_order_id', 'amount_field': 'amount',
        'select': 'SELECT d.product_id, p.name AS product_name, d.amount FROM production_details d '
                  'LEFT JOIN product p ON p.id=d.product_id',
    },
    'inbound': {
        'table': 'inbound_details', 'key': 'production_order_id', 'amount_field': 'inbound_num',
        'select': 'SELECT d.product_id, p.name AS product_name, d.inbound_num FROM inbound_details d '
                  'LEFT JOIN product p ON p.id=d.product_id',
    },
    'sales': {
        'table': 'sales_order_details', 'key': 'sales_id', 'amount_field': 'product_amount',
        'select': 'SELECT d.product_id, p.name AS product_name, d.product_amount FROM sales_order_details d '
                  'LEFT JOIN product p ON p.id=d.product_id',
    },
    'outbound': {
        'table': 'outbound_details', 'key': 'sale_order_id', 'amount_field': 'outbound_num',
        'select': 'SELECT d.contract_id, c.contract_name, d.product_id, p.name AS product_name, '
                  'd.warehouses_id, w.name AS warehouse_name, d.outbound_num FROM outbound_details d '
                  'LEFT JOIN contract c ON c.id=d.contract_id LEFT JOIN product p ON p.id=d.product_id '
                  'LEFT JOIN warehouses w ON w.id=d.warehouses_id',
    },
}

RECORD_LABELS = {
    'products': '产品', 'suppliers': '供应商', 'contracts': '合同', 'warehouses': '仓库',
    'production': '生产订单', 'inbound': '入库单', 'outbound': '出库单', 'customers': '客户',
    'sales': '销售订单', 'inventory': '库存记录', 'users': '平台用户',
}

RECORD_EDIT_ROLES = {
    'products': ('admin', 'super_admin'), 'suppliers': ('admin', 'super_admin'),
    'contracts': ('admin', 'super_admin'), 'warehouses': ('admin', 'super_admin'),
    'production': ('user', 'admin', 'super_admin'), 'inbound': ('user', 'admin', 'super_admin'),
    'outbound': ('user', 'admin', 'super_admin'), 'sales': ('user', 'admin', 'super_admin'),
    'customers': ('user', 'admin', 'super_admin'),
    'inventory': ('user', 'admin', 'super_admin'), 'users': ('super_admin',),
}

PAGE_SIZE_CHOICES = (15, 30, 50)
FIXED_COLUMNS = {
    'products': ('is_on_the_shelf',),
    'contracts': ('is_active',),
}
HIDDEN_MENU_COLUMNS = {
    'products': ('is_on_the_shelf',),
}
