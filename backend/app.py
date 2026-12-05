#!/usr/bin/env python3
"""Small stateful API for MIREA Wrapped. Secrets live only in process memory."""
import http.cookiejar
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from wrapped import LOGIN_URL, UA, kc_context, parse

PORT = int(os.environ.get('PORT', '8080'))
BIND_HOST = os.environ.get('BIND_HOST', '127.0.0.1')
ORIGINS = {x.strip() for x in os.environ.get('ALLOWED_ORIGINS', 'http://localhost:4173,http://127.0.0.1:4173').split(',') if x.strip()}
FLOW_TTL, AUTH_TTL = 10 * 60, 15 * 60
LOCK = threading.Lock()
FLOWS, AUTHS, STARTS = {}, {}, {}


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message); self.status = status


class PulseFlow:
    def __init__(self, username, password):
        self.username, self.password = username, password
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [('User-Agent', UA), ('Accept-Language', 'ru,en;q=0.8')]
        self.url = self.page = ''
        self.sent_password = self.sent_code = self.restarts = 0
        self.created = time.time()
        self._open(LOGIN_URL)

    def _open(self, request):
        target = request.full_url if isinstance(request, urllib.request.Request) else str(request)
        host = urllib.parse.urlsplit(target).hostname or 'unknown'
        last_error = None
        for attempt in range(2):
            started = time.time()
            try:
                response = self.opener.open(request, timeout=18)
                self.url, self.page = response.geturl(), response.read().decode('utf-8', 'replace')
                print(f'SSO ok host={host} attempt={attempt + 1} elapsed={time.time() - started:.2f}', flush=True)
                return
            except Exception as exc:
                last_error = exc
                print(f'SSO fail host={host} attempt={attempt + 1} type={type(exc).__name__} elapsed={time.time() - started:.2f}', flush=True)
        raise ApiError('Не удалось подключиться к SSO МИРЭА. Попробуй ещё раз.', 502) from last_error

    def cookie(self):
        return next((c.value for c in self.jar if c.name == 'Pulse.Auth.Cookie'), None)

    def advance(self, code=None):
        for _ in range(30):
            if self.cookie():
                self.password = ''; return {'done': True, 'cookie': self.cookie()}
            context = kc_context(self.page)
            action, data = None, []
            # The final callback form takes precedence over incidental kcContext
            # strings in Keycloak's bundled scripts.
            forms = parse(self.page).forms
            callback = next((f for f in forms if urllib.parse.urlsplit(urllib.parse.urljoin(self.url, f['action'])).hostname == 'pulse.mirea.ru'), None)
            if callback:
                action = urllib.parse.urljoin(self.url, callback['action'])
                data = [(name, value) for name, value, _, _ in callback['inputs'] if name]
            elif context and context['action']:
                page_id = context['page'].lower(); message = context['msg'] or ''
                expired = any(x in message.lower() for x in ('начните снова', 'истек', 'истёк', 'timed out', 'expired'))
                if expired and self.restarts < 1:
                    self.restarts += 1; self.sent_password = self.sent_code = 0; self._open(LOGIN_URL); continue
                execution = urllib.parse.parse_qs(urllib.parse.urlsplit(self.url).query).get('execution', [''])[0]
                if page_id.startswith('max') or execution == 'max-account-config':
                    action, data = context['action'], [('skip', 'skip')]
                elif any(x in page_id for x in ('code', 'otp', 'email')) or 'код' in message.lower():
                    if code is None:
                        hint = 'Код не подошёл. Проверь его и попробуй снова.' if context['msgtype'] == 'error' and self.sent_code else (message or 'Код отправлен на личную почту из ЛКС.')
                        return {'done': False, 'message': hint}
                    if self.sent_code >= 3: raise ApiError('Код трижды не подошёл. Начни вход заново.')
                    field = 'otp' if 'otp' in page_id else 'emailCode'
                    action, data = context['action'], [(field, code)]
                    self.sent_code += 1; code = None
                elif 'login' in page_id or 'username' in context['raw']:
                    if self.sent_password:
                        raise ApiError('Логин или пароль не подошли.')
                    action, data = context['action'], [('username', self.username), ('password', self.password), ('rememberMe', 'on'), ('credentialId', '')]
                    self.sent_password = 1
            if not action:
                forms = parse(self.page).forms
                post = next((f for f in forms if f['action'].startswith('https://pulse.mirea.ru')), None)
                skip = next((f for f in forms if any(b[0] == 'skip' for b in f['buttons'])), None)
                form = post or skip
                if form:
                    action = urllib.parse.urljoin(self.url, form['action'])
                    data = [(name, value) for name, value, _, _ in form['inputs'] if name]
                    if form is skip: data.append(('skip', 'skip'))
            if not action: raise ApiError('SSO МИРЭА показал незнакомый экран. Попробуй позже.', 502)
            request = urllib.request.Request(action, data=urllib.parse.urlencode(data).encode(), method='POST')
            self._open(request)
        raise ApiError('Вход занял слишком много шагов. Начни заново.', 502)


def cleanup():
    now = time.time()
    with LOCK:
        for key in [k for k, v in FLOWS.items() if now - v.created > FLOW_TTL]: FLOWS.pop(key, None)
        for key in [k for k, v in AUTHS.items() if now - v['created'] > AUTH_TTL]: AUTHS.pop(key, None)
        for key in [k for k, values in STARTS.items() if not any(now - x < 600 for x in values)]: STARTS.pop(key, None)


