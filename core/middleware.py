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
    try:
        hours = int(user.profile.idle_timeout_hours)
    except (AttributeError, UserProfile.DoesNotExist, TypeError, ValueError):
        return DEFAULT_IDLE_TIMEOUT_HOURS
    return max(DEFAULT_IDLE_TIMEOUT_HOURS, min(hours, MAX_IDLE_TIMEOUT_HOURS))


class IdleTimeoutMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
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
                    logout(request)
                    request.session[IDLE_SESSION_KEY] = now
                    return self._timeout_response(request)
            if self._tracks_activity(request):
                request.session[IDLE_SESSION_KEY] = now
        return self.get_response(request)

    @staticmethod
    def _tracks_activity(request):
        path = request.path
        if path.startswith(ACTIVITY_EXEMPT_PREFIXES):
            return False
        return path not in ACTIVITY_EXEMPT_PATHS

    @staticmethod
    def _wants_json(request):
        if request.path.startswith('/api/'):
            return True
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return True
        return 'application/json' in request.headers.get('Accept', '')

    def _timeout_response(self, request):
        if self._wants_json(request):
            return JsonResponse({'detail': '登录已超时，请重新登录', 'code': 'idle_timeout'}, status=401)
        login_url = reverse('login')
        return redirect(f'{login_url}?next={quote(request.get_full_path())}')
