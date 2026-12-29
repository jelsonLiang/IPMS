"""为业务新增弹框提供材料文本提取与表单字段结构化抽取服务。

支持图片（rapidocr 离线识别）、PDF（PyMuPDF 文本层 + 扫描页 rapidocr 离线识别）、Word（python-docx）以及直接粘贴的文字，
再调用用户默认大模型（或系统回退助手）把文本抽取为表单字段 JSON。
"""
import json
import logging
import os
import re
import tempfile
import unicodedata
from difflib import SequenceMatcher

from django.conf import settings
from django.core.exceptions import ValidationError

from assistant.services import _visible_assistants, llm_chat

from .query_utils import business_rows

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.pdf', '.doc', '.docx'}
MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_FILES = 5
MIN_TEXT_LAYER_CHARS = 20
MAX_OCR_PAGES = 20

LOOKUP_KINDS = {'products', 'customers'}
PRODUCT_EXTRA_KEYS = ('product_code', 'product_model', 'product_name')
CUSTOMER_PROFILE_KEYS = (
    'customer_name', 'customer_person', 'number',
    'address_province', 'address_city', 'address_district', 'address_details',
)
LOOKUP_QUERIES = {
    'products': 'SELECT id, name, product_model FROM product WHERE is_on_the_shelf=1',
    'customers': 'SELECT id, customer_name AS name FROM customer',
}
MATCH_SCORE_FLOOR = 60
PRODUCT_CODE_PATTERN = re.compile(r'商品编号\s*[:：]\s*[（(]?\s*([0-9A-Za-z\-]{3,})')


def validate_upload(uploaded):
    """校验单个上传文件的扩展名与大小。

    Args:
        uploaded (UploadedFile): Django 上传文件对象。

    Returns:
        str: 小写扩展名（含点）。

    Raises:
        ValidationError: 扩展名不允许或文件超过大小限制。
    """
    name = getattr(uploaded, 'name', '') or ''
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(f'不支持的文件类型：{ext or name}')
    if (getattr(uploaded, 'size', 0) or 0) > MAX_FILE_BYTES:
        raise ValidationError(f'文件超过大小限制：{name}')
    return ext