def build_wrapped(cookie, settings):
    year = int(settings.get('year', time.localtime().tm_year))
    if year < 2020 or year > time.localtime().tm_year + 1: raise ApiError('Выбери корректный год.')
    gender = settings.get('gender', 'm')
    if gender not in ('m', 'f'): raise ApiError('Некорректная форма текста.')
    skip = settings.get('skip') or []
    if not isinstance(skip, list) or len(skip) > 12: raise ApiError('Слишком много исключений.')
    args = [sys.executable, os.path.join(ROOT, 'gen.py'), '--cookie-env', 'PULSE_COOKIE', '--json-stdout', '--year', str(year), '--gender', gender]
    for item in skip:
        if isinstance(item, str) and 0 < len(item) <= 120: args.extend(['--skip', item])
    env = {**os.environ, 'PULSE_COOKIE': cookie, 'PYTHONUNBUFFERED': '1'}
    try:
        result = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired as exc:
        raise ApiError('Пульс отвечает слишком долго. Попробуй ещё раз.', 504) from exc
    marker = next((line[len('WRAPPED_JSON='):] for line in result.stdout.splitlines() if line.startswith('WRAPPED_JSON=')), None)
    if result.returncode or not marker:
        message = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'Не удалось собрать данные из Пульса.'
        if len(message) > 260: message = 'Не удалось собрать данные из Пульса.'
        raise ApiError(message, 502)
    return json.loads(marker)


class Handler(BaseHTTPRequestHandler):
    server_version = 'MireaWrapped/1.0'

    def log_message(self, fmt, *args):
        return

    def origin(self):
        origin = self.headers.get('Origin', '')
        return origin if origin in ORIGINS else ''

    def send_json_headers(self, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        if self.origin():
            self.send_header('Access-Control-Allow-Origin', self.origin())
            self.send_header('Vary', 'Origin')
        self.end_headers()

    def reply(self, payload, status=200):
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()
        self.send_json_headers(status); self.wfile.write(raw)

    def body(self):
        try: length = int(self.headers.get('Content-Length', '0'))
        except ValueError: raise ApiError('Некорректный запрос.')
        if length < 2 or length > 65536: raise ApiError('Некорректный размер запроса.')
        try: return json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError): raise ApiError('Ожидался JSON.')

    def do_OPTIONS(self):
        if not self.origin(): return self.reply({'error': 'Origin is not allowed'}, 403)
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', self.origin())
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Access-Control-Max-Age', '600')
        self.end_headers()

    def do_GET(self):
        if self.path == '/api/health': return self.reply({'ok': True, 'service': 'mirea-wrapped'})
        self.reply({'error': 'Not found'}, 404)

    def do_POST(self):
        cleanup()
        if self.headers.get('Origin') and not self.origin(): return self.reply({'error': 'Этот сайт не разрешён в настройках API.'}, 403)
        try:
            data = self.body()
            if self.path == '/api/auth/start': return self.start(data)
            if self.path == '/api/auth/code': return self.code(data)
            if self.path == '/api/wrapped': return self.wrapped(data)
            if self.path == '/api/logout': return self.logout(data)
            self.reply({'error': 'Not found'}, 404)
        except ApiError as exc: self.reply({'error': str(exc)}, exc.status)
        except Exception: self.reply({'error': 'Внутренняя ошибка сервера.'}, 500)

    def start(self, data):
        login = str(data.get('login', '')).strip().lower(); password = str(data.get('password', ''))
        if not login.endswith('@edu.mirea.ru') or len(login) > 160: raise ApiError('Нужна почта вида student@edu.mirea.ru.')
        if not 4 <= len(password) <= 256: raise ApiError('Проверь пароль.')
        ip = (self.headers.get('X-Forwarded-For') or self.client_address[0]).split(',')[0].strip(); now = time.time()
        with LOCK:
            recent = [x for x in STARTS.get(ip, []) if now - x < 600]
            if len(recent) >= 8: raise ApiError('Слишком много попыток. Подожди несколько минут.', 429)
            recent.append(now); STARTS[ip] = recent
            if len(FLOWS) >= 100: raise ApiError('Сервис сейчас занят. Попробуй через пару минут.', 503)
        flow = PulseFlow(login, password); result = flow.advance()
        token = secrets.token_urlsafe(24)
        with LOCK: FLOWS[token] = flow
        self.reply({'flowId': token, 'message': result.get('message', 'Код отправлен.')})

    def code(self, data):
        token = str(data.get('flowId', '')); code = str(data.get('code', '')).strip()
        if not 3 <= len(code) <= 16: raise ApiError('Проверь код подтверждения.')
        with LOCK: flow = FLOWS.get(token)
        if not flow: raise ApiError('Сессия входа истекла. Начни заново.', 410)
        result = flow.advance(code)
        if not result.get('done'): raise ApiError(result.get('message') or 'Код не подошёл.')
        auth = secrets.token_urlsafe(32)
        with LOCK:
            FLOWS.pop(token, None); AUTHS[auth] = {'cookie': result['cookie'], 'created': time.time()}
        self.reply({'authToken': auth})

    def wrapped(self, data):
        token = str(data.get('authToken', ''))
        with LOCK: auth = AUTHS.get(token)
        if not auth: raise ApiError('Сессия истекла. Войди ещё раз.', 410)
        result = build_wrapped(auth['cookie'], data)
        with LOCK: AUTHS.pop(token, None)
        self.reply(result)

    def logout(self, data):
        token = str(data.get('token', ''))
        with LOCK: AUTHS.pop(token, None); FLOWS.pop(token, None)
        self.reply({'ok': True})


if __name__ == '__main__':
    server = ThreadingHTTPServer((BIND_HOST, PORT), Handler)
    print(f'Mirea Wrapped API listening on :{PORT}', flush=True)
    server.serve_forever()
