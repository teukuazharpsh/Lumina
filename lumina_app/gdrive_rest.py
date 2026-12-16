"""Google Drive OAuth2 + upload REST memakai stdlib (tanpa google-api-python-client).

Mendukung:
- Membaca credentials.json (OAuth Client ID tipe Desktop App).
- Menyimpan/memakai ulang token.json (kompatibel dengan format google-auth:
  key `token`, `refresh_token`, `expiry`, `client_id`, `client_secret`).
- Refresh access token otomatis.
- Login loopback lewat browser lokal (http://localhost:<port>) jika belum ada token.
- Upload multipart/related ke Drive API v3.
"""

import datetime
import http.server
import json
import mimetypes
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from .utils import get_app_base_dirs, get_persistent_dir

DRIVE_SCOPE = 'https://www.googleapis.com/auth/drive.file'
AUTH_URI = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URI = 'https://oauth2.googleapis.com/token'
UPLOAD_URI = 'https://www.googleapis.com/upload/drive/v3/files'


class DriveError(Exception):
    pass


# ============================================================
# HTTP helper
# ============================================================

def _urlopen(req, timeout=30):
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except Exception as e:
        if 'CERTIFICATE' in str(e).upper() or isinstance(e, ssl.SSLError):
            ctx = ssl._create_unverified_context()
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        raise


def _post_form(url, fields):
    data = urllib.parse.urlencode(fields).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={
        'Content-Type': 'application/x-www-form-urlencoded',
        'User-Agent': 'Lumina/1.0',
    })
    try:
        with _urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        body = ''
        try:
            body = e.read().decode('utf-8', errors='ignore')
        except Exception:
            pass
        raise DriveError(f'OAuth error HTTP {e.code}: {body[:300]}')


# ============================================================
# Kredensial & token
# ============================================================

def _find_credentials():
    for base in get_app_base_dirs():
        p = Path(base) / 'credentials.json'
        if p.exists():
            return p
    return None


def load_client_config():
    cred_path = _find_credentials()
    if not cred_path:
        searched = '\n'.join(f' • {d}' for d in get_app_base_dirs())
        raise DriveError(
            'File credentials.json tidak ditemukan.\n\n'
            f'Pencarian telah memeriksa di:\n{searched}\n\n'
            'Letakkan credentials.json di %APPDATA%\\Lumina (versi terinstal) '
            'atau folder proyek (development).')
    try:
        data = json.loads(cred_path.read_text(encoding='utf-8'))
    except Exception as e:
        raise DriveError(f'Gagal membaca credentials.json: {e}')
    cfg = data.get('installed') or data.get('web') or data
    client_id = cfg.get('client_id')
    client_secret = cfg.get('client_secret')
    if not client_id or not client_secret:
        raise DriveError('credentials.json tidak berisi client_id / client_secret.')
    return {
        'client_id': client_id,
        'client_secret': client_secret,
        'token_uri': cfg.get('token_uri') or TOKEN_URI,
        'auth_uri': cfg.get('auth_uri') or AUTH_URI,
        'redirect_uris': cfg.get('redirect_uris') or ['http://localhost'],
    }


def token_path() -> Path:
    return get_persistent_dir() / 'token.json'


def _parse_expiry(value):
    if not value:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.datetime.fromtimestamp(float(value), tz=datetime.timezone.utc)
        s = str(value).strip()
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt
    except Exception:
        return None


def _save_token(data):
    try:
        token_path().write_text(json.dumps(data, indent=2), encoding='utf-8')
    except Exception:
        pass


# ============================================================
# OAuth loopback flow
# ============================================================

class _OAuthHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        code = (qs.get('code') or [''])[0]
        err = (qs.get('error') or [''])[0]
        state = (qs.get('state') or [''])[0]
        expected = getattr(self.server, 'expected_state', None)
        if expected and state != expected:
            self.server.auth_error = 'State OAuth tidak cocok.'
            self.server.auth_code = ''
        else:
            self.server.auth_code = code
            self.server.auth_error = err
        body = (
            '<html><body style="font-family:Segoe UI;padding:24px">'
            '<h2>Lumina</h2><p>Login Google berhasil. '
            'Silakan kembali ke aplikasi Lumina.</p></body></html>'
        ).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _run_loopback_flow(cfg):
    try:
        server = http.server.HTTPServer(('127.0.0.1', 0), _OAuthHandler)
    except Exception as e:
        raise DriveError(f'Gagal membuka server lokal untuk login Google: {e}')

    server.auth_code = ''
    server.auth_error = ''
    port = server.server_address[1]
    redirect_uri = f'http://localhost:{port}'
    state = secrets.token_urlsafe(16)
    server.expected_state = state

    params = {
        'client_id': cfg['client_id'],
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': DRIVE_SCOPE,
        'access_type': 'offline',
        'prompt': 'consent',
        'state': state,
    }
    auth_url = cfg['auth_uri'] + '?' + urllib.parse.urlencode(params)
    try:
        webbrowser.open(auth_url)
    except Exception as e:
        try:
            server.server_close()
        except Exception:
            pass
        raise DriveError(f'Gagal membuka browser untuk login Google: {e}')

    server.timeout = 1
    deadline = time.time() + 180
    try:
        while time.time() < deadline and not server.auth_code and not server.auth_error:
            server.handle_request()
    finally:
        try:
            server.server_close()
        except Exception:
            pass

    if server.auth_error:
        raise DriveError(f'Login Google dibatalkan / error: {server.auth_error}')
    if not server.auth_code:
        raise DriveError('Login Google timeout (tidak ada respon dari browser).')

    token = _post_form(cfg['token_uri'], {
        'code': server.auth_code,
        'client_id': cfg['client_id'],
        'client_secret': cfg['client_secret'],
        'redirect_uri': redirect_uri,
        'grant_type': 'authorization_code',
    })
    access = token.get('access_token')
    if not access:
        raise DriveError(f'Gagal menukar kode OAuth: {token}')
    expires_in = int(token.get('expires_in') or 3600)
    expiry = (datetime.datetime.now(datetime.timezone.utc)
              + datetime.timedelta(seconds=expires_in)).isoformat().replace('+00:00', 'Z')
    data = {
        'token': access,
        'refresh_token': token.get('refresh_token', ''),
        'token_uri': cfg['token_uri'],
        'client_id': cfg['client_id'],
        'client_secret': cfg['client_secret'],
        'scopes': [DRIVE_SCOPE],
        'expiry': expiry,
    }
    _save_token(data)
    return access