def _ocr_lines(result):
    """把 OCR 文本框按视觉行（先上后下、同行从左到右）重组为文本。

    截图类材料的表格列较多，OCR 引擎默认按检测顺序返回会导致同一列内容被拆散；
    按文本框坐标重排后能保持同一视觉行内各列的顺序，便于大模型理解字段关系。

    Args:
        result (list): RapidOCR 返回的识别结果列表，每项含文本框坐标与文字。

    Returns:
        str: 按视觉行重组后的多行文本。
    """
    items = []
    for item in result or []:
        if len(item) < 2:
            continue
        box = item[0]
        try:
            if (isinstance(box, (list, tuple)) and len(box) == 4
                    and all(not isinstance(value, (list, tuple)) for value in box)):
                coords = [float(value) for value in box]
                xs = coords[0::2]
                ys = coords[1::2]
            else:
                xs = [float(point[0]) for point in box]
                ys = [float(point[1]) for point in box]
        except (TypeError, ValueError, IndexError):
            continue
        items.append({
            'text': str(item[1]),
            'x': min(xs),
            'y': sum(ys) / len(ys),
            'h': max(ys) - min(ys),
        })
    if not items:
        return ''
    heights = sorted(item['h'] for item in items)
    median_height = heights[len(heights) // 2] or 1.0
    tolerance = max(6.0, median_height * 0.55)
    items.sort(key=lambda item: (item['y'], item['x']))
    lines = []
    for item in items:
        if lines and abs(item['y'] - lines[-1]['y']) <= tolerance:
            lines[-1]['items'].append(item)
            lines[-1]['y'] = sum(entry['y'] for entry in lines[-1]['items']) / len(lines[-1]['items'])
        else:
            lines.append({'y': item['y'], 'items': [item]})
    lines.sort(key=lambda line: line['y'])
    return '\n'.join(
        '\t'.join(entry['text'] for entry in sorted(line['items'], key=lambda entry: entry['x']))
        for line in lines
    )


def _ocr_pdf_page(page, engine):
    """把 PDF 单页渲染成临时 PNG 后用给定 OCR 引擎识别文字。"""
    import shutil
    import fitz
    directory = tempfile.mkdtemp()
    image_path = os.path.join(directory, 'page.png')
    try:
        page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(image_path)
        result, _ = engine(image_path)
        return _ocr_lines(result)
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def extract_text_from_pdf(path):
    """逐页提取 PDF 文字；文本层不足的页渲染为图片后离线 OCR。

    Returns:
        tuple: (合并后的文本, 页数超限或部分页失败时的提示，无提示则为 None)。
    """
    import fitz
    chunks = []
    notices = []
    ocr_count = 0
    skipped_count = 0
    failed_count = 0
    engine = None
    with fitz.open(path) as document:
        for page in document:
            text = page.get_text('text').strip()
            if len(text) >= MIN_TEXT_LAYER_CHARS:
                chunks.append(text)
                continue
            if ocr_count >= MAX_OCR_PAGES:
                skipped_count += 1
                continue
            if engine is None:
                from rapidocr_onnxruntime import RapidOCR
                engine = RapidOCR()
            ocr_count += 1
            try:
                ocr_text = _ocr_pdf_page(page, engine)
            except Exception:
                logger.exception('pdf page ocr failed')
                failed_count += 1
                continue
            if ocr_text:
                chunks.append(ocr_text)
    if skipped_count:
        notices.append(f'扫描页较多，仅识别前 {MAX_OCR_PAGES} 页')
    if failed_count:
        notices.append(f'{failed_count} 页扫描识别失败')
    return '\n\n'.join(chunks), ('；'.join(notices) if notices else None)


def extract_text_from_docx(path):
    """使用 python-docx 提取 Word（docx）文本。"""
    from docx import Document
    document = Document(path)
    chunks = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            chunks.append('\t'.join(cell.text for cell in row.cells))
    return '\n'.join(chunks), None


def extract_text_from_image(path):
    """使用 rapidocr-onnxruntime 离线识别图片文字，小尺寸截图先放大再按视觉行重组。"""
    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()
    target = path
    try:
        from PIL import Image
        import numpy as np
        with Image.open(path) as image:
            rgb = image.convert('RGB')
            if 0 < rgb.width < 1400:
                scale = min(3, max(2, (1400 + rgb.width - 1) // rgb.width))
                rgb = rgb.resize((rgb.width * scale, rgb.height * scale), Image.LANCZOS)
            target = np.array(rgb)[:, :, ::-1]
    except Exception:
        logger.debug('image upscale skipped, use original file', exc_info=True)
        target = path
    result, _ = engine(target)
    return _ocr_lines(result), None


def extract_uploaded_text(uploaded, ext=None):
    """提取单个上传文件的文字与提示，文件写入临时目录后删除。

    Returns:
        tuple: (文本, 提示信息或 None)。
    """
    ext = ext or validate_upload(uploaded)
    if ext == '.pdf':
        handler = extract_text_from_pdf
    elif ext == '.docx':
        handler = extract_text_from_docx
    elif ext in {'.doc'}:
        raise ValidationError('暂不支持旧版 .doc 格式，请另存为 .docx 后上传')
    else:
        handler = extract_text_from_image
    fd, path = tempfile.mkstemp(suffix=ext)
    try:
        with os.fdopen(fd, 'wb') as temp:
            for chunk in uploaded.chunks():
                temp.write(chunk)
        return handler(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def resolve_default_llm(request):
    """获取当前用户的默认大模型配置，未设置时回退到首个可见启用的 llm 助手。

    Args:
        request (HttpRequest): 当前请求，用于读取用户 profile 与可见范围。

    Returns:
        AssistantConfig | None: 可用于抽取调用的大模型助手配置。
    """
    try:
        profile = request.user.profile
    except Exception:
        profile = None
    default_config = getattr(profile, 'default_llm_assistant', None) if profile else None
    queryset = _visible_assistants(request).filter(assistant_type='llm', enabled=True)
    if default_config and queryset.filter(id=default_config.id, enabled=True).exists():
        return default_config
    return queryset.order_by('id').first()


def build_extract_prompt(raw_text, fields, detail_fields):
    """构造让大模型返回结构化 JSON 的提示词。

    Args:
        raw_text (str): 从材料中提取的原始文字。
        fields (list): 主表字段清单，每项含 name/label/type/options/required。
        detail_fields (list): 明细字段清单，结构同上。

    Returns:
        str: 发送给大模型的 prompt。
    """
    schema = {
        'main_fields': fields,
        'detail_fields': detail_fields,
    }
    lines = [
        '你是表单信息抽取助手。请从用户提供的材料中抽取信息，严格返回 JSON 对象，'
        '不要输出解释文字或 Markdown 代码块。',
        'JSON 结构：{"main": {字段名: 值}, "details": [{字段名: 值}]}。',
        '只输出 schema 中列出的字段；找不到的字段不要输出；值保持字符串形式，'
        '日期使用 YYYY-MM-DD，数字使用纯数字。',
        '材料可能是销售订单截图等表格类图片的 OCR 文本，同一视觉行内多列并排、单元格内容可能被折行拆开；'
        '请结合列标题（如“商品信息”“数量”“单价”“总价”“收货信息”）理解字段，'
        '并把同一单元格内被拆开的文字合并完整。',
        'kind 为 products 的字段是关联已有产品的字段，不要编造系统 id：'
        'product_code 填材料中“商品编号”后的完整编号（不要填“商户商品编号”），'
        'product_id 填完整的产品名称（合并被折行拆开的文字，可附带型号），'
        'product_model 填产品型号；product_amount 填“数量”列的数值，'
        '不要填单价、总价或订单金额；若“数量”列未识别出但材料同时有单价和总价，'
        '请用 总价÷单价 推算数量。同一单据里的多条产品明细必须逐条输出到 details 数组。',
        'kind 为 customers 的字段是关联已有客户的字段，不要编造系统 id，'
        '请从“收货信息”中的收货地址提取收货单位名称作为客户名称（去掉“市场营销部”等部门/科室后缀），'
        '不要把“商户商品编号”“商品编号”“订单编号”或收货人姓名当作客户名称。',
        '订单编号/销售订单编号填材料中“订单编号”后的值，下单时间填“下单时间”后的日期。',
    ]
    if any((item.get('kind') or '') == 'customers' for item in fields or []):
        lines.append(
            '若存在 kind 为 customers 的字段，请额外输出顶层 "customer" 对象，键包括：'
            'customer_name（客户名称，即收货单位/单位名称，去掉部门/科室后缀；取不到收货单位时才用收货人姓名）、'
            'customer_person（收货人/联系人姓名）、'
            'number（联系电话，必须合并被折行拆开的数字，输出完整号码，如 11 位手机号）、'
            'address_province（省）、address_city（市）、address_district（区/县）、'
            'address_details（去掉省市区前缀后的详细地址，可保留街道/镇、门牌号及单位名称）；'
            '找不到的键不要输出。省市区请尽量输出标准行政区划名称'
            '（如“广西壮族自治区”“河池市”“南丹县”）。'
        )
    lines += [
        f'字段 schema：\n{json.dumps(schema, ensure_ascii=False)}',
        f'材料内容：\n{raw_text}',
    ]
    return '\n'.join(lines) + '\n'


def parse_extract_response(content):
    """解析大模型返回的 JSON 抽取结果，清洗为 {"main": dict, "details": list}。

    Args:
        content (str): 大模型原始回答。

    Returns:
        dict: 规范化后的抽取结果，可包含 customer 对象。

    Raises:
        ValueError: 回答不是合法 JSON 或结构不符合要求。
    """
    text = (content or '').strip()
    if text.startswith('```'):
        text = text.strip('`')
        if text.lower().startswith('json'):
            text = text[4:].strip()
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError('大模型返回的抽取结果不是对象')
    main = payload.get('main', {})
    details = payload.get('details', [])
    customer = payload.get('customer', {})
    if not isinstance(main, dict):
        main = {}
    if not isinstance(details, list):
        details = []
    clean_main = {str(k): '' if v is None else str(v) for k, v in main.items()}
    clean_details = []
    for item in details:
        if isinstance(item, dict):
            clean_details.append({str(k): '' if v is None else str(v) for k, v in item.items()})
    result = {'main': clean_main, 'details': clean_details}
    if isinstance(customer, dict):
        clean_customer = {
            str(k): '' if v is None else str(v)
            for k, v in customer.items()
            if str(v or '').strip()
        }
        if clean_customer:
            result['customer'] = clean_customer
    return result


def _normalize_lookup_text(value):
    """归一化用于名称匹配的文本：全角转半角、小写并去除空白和常见标点。"""
    text = unicodedata.normalize('NFKC', str(value or '')).lower()
    return re.sub(r'[\s\-_/\\·,，。.;；:：()（）【】\[\]{}<>《》"\']+', '', text)


def _match_lookup_row(candidates, rows, code_keys=('id',), name_keys=('name',)):
    """在候选项中为已抽取文本匹配最相似的系统记录。

    Args:
        candidates (list[str]): 材料中抽取到的名称、编号或型号文本。
        rows (list[dict]): 系统记录列表。
        code_keys (tuple): 记录中的编号类字段。
        name_keys (tuple): 记录中的名称类字段。

    Returns:
        dict | None: 得分不低于阈值的最匹配记录，否则 None。
    """
    best_row = None
    best_score = 0
    for row in rows:
        codes = [_normalize_lookup_text(row.get(key)) for key in code_keys if row.get(key) not in (None, '')]
        names = [_normalize_lookup_text(row.get(key)) for key in name_keys if row.get(key) not in (None, '')]
        for candidate in candidates:
            norm = _normalize_lookup_text(candidate)
            if not norm:
                continue
            score = 0
            for target in codes:
                if not target:
                    continue
                if norm == target:
                    score = max(score, 100)
                elif len(target) >= 4 and target in norm:
                    score = max(score, 85)
            for target in names:
                if len(target) < 2:
                    continue
                if norm == target:
                    score = max(score, 95)
                elif len(target) >= 3 and target in norm:
                    score = max(score, 75)
                elif len(norm) >= 3 and norm in target:
                    score = max(score, 70)
                else:
                    ratio = SequenceMatcher(None, norm, target).ratio()
                    if ratio >= 0.75:
                        score = max(score, ratio * 80)
            if score > best_score:
                best_score = score
                best_row = row
    return best_row if best_score >= MATCH_SCORE_FLOOR else None


def _load_lookup_rows(kind, cache):
    """按关联类型读取可匹配的系统记录，查询失败时降级为空列表。"""
    if kind not in cache:
        try:
            cache[kind] = business_rows(LOOKUP_QUERIES[kind])
        except Exception:
            logger.exception('form extract lookup query failed: %s', kind)
            cache[kind] = []
    return cache[kind]


def _unique_candidates(values):
    """过滤空值并按文本去重，保留原始顺序。"""
    result = []
    seen = set()
    for value in values:
        text = str(value or '').strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _load_region_rows(key, cache, sql, params=None):
    """读取地区表中的行，失败时降级为空列表。"""
    if key not in cache:
        try:
            cache[key] = business_rows(sql, params)
        except Exception:
            logger.exception('form extract region query failed: %s', key)
            cache[key] = []
    return cache[key]


def _match_region_name(rows, value):
    """按名称匹配地区行，支持带/不带行政后缀（如 云南 -> 云南省）。"""
    norm = _normalize_lookup_text(value)
    if not norm:
        return None
    best_row = None
    best_score = 0
    for row in rows:
        target = _normalize_lookup_text(row.get('name'))
        if not target:
            continue
        if norm == target:
            score = 100
        elif len(norm) >= 2 and norm in target:
            score = 85
        elif len(target) >= 2 and target in norm:
            score = 80
        else:
            ratio = SequenceMatcher(None, norm, target).ratio()
            score = ratio * 80 if ratio >= 0.75 else 0
        if score > best_score:
            best_score = score
            best_row = row
    return best_row if best_score >= MATCH_SCORE_FLOOR else None


def resolve_customer_regions(profile, cache):
    """把客户资料中的省市区文本规范化匹配为地区库中的标准名称。

    省与市、市与区逐级按父级编号校验，任一级匹配失败或缺少父级时该级及下级留空。
    """
    resolved = {'address_province': '', 'address_city': '', 'address_district': ''}
    province_text = str(profile.get('address_province') or '').strip()
    city_text = str(profile.get('address_city') or '').strip()
    district_text = str(profile.get('address_district') or '').strip()
    if province_text:
        provinces = _load_region_rows(
            ('provinces',), cache, 'SELECT id, name FROM region WHERE level=1',
        )
        province_row = _match_region_name(provinces, province_text)
        if province_row:
            resolved['address_province'] = province_row['name']
            if city_text:
                cities = _load_region_rows(
                    ('cities', province_row['id']), cache,
                    'SELECT id, name FROM region WHERE level=2 AND pid=%s',
                    [province_row['id']],
                )
                city_row = _match_region_name(cities, city_text)
                if city_row:
                    resolved['address_city'] = city_row['name']
                    if district_text:
                        districts = _load_region_rows(
                            ('districts', city_row['id']), cache,
                            'SELECT id, name FROM region WHERE level=3 AND pid=%s',
                            [city_row['id']],
                        )
                        district_row = _match_region_name(districts, district_text)
                        if district_row:
                            resolved['address_district'] = district_row['name']
    profile.update(resolved)
    return profile


def _label_key(field_name):
    """返回与字段名对应的展示值键名，如 product_id -> product_name。"""
    return f"{field_name[:-3]}_name" if field_name.endswith('_id') else f'{field_name}_name'


def _extract_product_codes(raw_text):
    """从材料文本中提取“商品编号”后的编码，排除“商户商品编号”。"""
    text = raw_text or ''
    codes = []
    for match in PRODUCT_CODE_PATTERN.finditer(text):
        prefix = text[max(0, match.start() - 4):match.start()]
        if '商户' in prefix:
            continue
        code = match.group(1).strip()
        if code and code not in codes:
            codes.append(code)
    return codes


def resolve_lookup_fields(result, fields, detail_fields, raw_text=None):
    """把抽取出的名称文本匹配为系统记录 id，并记录未匹配提示。

    对 kind 为 products/customers 的字段，优先按编号精确匹配，其次按名称/型号归一化后的
    包含关系与相似度匹配；匹配失败时值置空、保留展示名称并写入 warnings。
    产品明细还支持从材料原文的“商品编号”兜底匹配，避免模型漏输出编号字段。

    Args:
        result (dict): parse_extract_response 的返回结果，原地修改。
        fields (list): 主表字段清单，可能包含 kind。
        detail_fields (list): 明细字段清单，可能包含 kind。
        raw_text (str, optional): 材料原始文本，用于提取商品编号兜底匹配。

    Returns:
        dict: 补充了 warnings 列表后的结果。
    """
    warnings = []
    cache = {}
    main = result.get('main') or {}
    details = result.get('details') or []
    customer = result.get('customer') if isinstance(result.get('customer'), dict) else {}
    for field in fields or []:
        kind = field.get('kind') or ''
        name = field.get('name') or ''
        if kind not in LOOKUP_KINDS or not name:
            continue
        label_key = _label_key(name)
        values = [main.get(name), main.get(label_key)]
        if kind == 'customers' and customer:
            values += [customer.get('customer_name'), customer.get(name), customer.get(label_key)]
        candidates = _unique_candidates(values)
        if not candidates:
            if name in main or label_key in main:
                main.pop(name, None)
                main.pop(label_key, None)
            continue
        matched = _match_lookup_row(candidates, _load_lookup_rows(kind, cache))
        if matched:
            main[name] = matched['id']
            main[label_key] = matched.get('name') or candidates[0]
            continue
        profile_name = str(customer.get('customer_name') or '').strip() if kind == 'customers' else ''
        display = profile_name or candidates[0]
        main[name] = ''
        main[label_key] = display
        if kind == 'customers':
            profile = {
                key: str(customer.get(key) or '').strip() for key in CUSTOMER_PROFILE_KEYS
            }
            profile['customer_name'] = display
            resolve_customer_regions(profile, cache)
            result['customer_profile'] = profile
            warnings.append(f'未匹配到客户：{display}，已填入新增客户区域，请核对后保存')
        else:
            warnings.append(f'未匹配到产品：{display}，请手动选择')
    unmatched_products = []
    for field in detail_fields or []:
        kind = field.get('kind') or ''
        name = field.get('name') or ''
        if kind not in LOOKUP_KINDS or not name:
            continue
        label_key = _label_key(name)
        keys = (name, label_key) + (PRODUCT_EXTRA_KEYS if kind == 'products' else ())
        for item in details:
            if not isinstance(item, dict) or not any(item.get(key) not in (None, '') for key in keys):
                continue
            candidates = _unique_candidates(item.get(key) for key in keys)
            matched = _match_lookup_row(candidates, _load_lookup_rows(kind, cache))
            if matched:
                item[name] = matched['id']
                item[label_key] = matched.get('name') or candidates[0]
                continue
            item[name] = ''
            item[label_key] = candidates[0]
            if kind == 'products':
                unmatched_products.append((item, name, label_key, candidates[0]))
            else:
                warnings.append(f'未匹配到客户：{candidates[0]}，请手动选择')
    if unmatched_products and raw_text:
        codes = _extract_product_codes(raw_text)
        if codes:
            rows = _load_lookup_rows('products', cache)
            by_id = {str(row.get('id')).strip(): row for row in rows if row.get('id') is not None}
            matched_rows = []
            for code in codes:
                row = by_id.get(code)
                if row and row not in matched_rows:
                    matched_rows.append(row)
            if matched_rows:
                if len(unmatched_products) == 1:
                    targets = matched_rows[:1]
                elif len(matched_rows) >= len(unmatched_products):
                    targets = matched_rows[:len(unmatched_products)]
                else:
                    targets = []
                if len(targets) == len(unmatched_products):
                    for (item, name, label_key, _display), row in zip(unmatched_products, targets):
                        item[name] = row['id']
                        item[label_key] = row.get('name') or str(row['id'])
                    unmatched_products = []
    for entry in unmatched_products:
        warnings.append(f'未匹配到产品：{entry[3]}，请手动选择')
    if warnings:
        result['warnings'] = list(dict.fromkeys(warnings))
    return result


def extract_form_values(request, raw_text, fields, detail_fields):
    """调用默认大模型把材料文本抽取为表单字段值。

    Args:
        request (HttpRequest): 当前请求。
        raw_text (str): 合并后的文字材料。
        fields (list): 主表字段清单。
        detail_fields (list): 明细字段清单。

    Returns:
        dict: {"main": dict, "details": list, "warnings": list}。

    Raises:
        ValueError: 未配置可用大模型、调用失败或结果解析失败。
    """
    config = resolve_default_llm(request)
    if not config:
        raise ValueError('未配置可用的默认大模型，请先在用户设置中选择')
    prompt = build_extract_prompt(raw_text, fields, detail_fields)
    content = llm_chat(config, prompt)
    result = parse_extract_response(content)
    return resolve_lookup_fields(result, fields, detail_fields, raw_text=raw_text)
