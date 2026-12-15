from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from accounts.models import AuditLog, UserProfile
from .constants import USER_ROLE_LABELS
from .services import _audit, _role_for_request, _ui_language, base_context



def entry(request):
    return redirect('dashboard')


@require_http_methods(['GET', 'POST'])
def login_view(request):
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
    """返回主机（服务器）当前时间，供前端时钟校准。"""
    now = timezone.now()
    return JsonResponse({
        'epoch_ms': int(now.timestamp() * 1000),
        'iso': now.isoformat(),
        'timezone': str(timezone.get_current_timezone()),
    })
