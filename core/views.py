"""实现 core 应用的入口跳转、登录认证、主机时间查询与材料识别视图。"""

from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods
import json
import logging

from accounts.models import AuditLog, UserProfile
from .constants import USER_ROLE_LABELS
from .form_extract import (
    MAX_FILES, extract_form_values, extract_uploaded_text, validate_upload,
)
from .services import _audit, _json_body, _role_for_request, _ui_language, base_context

logger = logging.getLogger(__name__)


def entry(request):
    """将根路径请求重定向到数据看板。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        HttpResponseRedirect: 重定向到数据看板的响应。
    """
    return redirect('dashboard')


@require_http_methods(['GET', 'POST'])
def login_view(request):
    """处理登录页展示与表单登录，登录成功后写入审计日志并跳转看板。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        HttpResponse: 已登录时重定向到看板，否则返回登录页或登录成功后的重定向响应。
    """
    if request.user.is_authenticated:
        return redirect('dashboard')
    error = ''
    if request.method == 'POST':
        user = authenticate(
            request,
            username=request.POST.get('username', '').strip(),
            password=request.POST.get('password', ''),
        )
        if user:
            login(request, user)
            request.session['ui_language'] = _ui_language(request)
            _audit(request, 'login', 'auth', user.username, {},
                   category=AuditLog.CATEGORY_SYSTEM, action_label='登录')
            return redirect('dashboard')
        _audit(request, 'login_failed', 'auth', request.POST.get('username', '').strip(),
               {}, category=AuditLog.CATEGORY_SYSTEM, action_label='登录失败',
               result=AuditLog.RESULT_FAILURE, error='用户名或密码错误', actor=None)
        error = '用户名或密码错误'
    return render(request, 'core/login.html', {'error': error})


@require_http_methods(['GET'])
def api_host_time(request):
    """返回主机（服务器）当前时间，供前端时钟校准。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        JsonResponse: 包含 epoch_ms、iso 与 timezone 字段的主机时间响应。
    """
    now = timezone.now()
    return JsonResponse({
        'epoch_ms': int(now.timestamp() * 1000),
        'iso': now.isoformat(),
        'timezone': str(timezone.get_current_timezone()),
    })


@login_required
@require_POST
def api_form_extract(request):
    """识别上传材料与文字，调用默认大模型抽取业务新增表单字段。

    Args:
        request (HttpRequest): multipart 请求，含 text、fields、detail_fields 与 files。

    Returns:
        JsonResponse: main/details 抽取结果，或错误 detail。
    """
    try:
        raw_text = str(request.POST.get('text') or '').strip()
        fields = _parse_field_schema(request.POST.get('fields'))
        detail_fields = _parse_field_schema(request.POST.get('detail_fields'))
        uploads = list(request.FILES.getlist('files'))[:MAX_FILES]
        fragments = [raw_text] if raw_text else []
        notices = []
        for uploaded in uploads:
            text, notice = extract_uploaded_text(uploaded)
            if text:
                fragments.append(text)
            if notice:
                notices.append(notice)
        combined = '\n\n'.join(part for part in fragments if part).strip()
        if not combined:
            has_pdf = any((item.name or '').lower().endswith('.pdf') for item in uploads)
            detail = (
                '扫描型 PDF 未识别出文字，请更换更清晰的扫描件或手动粘贴文字'
                if has_pdf else '请输入文字或上传包含文字的附件'
            )
            return JsonResponse({'detail': detail}, status=400)
        result = extract_form_values(request, combined, fields, detail_fields)
        if notices:
            result['notice'] = '；'.join(dict.fromkeys(notices))
    except ValidationError as exc:
        return JsonResponse({'detail': '；'.join(exc.messages)}, status=400)
    except (ValueError, TypeError) as exc:
        return JsonResponse({'detail': str(exc)}, status=502)
    except Exception as exc:
        logger.exception('form extract failed')
        return JsonResponse({'detail': f'识别失败：{exc}'}, status=500)
    _audit(request, 'form_extract', 'assistant', '', {
        'files': len(uploads), 'fields': len(fields), 'details': len(detail_fields),
    }, category=AuditLog.CATEGORY_SYSTEM, action_label='材料识别填充')
    return JsonResponse(result)


def _parse_field_schema(raw):
    """解析前端传来的字段清单 JSON，过滤为允许的字段属性。"""
    try:
        items = json.loads(raw or '[]')
    except (TypeError, ValueError):
        items = []
    result = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or '').strip()
        if not name:
            continue
        result.append({
            'name': name,
            'label': str(item.get('label') or name),
            'type': str(item.get('type') or 'text'),
            'options': item.get('options') if isinstance(item.get('options'), list) else [],
            'required': bool(item.get('required')),
            'kind': str(item.get('kind') or ''),
        })
    return result
