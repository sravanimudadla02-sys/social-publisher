from concurrent.futures import ThreadPoolExecutor
import json
import os
import random
import secrets
import string
import tempfile
import time
from urllib.parse import quote, urlencode, urlparse
from dotenv import load_dotenv
from flask import Flask, has_request_context, jsonify, redirect, request, send_from_directory
from itsdangerous import BadSignature, URLSafeSerializer
import requests
from werkzeug.utils import secure_filename

from .db import Database, get_default_db_path
from .publishers import (
    CONFIGURABLE_ENV_KEYS,
    GMB_CTA_TYPES,
    PLATFORMS,
    extract_metadata,
    get_platform_config,
    is_valid_http_url,
    publish as default_publish,
    resolve_gmb_account_and_location,
    resolve_linkedin_author_urn,
    to_text,
    upload_bytes_to_vercel_blob,
    validate_post,
)

VALID_CATEGORIES = {'promotional', 'festival', 'announcement', 'general'}
ALLOWED_EXTS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_MIMES = {'image/jpeg', 'image/jpg', 'image/png', 'image/webp'}


def _safe_json_loads(raw, fallback):
    try:
        return json.loads(raw)
    except Exception:
        return fallback


def _resolve_image_ref(raw_image) -> str | None:
    if not raw_image:
        return None
    cleaned = str(raw_image).strip()
    if not cleaned:
        return None
    if is_valid_http_url(cleaned):
        return cleaned
    if cleaned.startswith(('blob:', 'data:')):
        return cleaned
    return os.path.basename(cleaned)


def _serialize_post(conn, post_id: int):
    row = conn.execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone()
    if row is None:
        return None
    results = [
        dict(r)
        for r in conn.execute('SELECT * FROM results WHERE post_id = ? ORDER BY id ASC', (post_id,)).fetchall()
    ]
    data = dict(row)
    data['hashtags'] = _safe_json_loads(data.get('hashtags'), [])
    data['links'] = _safe_json_loads(data.get('links'), [])
    img = data.get('image')
    data['imageUrl'] = img if is_valid_http_url(img or '') else (f'/uploads/{img}' if img else None)
    data['results'] = results
    return data


def _cfg_serializer(base_env: dict) -> URLSafeSerializer:
    secret = base_env.get('FLASK_SECRET_KEY') or 'social-publisher-cfg-v1'
    return URLSafeSerializer(secret, salt='sp-cfg')


def _read_cfg_cookie(base_env: dict) -> dict:
    if not has_request_context():
        return {}
    raw = request.cookies.get('sp_cfg')
    if not raw:
        return {}
    try:
        data = _cfg_serializer(base_env).loads(raw)
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k in CONFIGURABLE_ENV_KEYS and isinstance(v, str)}
    except BadSignature:
        pass
    return {}


def _write_cfg_cookie(resp, db: Database, base_env: dict):
    data = _read_cfg_cookie(base_env)
    with db.connect() as conn:
        for row in conn.execute('SELECT key, value FROM settings').fetchall():
            if row['key'] in CONFIGURABLE_ENV_KEYS and row['value']:
                data[row['key']] = row['value']
    if data:
        token = _cfg_serializer(base_env).dumps(data)
        resp.set_cookie('sp_cfg', token, max_age=60 * 60 * 24 * 30, httponly=True, samesite='Lax')
    else:
        resp.delete_cookie('sp_cfg')


def _effective_env(db: Database, base_env: dict) -> dict:
    merged = dict(base_env)
    merged.update(_read_cfg_cookie(base_env))
    with db.connect() as conn:
        for row in conn.execute('SELECT key, value FROM settings').fetchall():
            if row['key'] in CONFIGURABLE_ENV_KEYS:
                merged[row['key']] = row['value']
    return merged


