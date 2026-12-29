"""实现基于用户配置的空闲超时自动登出中间件，按请求路径判断是否刷新活动时间并按客户端类型返回超时响应。"""

import time
from urllib.parse import quote

from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

from accounts.models import UserProfile

IDLE_SESSION_KEY = 'idle_last_activity'
DEFAULT_IDLE_TIMEOUT_HOURS = 1
MAX_IDLE_TIMEOUT_HOURS = 720
ACTIVITY_EXEMPT_PREFIXES = ('/static/', '/media/')
ACTIVITY_EXEMPT_PATHS = {'/api/system/time/', '/favicon.ico'}


def idle_timeout_hours_for(user):
    """读取用户配置的空闲超时小时数，配置缺失或非法时回退默认值并限制在允许范围内。

    Args:
        user: 当前用户对象，可包含 profile.idle_timeout_hours。

    Returns:
        int: 限制在 1 至 720 之间的空闲超时小时数。
    """
    try:
        hours = int(user.profile.idle_timeout_hours)
    except (AttributeError, UserProfile.DoesNotExist, TypeError, ValueError):
        return DEFAULT_IDLE_TIMEOUT_HOURS
    return max(DEFAULT_IDLE_TIMEOUT_HOURS, min(hours, MAX_IDLE_TIMEOUT_HOURS))


class IdleTimeoutMiddleware:
    """Django 中间件，检测已登录用户的空闲时长，超过阈值后自动登出并返回超时响应；静态资源与系统时间接口等路径不刷新活动时间。"""
    def __init__(self, get_response):
        """初始化中间件并保存下游响应处理函数。

        Args:
            get_response: 下游视图的响应处理函数。
        """
        self.get_response = get_response

    def __call__(self, request):
        """检查已登录用户的空闲时长，超时则登出并返回超时响应，否则按路径规则刷新活动时间并继续处理请求。

        Args:
            request: 当前 HTTP 请求对象。

        Returns:
            HttpResponse: 超时响应或下游视图返回的响应。
        """
        user = getattr(request, 'user', None)
        # 只为已登录用户维护空闲状态；静态资源与心跳接口不刷新活动时间。
        if user is not None and user.is_authenticated:
            now = time.time()
            last = request.session.get(IDLE_SESSION_KEY)
            timeout_seconds = idle_timeout_hours_for(user) * 3600
            if last is not None:
                try:
                    idle_seconds = now - float(last)
                except (TypeError, ValueError):
                    idle_seconds = 0
                if idle_seconds > timeout_seconds:
                    # 先登出并重置时间戳，避免同一会话被重复判定为超时。
                    logout(request)
                    request.session[IDLE_SESSION_KEY] = now
                    return self._timeout_response(request)
            if self._tracks_activity(request):
                request.session[IDLE_SESSION_KEY] = now
        return self.get_response(request)

    @staticmethod
    def _tracks_activity(request):
        """判断当前请求路径是否应计入用户活动时间。

        Args:
            request: 当前 HTTP 请求对象。

        Returns:
            bool: 静态资源、favicon 与系统时间接口返回 False，其余路径返回 True。
        """
        path = request.path
        if path.startswith(ACTIVITY_EXEMPT_PREFIXES):
            return False
        return path not in ACTIVITY_EXEMPT_PATHS

    @staticmethod
    def _wants_json(request):
        """判断客户端是否期望 JSON 格式的响应。

        Args:
            request: 当前 HTTP 请求对象。

        Returns:
            bool: API 路径、Ajax 请求或 Accept 头包含 application/json 时返回 True。
        """
        if request.path.startswith('/api/'):
            return True
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return True
        return 'application/json' in request.headers.get('Accept', '')

    def _timeout_response(self, request):
        """根据请求类型生成登录超时响应，JSON 请求返回 401 响应，页面请求重定向到登录页。

        Args:
            request: 当前 HTTP 请求对象。

        Returns:
            HttpResponse: JsonResponse 或重定向到登录页的响应。
        """
        if self._wants_json(request):
            return JsonResponse({'detail': '登录已超时，请重新登录', 'code': 'idle_timeout'}, status=401)
        login_url = reverse('login')
        return redirect(f'{login_url}?next={quote(request.get_full_path())}')
