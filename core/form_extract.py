"""为业务新增弹框提供材料文本提取与表单字段结构化抽取服务。

支持图片（rapidocr 离线识别）、PDF（PyMuPDF 文本层 + 扫描页 rapidocr 离线识别）、Word（python-docx）以及直接粘贴的文字，
再调用用户默认大模型（或系统回退助手）把文本抽取为表单字段 JSON。
"""
import json
import logging
import os
import tempfile

from django.conf import settings
from django.core.exceptions import ValidationError

from assistant.services import _visible_assistants, llm_chat

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.pdf', '.doc', '.docx'}
MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_FILES = 5
MIN_TEXT_LAYER_CHARS = 20
MAX_OCR_PAGES = 20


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


def _ocr_pdf_page(page, engine):
    """把 PDF 单页渲染成临时 PNG 后用给定 OCR 引擎识别文字。"""
    import shutil
    import fitz
    directory = tempfile.mkdtemp()
    image_path = os.path.join(directory, 'page.png')
    try:
        page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(image_path)
        result, _ = engine(image_path)
        if not result:
            return ''
        return '\n'.join(str(item[1]) for item in result if len(item) >= 2)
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
    """使用 rapidocr-onnxruntime 离线识别图片文字。"""
    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()
    result, _ = engine(path)
    if not result:
        return '', None
    return '\n'.join(str(item[1]) for item in result if len(item) >= 2), None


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
    return (
        '你是表单信息抽取助手。请从用户提供的材料中抽取信息，严格返回 JSON 对象，'
        '不要输出解释文字或 Markdown 代码块。\n'
        'JSON 结构：{"main": {字段名: 值}, "details": [{字段名: 值}]}。\n'
        '只输出 schema 中列出的字段；找不到的字段不要输出；值保持字符串形式，'
        '日期使用 YYYY-MM-DD，数字使用纯数字。\n'
        f'字段 schema：\n{json.dumps(schema, ensure_ascii=False)}\n'
        f'材料内容：\n{raw_text}\n'
    )


def parse_extract_response(content):
    """解析大模型返回的 JSON 抽取结果，清洗为 {"main": dict, "details": list}。

    Args:
        content (str): 大模型原始回答。

    Returns:
        dict: 规范化后的抽取结果。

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
    if not isinstance(main, dict):
        main = {}
    if not isinstance(details, list):
        details = []
    clean_main = {str(k): '' if v is None else str(v) for k, v in main.items()}
    clean_details = []
    for item in details:
        if isinstance(item, dict):
            clean_details.append({str(k): '' if v is None else str(v) for k, v in item.items()})
    return {'main': clean_main, 'details': clean_details}


def extract_form_values(request, raw_text, fields, detail_fields):
    """调用默认大模型把材料文本抽取为表单字段值。

    Args:
        request (HttpRequest): 当前请求。
        raw_text (str): 合并后的文字材料。
        fields (list): 主表字段清单。
        detail_fields (list): 明细字段清单。

    Returns:
        dict: {"main": dict, "details": list}。

    Raises:
        ValueError: 未配置可用大模型、调用失败或结果解析失败。
    """
    config = resolve_default_llm(request)
    if not config:
        raise ValueError('未配置可用的默认大模型，请先在用户设置中选择')
    prompt = build_extract_prompt(raw_text, fields, detail_fields)
    content = llm_chat(config, prompt)
    return parse_extract_response(content)