def get_access_token(force_refresh=False):
    cfg = load_client_config()
    tp = token_path()
    token_data = {}
    if tp.exists():
        try:
            token_data = json.loads(tp.read_text(encoding='utf-8'))
        except Exception:
            token_data = {}

    client_id = token_data.get('client_id') or cfg['client_id']
    client_secret = token_data.get('client_secret') or cfg['client_secret']
    token_uri = token_data.get('token_uri') or cfg['token_uri']
    refresh_token = token_data.get('refresh_token') or ''
    access_token = token_data.get('token') or token_data.get('access_token') or ''
    expiry = _parse_expiry(token_data.get('expiry') or token_data.get('expires_at'))
    now = datetime.datetime.now(datetime.timezone.utc)
    still_valid = bool(access_token) and (
        expiry is None or expiry > now + datetime.timedelta(seconds=60))

    if still_valid and not force_refresh:
        return access_token

    if refresh_token:
        try:
            resp = _post_form(token_uri, {
                'client_id': client_id,
                'client_secret': client_secret,
                'refresh_token': refresh_token,
                'grant_type': 'refresh_token',
            })
            new_access = resp.get('access_token')
            if new_access:
                expires_in = int(resp.get('expires_in') or 3600)
                new_expiry = (now + datetime.timedelta(seconds=expires_in)).isoformat().replace('+00:00', 'Z')
                token_data.update({
                    'token': new_access,
                    'refresh_token': resp.get('refresh_token') or refresh_token,
                    'token_uri': token_uri,
                    'client_id': client_id,
                    'client_secret': client_secret,
                    'scopes': token_data.get('scopes') or [DRIVE_SCOPE],
                    'expiry': new_expiry,
                })
                _save_token(token_data)
                return new_access
        except DriveError as e:
            if force_refresh or 'invalid_grant' not in str(e):
                raise
            # invalid_grant -> token refresh kedaluwarsa/dicabut, minta login ulang
        except Exception:
            raise

    flow_cfg = dict(cfg)
    flow_cfg['client_id'] = client_id
    flow_cfg['client_secret'] = client_secret
    flow_cfg['token_uri'] = token_uri
    return _run_loopback_flow(flow_cfg)


# ============================================================
# Upload file ke Google Drive (multipart/related)
# ============================================================

def upload_file_to_drive(file_path, filename, folder_id, mimetype=None):
    """Upload file ke folder Drive tertentu. Return dict {id, name, webViewLink}."""
    path = Path(file_path)
    if not path.exists():
        raise DriveError(f'File tidak ditemukan: {file_path}')
    if not mimetype:
        mimetype = mimetypes.guess_type(str(path))[0] or 'application/octet-stream'

    try:
        file_bytes = path.read_bytes()
    except Exception as e:
        raise DriveError(f'Gagal membaca file: {e}')

    boundary = 'lumina_' + secrets.token_hex(12)
    meta = json.dumps({'name': filename, 'parents': [folder_id]}).encode('utf-8')
    body = b''.join([
        f'--{boundary}\r\n'.encode(),
        b'Content-Type: application/json; charset=UTF-8\r\n\r\n',
        meta,
        b'\r\n',
        f'--{boundary}\r\n'.encode(),
        f'Content-Type: {mimetype}\r\n\r\n'.encode(),
        file_bytes,
        b'\r\n',
        f'--{boundary}--\r\n'.encode(),
    ])

    url = (f'{UPLOAD_URI}?uploadType=multipart&supportsAllDrives=true'
           f'&fields=id,name,webViewLink')

    for attempt in range(2):
        token = get_access_token(force_refresh=(attempt > 0))
        req = urllib.request.Request(url, data=body, method='POST', headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': f'multipart/related; boundary={boundary}',
            'User-Agent': 'Lumina/1.0',
        })
        try:
            with _urlopen(req, timeout=180) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            err_body = ''
            try:
                err_body = e.read().decode('utf-8', errors='ignore')
            except Exception:
                pass
            if e.code == 401 and attempt == 0:
                continue
            raise DriveError(f'Upload gagal HTTP {e.code}: {err_body[:300]}')
    raise DriveError('Upload gagal: token ditolak (401).')