def create_app(options: dict | None = None) -> Flask:
    opts = options or {}
    if opts.get('env') is None:
        load_dotenv()

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    public_dir = os.path.join(base_dir, 'public')
    default_upload_dir = (
        os.path.join(tempfile.gettempdir(), 'social_publisher_uploads')
        if os.environ.get('VERCEL')
        else os.path.join(os.path.dirname(__file__), 'uploads')
    )
    upload_dir = opts.get('upload_dir') or default_upload_dir
    db_path = opts.get('db_path') or get_default_db_path()
    base_env = dict(opts.get('env') if opts.get('env') is not None else os.environ)
    if os.environ.get('VERCEL') and not base_env.get('PUBLIC_BASE_URL'):
        vercel_host = os.environ.get('VERCEL_PROJECT_PRODUCTION_URL') or os.environ.get('VERCEL_URL')
        if vercel_host:
            base_env['PUBLIC_BASE_URL'] = f'https://{vercel_host}'
    publish_fn = opts.get('publish_fn') or default_publish

    os.makedirs(upload_dir, exist_ok=True)
    db = opts.get('db') or Database(db_path)

    app = Flask(__name__, static_folder=public_dir, static_url_path='')
    app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024
    app.extensions['db'] = db

    def get_public_base(env: dict) -> str:
        return (env.get('PUBLIC_BASE_URL') or f"http://localhost:{env.get('PORT', '3000')}").rstrip('/')

    def run_one(post: dict, result: dict, env: dict, simulate_failures=None):
        errs = validate_post(
            result['platform'],
            text=post['text'],
            has_image=bool(post.get('image')),
            cta_url=post.get('cta_url') or '',
        )
        if errs:
            with db.connect() as conn:
                conn.execute(
                    'UPDATE results SET status = ?, external_id = NULL, url = NULL, error = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                    ('failed', ' '.join(errs), result['id']),
                )
            return

        try:
            raw_image = post.get('image')
            if raw_image and is_valid_http_url(raw_image):
                image_url = raw_image
                image_file = os.path.basename(urlparse(raw_image).path) or 'image.jpg'
            elif raw_image:
                image_file = raw_image
                image_url = f"{get_public_base(env)}/uploads/{image_file}"
            else:
                image_file = None
                image_url = None
            res = publish_fn(
                result['platform'],
                {
                    'text': post['text'],
                    'html': post['html'],
                    'category': post['category'],
                    'cta_type': post.get('cta_type'),
                    'cta_url': post.get('cta_url'),
                    'image_file': image_file,
                    'image_url': image_url,
                    'upload_dir': upload_dir,
                    'simulate_failures': simulate_failures or [],
                },
                env,
            )
            with db.connect() as conn:
                conn.execute(
                    'UPDATE results SET status = ?, external_id = ?, url = ?, error = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                    ('success', res.get('id'), res.get('url'), result['id']),
                )
        except Exception as exc:
            with db.connect() as conn:
                conn.execute(
                    'UPDATE results SET status = ?, external_id = NULL, url = NULL, error = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                    ('failed', str(exc) or 'Unknown publishing error', result['id']),
                )

    @app.errorhandler(413)
    def handle_file_too_large(_err):
        return jsonify({'error': 'Image exceeds the 8 MB upload limit.'}), 400

    @app.get('/')
    def index():
        return send_from_directory(public_dir, 'index.html')

    @app.get('/uploads/<path:filename>')
    def uploaded_file(filename):
        return send_from_directory(upload_dir, filename)

    @app.get('/api/health')
    def health():
        env = _effective_env(db, base_env)
        with db.connect() as conn:
            posts_count = conn.execute('SELECT COUNT(*) AS c FROM posts').fetchone()['c']
            results_count = conn.execute('SELECT COUNT(*) AS c FROM results').fetchone()['c']
            templates_count = conn.execute('SELECT COUNT(*) AS c FROM templates').fetchone()['c']
            settings_count = conn.execute('SELECT COUNT(*) AS c FROM settings').fetchone()['c']
        return jsonify({
            'ok': True,
            'database': 'connected',
            'driver': 'python-sqlite3',
            'mode': 'live' if env.get('PUBLISH_MODE') == 'live' else 'sandbox',
            'counts': {
                'posts': posts_count,
                'results': results_count,
                'templates': templates_count,
                'settings': settings_count,
            },
        })

    @app.get('/api/config')
    def get_config():
        env = _effective_env(db, base_env)
        return jsonify(get_platform_config(env))

    @app.put('/api/config')
    def update_config():
        body = request.get_json(silent=True) or {}
        with db.connect() as conn:
            if body.get('mode') in ('sandbox', 'live'):
                conn.execute(
                    """
                    INSERT INTO settings (key, value, updated_at) VALUES ('PUBLISH_MODE', ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
                    """,
                    (body['mode'],),
                )

            if isinstance(body.get('publicBaseUrl'), str):
                trimmed = body['publicBaseUrl'].strip()
                if trimmed:
                    conn.execute(
                        """
                        INSERT INTO settings (key, value, updated_at) VALUES ('PUBLIC_BASE_URL', ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
                        """,
                        (trimmed,),
                    )
                else:
                    conn.execute("DELETE FROM settings WHERE key = 'PUBLIC_BASE_URL'")

            values = body.get('values')
            if isinstance(values, dict):
                for key in CONFIGURABLE_ENV_KEYS:
                    if key in ('PUBLISH_MODE', 'PUBLIC_BASE_URL') or key not in values:
                        continue
                    val = str(values[key] or '').strip()
                    if val:
                        conn.execute(
                            """
                            INSERT INTO settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
                            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
                            """,
                            (key, val),
                        )
                    elif body.get('clearEmpty'):
                        conn.execute('DELETE FROM settings WHERE key = ?', (key,))

        env = _effective_env(db, base_env)
        resp = jsonify(get_platform_config(env))
        _write_cfg_cookie(resp, db, base_env)
        return resp

    def _request_origin() -> str:
        proto = request.headers.get('X-Forwarded-Proto') or request.scheme
        return f'{proto}://{request.host}'.rstrip('/')

    def _upsert_setting(conn, key: str, value: str):
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
            """,
            (key, value),
        )

    def _create_oauth_state(db_key: str) -> str:
        state_token = secrets.token_urlsafe(24)
        with db.connect() as conn:
            _upsert_setting(conn, db_key, state_token)
        return state_token

    def _consume_oauth_state(db_key: str, cookie_name: str, state: str) -> bool:
        cookie_state = request.cookies.get(cookie_name) or ''
        with db.connect() as conn:
            row = conn.execute('SELECT value FROM settings WHERE key = ?', (db_key,)).fetchone()
            expected_state = row['value'] if row else ''
            conn.execute('DELETE FROM settings WHERE key = ?', (db_key,))
        return bool(state) and (state == expected_state or state == cookie_state)

    @app.get('/auth/instagram/start')
    def instagram_oauth_start():
        env = _effective_env(db, base_env)
        app_id = env.get('IG_APP_ID')
        app_secret = env.get('IG_APP_SECRET')
        config_id = env.get('IG_CONFIG_ID')
        if not app_id or not app_secret:
            msg = quote('Enter your Meta/Instagram App ID and App Secret first to use Instagram Login.')
            return redirect(f'/?auth_error={msg}')

        state_token = secrets.token_urlsafe(24)
        with db.connect() as conn:
            _upsert_setting(conn, 'IG_OAUTH_STATE', state_token)

        redirect_uri = f'{_request_origin()}/auth/instagram/callback'
        if config_id:
            params = urlencode({
                'client_id': app_id,
                'config_id': config_id,
                'redirect_uri': redirect_uri,
                'response_type': 'code',
                'state': state_token,
            })
            resp = redirect(f'https://www.facebook.com/dialog/oauth?{params}')
        else:
            params = urlencode({
                'enable_fb_login': '0',
                'force_authentication': '1',
                'client_id': app_id,
                'redirect_uri': redirect_uri,
                'response_type': 'code',
                'scope': 'instagram_business_basic,instagram_business_content_publish',
                'state': state_token,
            })
            resp = redirect(f'https://api.instagram.com/oauth/authorize?{params}')
        resp.set_cookie('ig_oauth_state', state_token, max_age=600, httponly=True, samesite='Lax')
        return resp

    @app.get('/auth/instagram/callback')
    def instagram_oauth_callback():
        err = request.args.get('error_description') or request.args.get('error')
        if err:
            return redirect(f'/?auth_error={quote(err)}')

        code = request.args.get('code') or ''
        state = request.args.get('state') or ''
        cookie_state = request.cookies.get('ig_oauth_state') or ''
        with db.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'IG_OAUTH_STATE'").fetchone()
            expected_state = row['value'] if row else ''
            conn.execute("DELETE FROM settings WHERE key = 'IG_OAUTH_STATE'")

        valid_state = bool(state) and (state == expected_state or state == cookie_state)
        if not code or not valid_state:
            resp = redirect(f"/?auth_error={quote('Invalid or expired Instagram login state. Please try again.')}")
            resp.delete_cookie('ig_oauth_state')
            return resp

        env = _effective_env(db, base_env)
        app_id = env.get('IG_APP_ID')
        app_secret = env.get('IG_APP_SECRET')
        config_id = env.get('IG_CONFIG_ID')
        if not app_id or not app_secret:
            return redirect(f"/?auth_error={quote('Missing IG_APP_ID or IG_APP_SECRET.')}")

        redirect_uri = f'{_request_origin()}/auth/instagram/callback'
        try:
            if config_id:
                tok_resp = requests.get(
                    'https://graph.facebook.com/v21.0/oauth/access_token',
                    params={
                        'client_id': app_id,
                        'client_secret': app_secret,
                        'redirect_uri': redirect_uri,
                        'code': code,
                    },
                    timeout=20,
                )
                tok_json = tok_resp.json()
                if not tok_resp.ok or 'access_token' not in tok_json:
                    detail = (tok_json.get('error') or {}).get('message') or tok_resp.text[:180]
                    return redirect(f'/?auth_error={quote(detail)}')

                access_token = tok_json['access_token']
                ig_id = ''
                username = ''

                assigned = requests.get(
                    'https://graph.facebook.com/v21.0/me/assigned_instagram_accounts',
                    params={'fields': 'id,username', 'access_token': access_token},
                    timeout=20,
                ).json()
                acct_list = assigned.get('data') or []
                if acct_list:
                    ig_id = str(acct_list[0].get('id') or '')
                    username = (acct_list[0].get('username') or '').lstrip('@')

                if not ig_id:
                    pages = requests.get(
                        'https://graph.facebook.com/v21.0/me/accounts',
                        params={'fields': 'instagram_business_account{id,username}', 'access_token': access_token},
                        timeout=20,
                    ).json()
                    for page in pages.get('data') or []:
                        ig_obj = page.get('instagram_business_account')
                        if ig_obj and ig_obj.get('id'):
                            ig_id = str(ig_obj['id'])
                            username = (ig_obj.get('username') or '').lstrip('@')
                            break

                if not ig_id:
                    return redirect(
                        f"/?auth_error={quote('Logged in, but no Instagram Professional account was selected or assigned. Make sure you select your Instagram account in the Meta login popup.')}"
                    )

                with db.connect() as conn:
                    _upsert_setting(conn, 'META_PAGE_TOKEN', access_token)
                    _upsert_setting(conn, 'META_IG_USER_ID', ig_id)
                    if username:
                        _upsert_setting(conn, 'IG_ACCOUNT_NAME', f'@{username}')
                        _upsert_setting(conn, 'IG_ACCOUNT_URL', f'https://www.instagram.com/{username}/')
                    _upsert_setting(conn, 'PUBLISH_MODE', 'live')

                resp = redirect(f'/?ig_connected={quote(username or ig_id)}')
                resp.delete_cookie('ig_oauth_state')
                _write_cfg_cookie(resp, db, base_env)
                return resp

            short_resp = requests.post(
                'https://api.instagram.com/oauth/access_token',
                data={
                    'client_id': app_id,
                    'client_secret': app_secret,
                    'grant_type': 'authorization_code',
                    'redirect_uri': redirect_uri,
                    'code': code,
                },
                timeout=20,
            )
            short_json = short_resp.json()
            if not short_resp.ok or 'access_token' not in short_json:
                detail = short_json.get('error_message') or short_resp.text[:160]
                return redirect(f'/?auth_error={quote(detail)}')

            short_token = short_json['access_token']
            long_resp = requests.get(
                'https://graph.instagram.com/access_token',
                params={
                    'grant_type': 'ig_exchange_token',
                    'client_secret': app_secret,
                    'access_token': short_token,
                },
                timeout=20,
            )
            long_json = long_resp.json()
            access_token = long_json.get('access_token') or short_token

            me_resp = requests.get(
                'https://graph.instagram.com/v21.0/me',
                params={'fields': 'user_id,username', 'access_token': access_token},
                timeout=20,
            )
            me_json = me_resp.json()
            ig_user_id = str(me_json.get('user_id') or me_json.get('id') or short_json.get('user_id') or '')
            username = (me_json.get('username') or '').lstrip('@')

            with db.connect() as conn:
                _upsert_setting(conn, 'IG_USER_TOKEN', access_token)
                if ig_user_id:
                    _upsert_setting(conn, 'IG_LOGIN_USER_ID', ig_user_id)
                if username:
                    _upsert_setting(conn, 'IG_ACCOUNT_NAME', f'@{username}')
                    _upsert_setting(conn, 'IG_ACCOUNT_URL', f'https://www.instagram.com/{username}/')
                _upsert_setting(conn, 'PUBLISH_MODE', 'live')

            resp = redirect(f'/?ig_connected={quote(username or ig_user_id)}')
            resp.delete_cookie('ig_oauth_state')
            _write_cfg_cookie(resp, db, base_env)
            return resp
        except Exception as exc:
            return redirect(f'/?auth_error={quote(str(exc))}')

    @app.get('/auth/linkedin/start')
    def linkedin_oauth_start():
        env = _effective_env(db, base_env)
        client_id = env.get('LINKEDIN_CLIENT_ID')
        client_secret = env.get('LINKEDIN_CLIENT_SECRET')
        if not client_id or not client_secret:
            msg = quote('Enter LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET first (or paste LINKEDIN_TOKEN directly).')
            return redirect(f'/?auth_error={msg}')

        state_token = _create_oauth_state('LI_OAUTH_STATE')
        redirect_uri = f'{_request_origin()}/auth/linkedin/callback'
        params = urlencode({
            'response_type': 'code',
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'scope': 'openid profile w_member_social',
            'state': state_token,
        })
        resp = redirect(f'https://www.linkedin.com/oauth/v2/authorization?{params}')
        resp.set_cookie('li_oauth_state', state_token, max_age=600, httponly=True, samesite='Lax')
        return resp

    @app.get('/auth/linkedin/callback')
    def linkedin_oauth_callback():
        err = request.args.get('error_description') or request.args.get('error')
        if err:
            return redirect(f'/?auth_error={quote(err)}')

        code = request.args.get('code') or ''
        state = request.args.get('state') or ''
        if not code or not _consume_oauth_state('LI_OAUTH_STATE', 'li_oauth_state', state):
            resp = redirect(f"/?auth_error={quote('Invalid or expired LinkedIn login state. Please try again.')}")
            resp.delete_cookie('li_oauth_state')
            return resp

        env = _effective_env(db, base_env)
        client_id = env.get('LINKEDIN_CLIENT_ID')
        client_secret = env.get('LINKEDIN_CLIENT_SECRET')
        if not client_id or not client_secret:
            return redirect(f"/?auth_error={quote('Missing LINKEDIN_CLIENT_ID or LINKEDIN_CLIENT_SECRET.')}")

        redirect_uri = f'{_request_origin()}/auth/linkedin/callback'
        try:
            tok_resp = requests.post(
                'https://www.linkedin.com/oauth/v2/accessToken',
                data={
                    'grant_type': 'authorization_code',
                    'code': code,
                    'redirect_uri': redirect_uri,
                    'client_id': client_id,
                    'client_secret': client_secret,
                },
                timeout=20,
            )
            tok_json = tok_resp.json()
            if not tok_resp.ok or 'access_token' not in tok_json:
                detail = tok_json.get('error_description') or tok_json.get('error') or tok_resp.text[:180]
                return redirect(f'/?auth_error={quote(detail)}')

            access_token = tok_json['access_token']
            author_urn, display_name = resolve_linkedin_author_urn(access_token)
            with db.connect() as conn:
                _upsert_setting(conn, 'LINKEDIN_TOKEN', access_token)
                if author_urn:
                    _upsert_setting(conn, 'LINKEDIN_AUTHOR_URN', author_urn)
                if display_name:
                    _upsert_setting(conn, 'LINKEDIN_ACCOUNT_NAME', display_name)
                _upsert_setting(conn, 'PUBLISH_MODE', 'live')

            resp = redirect(f'/?li_connected={quote(display_name or author_urn or "linkedin")}')
            resp.delete_cookie('li_oauth_state')
            _write_cfg_cookie(resp, db, base_env)
            return resp
        except Exception as exc:
            return redirect(f'/?auth_error={quote(str(exc))}')

    @app.get('/auth/google/start')
    def google_oauth_start():
        env = _effective_env(db, base_env)
        client_id = env.get('GOOGLE_CLIENT_ID')
        client_secret = env.get('GOOGLE_CLIENT_SECRET')
        if not client_id or not client_secret:
            msg = quote('Enter GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET first to connect Google Business Profile.')
            return redirect(f'/?auth_error={msg}')

        state_token = _create_oauth_state('GMB_OAUTH_STATE')
        redirect_uri = f'{_request_origin()}/auth/google/callback'
        params = urlencode({
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'scope': 'https://www.googleapis.com/auth/business.manage',
            'access_type': 'offline',
            'prompt': 'consent',
            'include_granted_scopes': 'true',
            'state': state_token,
        })
        resp = redirect(f'https://accounts.google.com/o/oauth2/v2/auth?{params}')
        resp.set_cookie('gmb_oauth_state', state_token, max_age=600, httponly=True, samesite='Lax')
        return resp

    @app.get('/auth/google/callback')
    def google_oauth_callback():
        err = request.args.get('error_description') or request.args.get('error')
        if err:
            return redirect(f'/?auth_error={quote(err)}')

        code = request.args.get('code') or ''
        state = request.args.get('state') or ''
        if not code or not _consume_oauth_state('GMB_OAUTH_STATE', 'gmb_oauth_state', state):
            resp = redirect(f"/?auth_error={quote('Invalid or expired Google login state. Please try again.')}")
            resp.delete_cookie('gmb_oauth_state')
            return resp

        env = _effective_env(db, base_env)
        client_id = env.get('GOOGLE_CLIENT_ID')
        client_secret = env.get('GOOGLE_CLIENT_SECRET')
        if not client_id or not client_secret:
            return redirect(f"/?auth_error={quote('Missing GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET.')}")

        redirect_uri = f'{_request_origin()}/auth/google/callback'
        try:
            tok_resp = requests.post(
                'https://oauth2.googleapis.com/token',
                data={
                    'code': code,
                    'client_id': client_id,
                    'client_secret': client_secret,
                    'redirect_uri': redirect_uri,
                    'grant_type': 'authorization_code',
                },
                timeout=20,
            )
            tok_json = tok_resp.json()
            if not tok_resp.ok or 'access_token' not in tok_json:
                detail = tok_json.get('error_description') or tok_json.get('error') or tok_resp.text[:180]
                return redirect(f'/?auth_error={quote(detail)}')

            refresh_token = tok_json.get('refresh_token') or env.get('GOOGLE_REFRESH_TOKEN') or ''
            if not refresh_token:
                return redirect(
                    f"/?auth_error={quote('Google did not return a refresh_token. Revoke app access in your Google Account and reconnect with consent.')}"
                )

            acc_id = env.get('GMB_ACCOUNT_ID') or ''
            loc_id = env.get('GMB_LOCATION_ID') or ''
            title = ''
            try:
                auto_acc, auto_loc, auto_title = resolve_gmb_account_and_location(tok_json['access_token'])
                acc_id = acc_id or (auto_acc or '')
                loc_id = loc_id or (auto_loc or '')
                title = auto_title or ''
            except Exception:
                pass

            with db.connect() as conn:
                _upsert_setting(conn, 'GOOGLE_REFRESH_TOKEN', refresh_token)
                if acc_id:
                    _upsert_setting(conn, 'GMB_ACCOUNT_ID', acc_id)
                if loc_id:
                    _upsert_setting(conn, 'GMB_LOCATION_ID', loc_id)
                if title:
                    _upsert_setting(conn, 'GMB_ACCOUNT_NAME', title)
                _upsert_setting(conn, 'PUBLISH_MODE', 'live')

            resp = redirect(f'/?gmb_connected={quote(title or loc_id or "gmb")}')
            resp.delete_cookie('gmb_oauth_state')
            _write_cfg_cookie(resp, db, base_env)
            return resp
        except Exception as exc:
            return redirect(f'/?auth_error={quote(str(exc))}')

    @app.route('/webhooks/meta', methods=['GET', 'POST'])
    def meta_webhook():
        if request.method == 'GET':
            env = _effective_env(db, base_env)
            expected = env.get('META_WEBHOOK_VERIFY_TOKEN') or ''
            mode = request.args.get('hub.mode')
            token = request.args.get('hub.verify_token') or ''
            challenge = request.args.get('hub.challenge') or ''
            if mode == 'subscribe' and expected and token == expected:
                return challenge, 200, {'Content-Type': 'text/plain'}
            return jsonify({'error': 'Invalid Meta webhook verify token.'}), 403
        return jsonify({'ok': True}), 200

    @app.get('/api/templates')
    def list_templates():
        with db.connect() as conn:
            rows = [dict(r) for r in conn.execute('SELECT * FROM templates ORDER BY is_default DESC, id ASC').fetchall()]
        return jsonify(rows)

    @app.post('/api/templates')
    def create_template():
        body = request.get_json(silent=True) or {}
        name = str(body.get('name') or '').strip()
        html = body.get('html') or ''
        if not name:
            return jsonify({'error': 'Template name is required.'}), 400
        if not to_text(html):
            return jsonify({'error': 'Template content cannot be empty.'}), 400

        category = body.get('category') if body.get('category') in VALID_CATEGORIES else 'general'
        cta_type = body.get('ctaType') if body.get('ctaType') in GMB_CTA_TYPES else None
        cta_url = str(body.get('ctaUrl')).strip() if body.get('ctaUrl') else None

        with db.connect() as conn:
            cur = conn.execute(
                'INSERT INTO templates (name, category, html, cta_type, cta_url, is_default) VALUES (?, ?, ?, ?, ?, 0)',
                (name, category, html, cta_type, cta_url),
            )
            tpl = dict(conn.execute('SELECT * FROM templates WHERE id = ?', (cur.lastrowid,)).fetchone())
        return jsonify(tpl), 201

    @app.delete('/api/templates/<int:tpl_id>')
    def delete_template(tpl_id: int):
        with db.connect() as conn:
            tpl = conn.execute('SELECT * FROM templates WHERE id = ?', (tpl_id,)).fetchone()
            if tpl is None:
                return jsonify({'error': 'Template not found.'}), 404
            if tpl['is_default']:
                return jsonify({'error': 'Built-in templates cannot be deleted.'}), 400
            conn.execute('DELETE FROM templates WHERE id = ?', (tpl_id,))
        return jsonify({'deleted': True, 'id': tpl_id})

    @app.post('/api/upload')
    def upload_image():
        file = request.files.get('image')
        if not file or not file.filename:
            return jsonify({'error': 'Please select an image file to upload.'}), 400

        orig_name = secure_filename(file.filename) or 'image.jpg'
        ext = os.path.splitext(orig_name)[1].lower()
        if ext not in ALLOWED_EXTS or (file.mimetype and file.mimetype.lower() not in ALLOWED_MIMES):
            return jsonify({'error': 'Only JPG, PNG, or WebP images are allowed.'}), 400

        rand = ''.join(random.choices(string.ascii_lowercase + string.digits, k=6))
        saved_name = f'{int(time.time() * 1000)}-{rand}{ext}'

        blob_token = base_env.get('BLOB_READ_WRITE_TOKEN')
        if blob_token:
            raw_bytes = file.read()
            try:
                blob_url = upload_bytes_to_vercel_blob(
                    f'media/{saved_name}',
                    raw_bytes,
                    file.mimetype or 'image/jpeg',
                    blob_token,
                )
            except Exception as exc:
                return jsonify({'error': str(exc) or 'Vercel Blob upload failed.'}), 500
            return jsonify({
                'file': blob_url,
                'originalName': file.filename,
                'size': len(raw_bytes),
                'mimetype': file.mimetype,
                'url': blob_url,
            })

        if os.environ.get('VERCEL'):
            return jsonify({
                'error': 'Vercel Blob is not configured. Connect a Blob store in Vercel Storage (BLOB_READ_WRITE_TOKEN or BLOB_STORE_ID + BLOB_WEBHOOK_PUBLIC_KEY).'
            }), 500

        save_path = os.path.join(upload_dir, saved_name)
        file.save(save_path)
        size = os.path.getsize(save_path)

        return jsonify({
            'file': saved_name,
            'originalName': file.filename,
            'size': size,
            'mimetype': file.mimetype,
            'url': f'/uploads/{saved_name}',
        })

    @app.post('/api/drafts')
    def save_draft():
        body = request.get_json(silent=True) or {}
        draft_id = body.get('id')
        html = body.get('html') or ''
        image = _resolve_image_ref(body.get('imageUrl') or body.get('image'))
        if image and image.startswith(('blob:', 'data:')):
            return jsonify({'error': 'Local blob/data URLs cannot be saved. Upload the image first.'}), 400
        text = to_text(html)
        if not text and not image:
            return jsonify({'error': 'Write post content or attach an image before saving a draft.'}), 400

        category = body.get('category') if body.get('category') in VALID_CATEGORIES else 'general'
        cta_type = body.get('ctaType') if body.get('ctaType') in GMB_CTA_TYPES else None
        cta_url = str(body.get('ctaUrl')).strip() if body.get('ctaUrl') else None
        image_orig = body.get('imageOriginalName')
        meta = extract_metadata(html, text)

        with db.connect() as conn:
            if draft_id:
                existing = conn.execute(
                    "SELECT id FROM posts WHERE id = ? AND post_status = 'draft'",
                    (int(draft_id),),
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE posts
                        SET category = ?, html = ?, text = ?, hashtags = ?, links = ?,
                            cta_type = ?, cta_url = ?, image = ?, image_original_name = ?
                        WHERE id = ?
                        """,
                        (
                            category,
                            html,
                            text,
                            json.dumps(meta['hashtags']),
                            json.dumps(meta['links']),
                            cta_type,
                            cta_url,
                            image,
                            image_orig,
                            int(draft_id),
                        ),
                    )
                    return jsonify(_serialize_post(conn, int(draft_id)))

            cur = conn.execute(
                """
                INSERT INTO posts (category, post_status, html, text, hashtags, links, cta_type, cta_url, image, image_original_name)
                VALUES (?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    category,
                    html,
                    text,
                    json.dumps(meta['hashtags']),
                    json.dumps(meta['links']),
                    cta_type,
                    cta_url,
                    image,
                    image_orig,
                ),
            )
            return jsonify(_serialize_post(conn, cur.lastrowid)), 201

    @app.post('/api/publish')
    def publish_post():
        body = request.get_json(silent=True) or {}
        raw_platforms = body.get('platforms') or []
        selected_platforms = []
        for p in raw_platforms:
            if p in PLATFORMS and p not in selected_platforms:
                selected_platforms.append(p)

        if not selected_platforms:
            return jsonify({'error': 'Select at least one platform to publish.'}), 400

        html = body.get('html') or ''
        image = _resolve_image_ref(body.get('imageUrl') or body.get('image'))
        text = to_text(html)
        if not text and not image:
            return jsonify({'error': 'Write post content or attach an image before publishing.'}), 400

        if image:
            if image.startswith(('blob:', 'data:')):
                return jsonify({'error': 'Cannot publish a temporary blob/data URL. Please upload the image first.'}), 400
            if not is_valid_http_url(image):
                if os.environ.get('VERCEL'):
                    return jsonify({'error': 'On Vercel, images must be uploaded to Vercel Blob (public HTTPS URL). Please re-upload.'}), 400
                if not os.path.exists(os.path.join(upload_dir, image)):
                    return jsonify({'error': 'Uploaded image could not be found. Please re-upload.'}), 400

        category = body.get('category') if body.get('category') in VALID_CATEGORIES else 'general'
        cta_type = body.get('ctaType') if body.get('ctaType') in GMB_CTA_TYPES else None
        cta_url = str(body.get('ctaUrl')).strip() if body.get('ctaUrl') else None
        image_orig = body.get('imageOriginalName')
        draft_id = body.get('draftId')
        simulate_failures = body.get('simulateFailures') or []
        meta = extract_metadata(html, text)

        with db.connect() as conn:
            post_id = None
            if draft_id:
                existing = conn.execute(
                    "SELECT id FROM posts WHERE id = ? AND post_status = 'draft'",
                    (int(draft_id),),
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE posts
                        SET category = ?, post_status = 'published', html = ?, text = ?, hashtags = ?, links = ?,
                            cta_type = ?, cta_url = ?, image = ?, image_original_name = ?, created_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (
                            category,
                            html,
                            text,
                            json.dumps(meta['hashtags']),
                            json.dumps(meta['links']),
                            cta_type,
                            cta_url,
                            image,
                            image_orig,
                            int(draft_id),
                        ),
                    )
                    post_id = int(draft_id)

            if post_id is None:
                cur = conn.execute(
                    """
                    INSERT INTO posts (category, post_status, html, text, hashtags, links, cta_type, cta_url, image, image_original_name)
                    VALUES (?, 'published', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        category,
                        html,
                        text,
                        json.dumps(meta['hashtags']),
                        json.dumps(meta['links']),
                        cta_type,
                        cta_url,
                        image,
                        image_orig,
                    ),
                )
                post_id = cur.lastrowid

            for platform in selected_platforms:
                conn.execute(
                    "INSERT INTO results (post_id, platform, status) VALUES (?, ?, 'pending')",
                    (post_id, platform),
                )

            post = dict(conn.execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone())
            pending_results = [
                dict(r) for r in conn.execute('SELECT * FROM results WHERE post_id = ?', (post_id,)).fetchall()
            ]

        env = _effective_env(db, base_env)
        with ThreadPoolExecutor(max_workers=len(pending_results)) as pool:
            futures = [pool.submit(run_one, post, res_row, env, simulate_failures) for res_row in pending_results]
            for f in futures:
                f.result()

        with db.connect() as conn:
            return jsonify(_serialize_post(conn, post_id))

    @app.post('/api/posts/<int:post_id>/retry')
    def retry_post(post_id: int):
        body = request.get_json(silent=True) or {}
        target_platform = body.get('platform') or request.args.get('platform')

        with db.connect() as conn:
            post_row = conn.execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone()
            if post_row is None:
                return jsonify({'error': 'Post not found.'}), 404
            post = dict(post_row)

            failed_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM results WHERE post_id = ? AND status = 'failed'",
                    (post_id,),
                ).fetchall()
            ]
            if target_platform:
                failed_rows = [r for r in failed_rows if r['platform'] == target_platform]

            if not failed_rows:
                return jsonify({'error': 'No failed platform deliveries to retry.'}), 400

            for r in failed_rows:
                conn.execute(
                    "UPDATE results SET status = 'pending', attempts = attempts + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (r['id'],),
                )

        env = _effective_env(db, base_env)
        with ThreadPoolExecutor(max_workers=len(failed_rows)) as pool:
            futures = [pool.submit(run_one, post, r, env) for r in failed_rows]
            for f in futures:
                f.result()

        with db.connect() as conn:
            return jsonify(_serialize_post(conn, post_id))

    @app.get('/api/posts')
    def list_posts():
        q = (request.args.get('q') or '').strip().lower()
        category = request.args.get('category') or ''
        platform = request.args.get('platform') or ''
        status = request.args.get('status') or ''
        post_status = request.args.get('postStatus') or 'published'

        with db.connect() as conn:
            if post_status == 'all':
                rows = conn.execute('SELECT id FROM posts ORDER BY id DESC LIMIT 200').fetchall()
            else:
                target = 'draft' if post_status == 'draft' else 'published'
                rows = conn.execute(
                    'SELECT id FROM posts WHERE post_status = ? ORDER BY id DESC LIMIT 200',
                    (target,),
                ).fetchall()
            posts = [_serialize_post(conn, r['id']) for r in rows]

        posts = [p for p in posts if p is not None]
        if category in VALID_CATEGORIES:
            posts = [p for p in posts if p['category'] == category]
        if platform in PLATFORMS:
            posts = [p for p in posts if any(r['platform'] == platform for r in p['results'])]
        if status in ('success', 'failed', 'pending'):
            posts = [p for p in posts if any(r['status'] == status for r in p['results'])]
        if q:
            posts = [
                p for p in posts
                if q in p['text'].lower() or any(q in h.lower() for h in p['hashtags'])
            ]

        return jsonify(posts)

    @app.delete('/api/posts/<int:post_id>')
    def delete_post(post_id: int):
        with db.connect() as conn:
            existing = conn.execute('SELECT id FROM posts WHERE id = ?', (post_id,)).fetchone()
            if existing is None:
                return jsonify({'error': 'Post not found.'}), 404
            conn.execute('DELETE FROM posts WHERE id = ?', (post_id,))
        return jsonify({'deleted': True, 'id': post_id})

    return app
