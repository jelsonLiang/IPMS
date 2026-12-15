from django.conf import settings


NAV_ITEMS = [
    ('dashboard', '数据看板', 'grid', 'overview'),
    ('products', '产品管理', 'cube', 'business'),
    ('suppliers', '供应商管理', 'building', 'business'),
    ('contracts', '合同管理', 'file', 'business'),
    ('production', '生产管理', 'gear', 'business'),
    ('inbound', '入库管理', 'download', 'business'),
    ('outbound', '出库管理', 'upload', 'business'),
    ('sales', '销售订单', 'cart', 'business'),
    ('inventory', '库存管理', 'box', 'business'),
    ('warehouses', '仓库档案', 'building', 'business'),
    ('assistants', '智能助手', 'spark', 'system'),
    ('users', '用户与权限', 'users', 'system'),
    ('audit', '操作日志', 'audit', 'system'),
]

NAV_GROUPS = [
    ('overview', '总览'),
    ('business', '业务'),
    ('system', '系统'),
]

UI_LANGUAGE_CHOICES = (
    ('zh-hans', '简体中文'),
    ('en', 'English'),
)
UI_LANGUAGE_LABELS = dict(UI_LANGUAGE_CHOICES)

LIST_COLUMNS = {
    'products': [
        ('id', '产品编号'), ('name', '产品名称'), ('product_model', '型号'),
        ('loading_batch', '上架批次'), ('price', '销售价格'), ('net_price', '销售净价'),
        ('unit', '单位'), ('is_on_the_shelf', '在架状态'),
    ],
    'suppliers': [
        ('bank_account', '银行收款账号'), ('name', '供应商名称'), ('opening_bank', '开户行'),
        ('address', '地址'), ('person', '联系人'), ('number', '联系电话'),
    ],
    'contracts': [
        ('id', '合同编号'), ('contract_name', '合同名称'), ('signing_day', '签订时间'),
        ('deadline', '到期时间'), ('scale', '标的规模'), ('rate', '中标费率'), ('is_active', '生效状态'),
    ],
    'warehouses': [
        ('id', '仓库ID'), ('name', '仓库名称'), ('address', '地址'),
        ('administrator', '仓库管理员'), ('number', '联系电话'),
    ],
    'production': [
        ('id', '生产订单编号'), ('contract_id', '合同编号'), ('supplier_bank_account', '供应商账号'),
        ('delivery_point', '交付地点'), ('sign_date', '签发时间'),
        ('agreement_delivery_time', '协定交付时间'), ('order_amount', '订单金额'),
    ],
    'inbound': [
        ('production_order_id', '生产订单编号'), ('warehouses_id', '仓库ID'),
        ('inbound_order_amount', '入库金额'), ('inbound_time', '入库时间'),
        ('consignee', '收货人'), ('reviewer', '复核人'),
    ],
    'outbound': [
        ('sale_order_id', '销售订单编号'), ('outbound_time', '出库时间'),
        ('outbound_order_amount', '出库金额'), ('outbound_order_revenue', '出库收入'),
        ('outbound_order_cost', '出库成本'), ('outbound_order_profit', '出库利润'),
    ],
    'sales': [
        ('id', '销售订单编号'), ('customer_id', '客户编号'), ('order_amount', '订单金额'),
        ('order_revenue', '订单收入'), ('sales_date', '下单时间'),
        ('invoice_date', '开票时间'), ('done_date', '完成时间'),
    ],
    'inventory': [
        ('product_id', '产品编号'), ('warehouses_id', '仓库ID'), ('inventory_amount', '库存数量'),
    ],
    'users': [
        ('username', '用户名'), ('name', '姓名'), ('role', '角色'), ('is_active', '状态'),
        ('idle_timeout_hours', '无操作登出时间'), ('date_joined', '创建时间'), ('last_login', '最后登录时间'),
    ],
    'audit': [
        ('created_at', '时间'), ('actor', '操作人'), ('role_snapshot', '角色'),
        ('action', '操作类型'), ('object_type', '业务对象'), ('object_id', '对象编号'),
        ('result', '操作结果'),
    ],
    'audit_system': [
        ('created_at', '时间'), ('actor', '操作人'), ('role_snapshot', '角色'),
        ('ip_address', 'IP号'), ('action', '操作类型'), ('result', '操作结果'),
    ],
}

ORM_SORT_FIELDS = {
    'users': {
        'username': 'username',
        'name': 'last_name',
        'role': 'profile__role__name',
        'is_active': 'is_active',
        'idle_timeout_hours': 'profile__idle_timeout_hours',
        'date_joined': 'date_joined',
        'last_login': 'last_login',
    },
    'audit': {
        'created_at': 'created_at',
        'actor': 'actor__username',
        'role_snapshot': 'role_snapshot',
        'action': 'action',
        'object_type': 'object_type',
        'object_id': 'object_id',
        'result': 'result',
    },
    'audit_system': {
        'created_at': 'created_at',
        'actor': 'actor__username',
        'role_snapshot': 'role_snapshot',
        'ip_address': 'ip_address',
        'action': 'action',
        'result': 'result',
    },
}


BUILTIN_ADMIN_USERNAME = 'admin'
USER_ROLE_LABELS = {
    'superadmin': '超级管理员',
    'admin': '管理员',
    'user': '一般用户',
}
ASSIGNABLE_USER_ROLE_CODES = {'super_admin', 'admin', 'user'}
ASSISTANT_SCOPE_LABELS = {
    'personal': '个人助手',
    'shared': '全局助手',
}
ASSISTANT_TYPE_LABELS = {
    'general': '通用',
    'sqlbot': 'SQLBot 智能问数',
    'maxkb_extract': 'MaxKB 文档提取',
    'maxkb_rag': 'MaxKB 知识问答',
}
ASSISTANT_EMBED_MODE_LABELS = {
    'link': 'URL 链接',
    'widget': '浮窗与侧边栏',
    'api': 'API 接入',
}
DEFAULT_SQLBOT_API_BASE_URL = getattr(settings, 'SQLBOT_API_BASE_URL', 'http://127.0.0.1:8000')
