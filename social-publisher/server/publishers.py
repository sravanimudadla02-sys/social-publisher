import html as html_lib
import io
import os
import random
import re
import time
from urllib.parse import quote, urlparse
import requests

PLATFORM_META = {
    'instagram': {
        'key': 'instagram',
        'name': 'Instagram',
        'defaultAccountName': '@yourbrand',
        'defaultAccountUrl': 'https://www.instagram.com/',
        'accountNameEnv': 'IG_ACCOUNT_NAME',
        'accountUrlEnv': 'IG_ACCOUNT_URL',
        'maxChars': 2200,
        'maxHashtags': 30,
        'requiresImage': True,
        'requiredEnv': ['META_IG_USER_ID', 'META_PAGE_TOKEN'],
    },
    'facebook': {
        'key': 'facebook',
        'name': 'Facebook',
        'defaultAccountName': 'Your Brand Page',
        'defaultAccountUrl': 'https://www.facebook.com/',
        'accountNameEnv': 'FB_ACCOUNT_NAME',
        'accountUrlEnv': 'FB_ACCOUNT_URL',
        'maxChars': 63206,
        'requiresImage': False,
        'requiredEnv': ['META_PAGE_ID', 'META_PAGE_TOKEN'],
    },
    'gmb': {
        'key': 'gmb',
        'name': 'Google Business Profile',
        'defaultAccountName': 'Your Storefront · Google',
        'defaultAccountUrl': 'https://business.google.com/',
        'accountNameEnv': 'GMB_ACCOUNT_NAME',
        'accountUrlEnv': 'GMB_ACCOUNT_URL',
        'maxChars': 1500,
        'requiresImage': False,
        'requiredEnv': [
            'GOOGLE_CLIENT_ID',
            'GOOGLE_CLIENT_SECRET',
            'GOOGLE_REFRESH_TOKEN',
            'GMB_ACCOUNT_ID',
            'GMB_LOCATION_ID',
        ],
    },
    'linkedin': {
        'key': 'linkedin',
        'name': 'LinkedIn',
        'defaultAccountName': 'Your Company · LinkedIn',
        'defaultAccountUrl': 'https://www.linkedin.com/feed/',
        'accountNameEnv': 'LINKEDIN_ACCOUNT_NAME',
        'accountUrlEnv': 'LINKEDIN_ACCOUNT_URL',
        'maxChars': 3000,
        'requiresImage': False,
        'requiredEnv': ['LINKEDIN_TOKEN', 'LINKEDIN_AUTHOR_URN'],
    },
}

PLATFORMS = list(PLATFORM_META.keys())
GMB_CTA_TYPES = ['LEARN_MORE', 'BOOK', 'ORDER', 'SHOP', 'SIGN_UP']

CONFIGURABLE_ENV_KEYS = [
    'PUBLISH_MODE',
    'PUBLIC_BASE_URL',
    'IG_ACCOUNT_NAME',
    'IG_ACCOUNT_URL',
    'IG_APP_ID',
    'IG_APP_SECRET',
    'IG_CONFIG_ID',
    'IG_USER_TOKEN',
    'IG_LOGIN_USER_ID',
    'FB_ACCOUNT_NAME',
    'FB_ACCOUNT_URL',
    'GMB_ACCOUNT_NAME',
    'GMB_ACCOUNT_URL',
    'LINKEDIN_ACCOUNT_NAME',
    'LINKEDIN_ACCOUNT_URL',
    'META_PAGE_ID',
    'META_PAGE_TOKEN',
    'META_IG_USER_ID',
    'META_WEBHOOK_VERIFY_TOKEN',
    'LINKEDIN_CLIENT_ID',
    'LINKEDIN_CLIENT_SECRET',
    'LINKEDIN_TOKEN',
    'LINKEDIN_AUTHOR_URN',
    'LINKEDIN_VERSION',
    'GOOGLE_CLIENT_ID',
    'GOOGLE_CLIENT_SECRET',
    'GOOGLE_REFRESH_TOKEN',
    'GMB_ACCOUNT_ID',
    'GMB_LOCATION_ID',
]

SECRET_KEYS = {
    'IG_APP_SECRET',
    'IG_USER_TOKEN',
    'META_PAGE_TOKEN',
    'META_WEBHOOK_VERIFY_TOKEN',
    'LINKEDIN_CLIENT_SECRET',
    'LINKEDIN_TOKEN',
    'GOOGLE_CLIENT_SECRET',
    'GOOGLE_REFRESH_TOKEN',
}


def to_text(html_str: str = '') -> str:
    """Converts Quill rich-text HTML into clean plain text suitable for social APIs."""
    if not html_str:
        return ''
    out = str(html_str)

    def _ol_repl(match):
        inner = match.group(1)
        items = re.findall(r'<li[^>]*>([\s\S]*?)</li>', inner, flags=re.IGNORECASE)
        return '\n' + ''.join(f'{i}. {item.strip()}\n' for i, item in enumerate(items, 1))

    def _ul_repl(match):
        inner = match.group(1)
        items = re.findall(r'<li[^>]*>([\s\S]*?)</li>', inner, flags=re.IGNORECASE)
        return '\n' + ''.join(f'• {item.strip()}\n' for item in items)

    out = re.sub(r'<ol[^>]*>([\s\S]*?)</ol>', _ol_repl, out, flags=re.IGNORECASE)
    out = re.sub(r'<ul[^>]*>([\s\S]*?)</ul>', _ul_repl, out, flags=re.IGNORECASE)
    out = re.sub(r'<li[^>]*>', '• ', out, flags=re.IGNORECASE)
    out = re.sub(r'</li>', '\n', out, flags=re.IGNORECASE)
    out = re.sub(r'<blockquote[^>]*>([\s\S]*?)</blockquote>', lambda m: f"\n> {m.group(1).strip()}\n", out, flags=re.IGNORECASE)

    def _link_repl(match):
        href = match.group(1)
        raw_label = re.sub(r'<[^>]+>', '', match.group(2))
        label = html_lib.unescape(raw_label).strip()
        if not label or label == href or href in label:
            return href
        return f'{label} ({href})'

    out = re.sub(r'<a\s+[^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', _link_repl, out, flags=re.IGNORECASE)
    out = re.sub(r'<br\s*/?>', '\n', out, flags=re.IGNORECASE)
    out = re.sub(r'</(p|div|h[1-6])>', '\n', out, flags=re.IGNORECASE)
    out = re.sub(r'<[^>]+>', '', out)

    out = html_lib.unescape(out).replace('\xa0', ' ').replace('\r\n', '\n')
    out = re.sub(r'[ \t]+\n', '\n', out)
    out = re.sub(r'\n{3,}', '\n\n', out)
    return out.strip()


def extract_metadata(html_str: str = '', text: str = '') -> dict:
    hashtags = []
    seen_tags = set()
    for match in re.finditer(r'(?:^|[\s(])(#[a-zA-Z0-9_\u00C0-\u024F\u0900-\u097F]+)', text or ''):
        tag = match.group(1).strip()
        if len(tag) > 1 and tag not in seen_tags:
            seen_tags.add(tag)
            hashtags.append(tag)

    links = []
    seen_links = set()
    for match in re.finditer(r'href="(https?://[^"]+)"', str(html_str or ''), flags=re.IGNORECASE):
        url = match.group(1)
        if url not in seen_links:
            seen_links.add(url)
            links.append(url)
    for match in re.finditer(r'https?://[^\s)<>"]+', text or '', flags=re.IGNORECASE):
        url = match.group(0).rstrip('.,;!?')
        if url not in seen_links:
            seen_links.add(url)
            links.append(url)

    return {'hashtags': hashtags, 'links': links}


def is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in ('http', 'https') and bool(parsed.netloc)
    except Exception:
        return False


def is_public_url(url: str) -> bool:
    if not is_valid_http_url(url):
        return False
    host = (urlparse(url).hostname or '').lower()
    return host not in ('localhost', '127.0.0.1', '0.0.0.0', '::1')


def validate_post(platform: str, text: str = '', has_image: bool = False, cta_url: str = '') -> list[str]:
    meta = PLATFORM_META.get(platform)
    if not meta:
        return [f'Unsupported platform: {platform}']

    clean_text = (text or '').strip()
    errs = []
    if not clean_text and not has_image:
        errs.append('Post content cannot be empty.')
    if len(clean_text) > meta['maxChars']:
        errs.append(f"Text is {len(clean_text):,} chars; {meta['name']} allows max {meta['maxChars']:,}.")
    if meta['requiresImage'] and not has_image:
        errs.append('Instagram requires an image (JPG, PNG, or WebP).')
    if meta.get('maxHashtags'):
        tags = extract_metadata('', clean_text)['hashtags']
        if len(tags) > meta['maxHashtags']:
            errs.append(f"{meta['name']} allows max {meta['maxHashtags']} hashtags (found {len(tags)}).")
    if platform == 'gmb' and cta_url and not is_valid_http_url(cta_url):
        errs.append('Google Business Profile CTA link must be a valid http(s) URL.')
    return errs


def mask_value(key: str, val: str) -> str:
    if not val:
        return ''
    if key not in SECRET_KEYS:
        return val
    if len(val) <= 4:
        return '••••'
    return '••••' + val[-4:]


def get_platform_config(env: dict) -> dict:
    mode = 'live' if env.get('PUBLISH_MODE') == 'live' else 'sandbox'
    public_base_url = env.get('PUBLIC_BASE_URL') or f"http://localhost:{env.get('PORT', '3000')}"

    platforms = {}
    for key, meta in PLATFORM_META.items():
        if key == 'instagram' and env.get('IG_USER_TOKEN'):
            missing_env = []
        elif key == 'linkedin' and env.get('LINKEDIN_TOKEN'):
            missing_env = []
        elif key == 'gmb' and env.get('GOOGLE_CLIENT_ID') and env.get('GOOGLE_CLIENT_SECRET') and env.get('GOOGLE_REFRESH_TOKEN'):
            missing_env = []
        else:
            missing_env = [k for k in meta['requiredEnv'] if not env.get(k)]
        account_name = env.get(meta['accountNameEnv']) or meta['defaultAccountName']
        raw_url = env.get(meta['accountUrlEnv']) or ''
        account_url = raw_url if is_valid_http_url(raw_url) else meta['defaultAccountUrl']
        if key == 'instagram':
            oauth_ready = bool(env.get('IG_APP_ID') and env.get('IG_APP_SECRET'))
            oauth_connected = bool(
                env.get('IG_USER_TOKEN')
                or (env.get('META_PAGE_TOKEN') and env.get('META_IG_USER_ID'))
            )
        elif key == 'linkedin':
            oauth_ready = bool(env.get('LINKEDIN_CLIENT_ID') and env.get('LINKEDIN_CLIENT_SECRET'))
            oauth_connected = bool(env.get('LINKEDIN_TOKEN'))
        elif key == 'gmb':
            oauth_ready = bool(env.get('GOOGLE_CLIENT_ID') and env.get('GOOGLE_CLIENT_SECRET'))
            oauth_connected = bool(env.get('GOOGLE_REFRESH_TOKEN'))
        else:
            oauth_ready = False
            oauth_connected = False
        platforms[key] = {
            'key': meta['key'],
            'name': meta['name'],
            'accountName': account_name,
            'accountUrl': account_url,
            'maxChars': meta['maxChars'],
            'maxHashtags': meta.get('maxHashtags'),
            'requiresImage': meta['requiresImage'],
            'configured': len(missing_env) == 0,
            'missingEnv': missing_env,
            'oauthReady': oauth_ready,
            'oauthConnected': oauth_connected,
        }

    fields = {}
    for key in CONFIGURABLE_ENV_KEYS:
        val = env.get(key) or ''
        fields[key] = {
            'isSet': bool(val),
            'isSecret': key in SECRET_KEYS,
            'preview': mask_value(key, val),
        }

    has_rw = bool(env.get('BLOB_READ_WRITE_TOKEN'))
    has_oidc = bool(env.get('VERCEL_OIDC_TOKEN') or env.get('BLOB_STORE_ID'))
    has_webhook_key = bool(env.get('BLOB_WEBHOOK_PUBLIC_KEY'))
    blob_mode = 'client' if has_rw else ('presigned' if (has_oidc and has_webhook_key) else 'none')

    return {
        'mode': mode,
        'publicBaseUrl': public_base_url,
        'isVercel': bool(env.get('VERCEL') or os.environ.get('VERCEL')),
        'blobUploadEnabled': has_rw or has_oidc,
        'blobUploadMode': blob_mode,
        'blobWebhookPublicKeySet': has_webhook_key,
        'platforms': platforms,
        'fields': fields,
    }


def _require_env(env: dict, *keys: str):
    missing = [k for k in keys if not env.get(k)]
    if missing:
        raise RuntimeError(f"Missing credentials: {', '.join(missing)}")


def _call_api(method: str, url: str, **kwargs):
    resp = requests.request(method, url, timeout=30, **kwargs)
    try:
        data = resp.json()
    except ValueError:
        data = {'raw': resp.text}

    if not resp.ok:
        err = data.get('error')
        if isinstance(err, dict):
            msg = err.get('message')
        else:
            msg = None
        msg = msg or data.get('error_description') or data.get('message') or (data.get('raw') or '')[:220] or f'HTTP {resp.status_code}'
        raise RuntimeError(msg)
    return data, resp.headers


def _get_mime(filename: str) -> str:
    ext = os.path.splitext(urlparse(filename or '').path or (filename or ''))[1].lower()
    if ext == '.png':
        return 'image/png'
    if ext == '.webp':
        return 'image/webp'
    return 'image/jpeg'


def upload_bytes_to_vercel_blob(pathname: str, data: bytes, content_type: str, token: str) -> str:
    """Uploads raw image bytes directly to Vercel Blob public storage and returns its HTTPS URL."""
    safe_path = re.sub(r'[^a-zA-Z0-9._/-]', '_', pathname.lstrip('/')) or f'media/{int(time.time() * 1000)}.jpg'
    resp = requests.put(
        f'https://blob.vercel-storage.com/{safe_path}',
        headers={
            'Authorization': f'Bearer {token}',
            'x-api-version': '7',
            'x-add-random-suffix': '1',
            'content-type': content_type or 'image/jpeg',
        },
        data=data,
        timeout=30,
    )
    try:
        payload = resp.json()
    except ValueError:
        payload = {'raw': resp.text}
    if not resp.ok or not payload.get('url'):
        raise RuntimeError(payload.get('error', {}).get('message') if isinstance(payload.get('error'), dict) else (payload.get('error') or payload.get('raw') or f'Vercel Blob upload failed (HTTP {resp.status_code})'))
    return payload['url']


def _load_image_bytes(post: dict) -> tuple[bytes, str]:
    """Reads attached image bytes from local disk or fetches them from the public image URL."""
    image_file = post.get('image_file')
    upload_dir = post.get('upload_dir')
    if image_file and upload_dir:
        file_path = os.path.join(upload_dir, os.path.basename(image_file))
        if os.path.isfile(file_path):
            with open(file_path, 'rb') as f:
                return f.read(), _get_mime(image_file)

    image_url = post.get('image_url')
    if image_url and is_valid_http_url(image_url):
        resp = requests.get(image_url, timeout=30)
        if not resp.ok:
            raise RuntimeError(f'Could not download uploaded image from {image_url} (HTTP {resp.status_code}).')
        ctype = (resp.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        return resp.content, ctype or _get_mime(image_url)

    raise RuntimeError('Uploaded image bytes could not be found. Please re-upload the image.')


def _resolve_facebook_page_token(page_id: str, token: str) -> str | None:
    """If the caller supplied a User Token instead of a Page Token, look up the Page Access Token."""
    try:
        info, _ = _call_api(
            'GET',
            f'https://graph.facebook.com/v21.0/{page_id}',
            params={'fields': 'access_token', 'access_token': token},
        )
        if info.get('access_token') and info['access_token'] != token:
            return info['access_token']
    except Exception:
        pass
    try:
        accts, _ = _call_api(
            'GET',
            'https://graph.facebook.com/v21.0/me/accounts',
            params={'fields': 'id,access_token', 'access_token': token},
        )
        for row in accts.get('data') or []:
            if str(row.get('id')) == str(page_id) and row.get('access_token') and row['access_token'] != token:
                return row['access_token']
    except Exception:
        pass
    return None


def _publish_facebook(post: dict, env: dict) -> dict:
    _require_env(env, 'META_PAGE_ID', 'META_PAGE_TOKEN')
    page_id = env['META_PAGE_ID']
    base = f'https://graph.facebook.com/v21.0/{page_id}'
    text = post.get('text', '')
    image_file = post.get('image_file')
    image_url = post.get('image_url')

    def _dispatch(token: str) -> dict:
        if image_url or image_file:
            if image_url and is_public_url(image_url):
                data, _ = _call_api('POST', f'{base}/photos', data={
                    'url': image_url,
                    'caption': text,
                    'access_token': token,
                })
            else:
                img_bytes, mime = _load_image_bytes(post)
                fname = image_file or os.path.basename(urlparse(image_url or '').path) or 'image.jpg'
                data, _ = _call_api(
                    'POST',
                    f'{base}/photos',
                    data={'caption': text, 'access_token': token},
                    files={'source': (fname, img_bytes, mime)},
                )
            post_id = data.get('post_id') or data.get('id')
            return {'id': post_id, 'url': f'https://www.facebook.com/{post_id}'}

        data, _ = _call_api('POST', f'{base}/feed', data={
            'message': text,
            'access_token': token,
        })
        post_id = data.get('post_id') or data.get('id')
        return {'id': post_id, 'url': f'https://www.facebook.com/{post_id}'}

    try:
        return _dispatch(env['META_PAGE_TOKEN'])
    except RuntimeError as exc:
        msg = str(exc)
        if '(#283)' in msg or '(#200)' in msg or 'Permissions error' in msg:
            page_token = _resolve_facebook_page_token(page_id, env['META_PAGE_TOKEN'])
            if page_token:
                return _dispatch(page_token)
            raise RuntimeError(
                f'{msg} — In Graph API Explorer, add pages_manage_metadata + pages_manage_posts + pages_read_engagement + pages_show_list, '
                'generate token, then switch "User or Page" to your Socia Page and paste its Page Access Token into META_PAGE_TOKEN.'
            ) from exc
        raise


def _convert_to_jpeg_bytes(raw_bytes: bytes) -> bytes:
    from PIL import Image

    with Image.open(io.BytesIO(raw_bytes)) as img:
        if img.mode in ('RGBA', 'LA', 'P'):
            bg = Image.new('RGB', img.size, (255, 255, 255))
            rgba = img.convert('RGBA')
            bg.paste(rgba, mask=rgba.split()[3])
            rgb = bg
        else:
            rgb = img.convert('RGB')
        out = io.BytesIO()
        rgb.save(out, format='JPEG', quality=92)
        return out.getvalue()


def _ensure_jpeg_for_instagram(post: dict, base_url: str, env: dict | None = None) -> str:
    """Instagram Graph API requires JPEG for feed photo URLs; converts PNG/WebP if needed."""
    image_file = post.get('image_file') or ''
    image_url = post.get('image_url') or ''
    ext = os.path.splitext(urlparse(image_url).path or image_file)[1].lower()
    if ext in ('.jpg', '.jpeg'):
        return image_url

    upload_dir = post.get('upload_dir')
    if image_file and upload_dir and base_url:
        src_path = os.path.join(upload_dir, os.path.basename(image_file))
        if os.path.isfile(src_path):
            jpg_name = f"{os.path.splitext(os.path.basename(image_file))[0]}-ig.jpg"
            jpg_path = os.path.join(upload_dir, jpg_name)
            try:
                with open(src_path, 'rb') as f:
                    jpg_bytes = _convert_to_jpeg_bytes(f.read())
                with open(jpg_path, 'wb') as out:
                    out.write(jpg_bytes)
                return f"{base_url.rstrip('/')}/uploads/{jpg_name}"
            except Exception:
                return image_url

    blob_token = (env or {}).get('BLOB_READ_WRITE_TOKEN')
    if image_url and is_public_url(image_url) and blob_token:
        try:
            raw_bytes, _ = _load_image_bytes(post)
            jpg_bytes = _convert_to_jpeg_bytes(raw_bytes)
            stem = os.path.splitext(os.path.basename(urlparse(image_url).path) or 'image')[0]
            return upload_bytes_to_vercel_blob(f'media/{stem}-ig.jpg', jpg_bytes, 'image/jpeg', blob_token)
        except Exception:
            return image_url

    return image_url


def _resolve_ig_user_id_from_page(page_id: str, token: str) -> tuple[str | None, str, str | None]:
    """Looks up an Instagram Business/Creator account linked to META_PAGE_ID when META_IG_USER_ID is omitted."""
    last_err = None
    tried = set()
    candidates = [token]

    for tok in candidates:
        if not tok or tok in tried:
            continue
        tried.add(tok)
        try:
            info, _ = _call_api(
                'GET',
                f'https://graph.facebook.com/v21.0/{page_id}',
                params={'fields': 'instagram_business_account,connected_instagram_account', 'access_token': tok},
            )
            ig_acc = info.get('instagram_business_account') or info.get('connected_instagram_account') or {}
            if ig_acc.get('id'):
                return str(ig_acc['id']), tok, None
        except Exception as exc:
            last_err = str(exc)

        if tok == token:
            page_tok = _resolve_facebook_page_token(page_id, token)
            if page_tok and page_tok not in tried:
                candidates.append(page_tok)

    return None, token, last_err


def _resolve_ig_login_user_id(token: str) -> str:
    """Resolves the Instagram Business/Creator user_id from a standalone IG_USER_TOKEN."""
    info, _ = _call_api(
        'GET',
        'https://graph.instagram.com/v21.0/me',
        params={'fields': 'user_id,username', 'access_token': token},
    )
    uid = info.get('user_id') or info.get('id')
    if not uid:
        raise RuntimeError('Could not detect Instagram User ID from IG_USER_TOKEN. Reconnect Login with Instagram.')
    return str(uid)


def _publish_instagram(post: dict, env: dict) -> dict:
    if env.get('IG_USER_TOKEN'):
        token = env['IG_USER_TOKEN']
        ig_user_id = env.get('IG_LOGIN_USER_ID') or _resolve_ig_login_user_id(token)
        graph_host = 'https://graph.instagram.com/v21.0'
    else:
        token = env.get('META_PAGE_TOKEN')
        ig_user_id = env.get('META_IG_USER_ID')
        lookup_err = None
        if not ig_user_id and env.get('META_PAGE_ID') and token:
            ig_user_id, token, lookup_err = _resolve_ig_user_id_from_page(env['META_PAGE_ID'], token)
        if not ig_user_id or not token:
            missing = []
            if not ig_user_id:
                missing.append('META_IG_USER_ID')
            if not token:
                missing.append('META_PAGE_TOKEN')
            hint = ''
            if not ig_user_id and env.get('META_PAGE_ID') and token:
                detail = lookup_err or f'Facebook Page {env["META_PAGE_ID"]} returned no linked Instagram Business/Creator account'
                hint = f' ({detail})'
            raise RuntimeError(f"Missing credentials: {', '.join(missing)}{hint}")
        graph_host = 'https://graph.facebook.com/v21.0'

    image_url = post.get('image_url')
    if not image_url or not is_public_url(image_url):
        raise RuntimeError(
            'Instagram API requires a publicly reachable HTTPS image URL (upload via Vercel Blob or configure PUBLIC_BASE_URL).'
        )

    base_public = image_url.rsplit('/uploads/', 1)[0] if '/uploads/' in image_url else ''
    image_url = _ensure_jpeg_for_instagram(post, base_public, env)

    base = f'{graph_host}/{ig_user_id}'
    container, _ = _call_api('POST', f'{base}/media', data={
        'image_url': image_url,
        'caption': post.get('text', ''),
        'access_token': token,
    })
    creation_id = container['id']

    for _ in range(6):
        status_data, _ = _call_api(
            'GET',
            f'{graph_host}/{creation_id}',
            params={'fields': 'status_code,status', 'access_token': token},
        )
        code = status_data.get('status_code')
        if not code or code in ('FINISHED', 'PUBLISHED'):
            break
        if code in ('ERROR', 'EXPIRED'):
            raise RuntimeError(f"Instagram media container failed ({code}): {status_data.get('status', 'invalid media')}")
        time.sleep(1.5)

    published, _ = _call_api('POST', f'{base}/media_publish', data={
        'creation_id': creation_id,
        'access_token': token,
    })
    media_id = published['id']

    permalink = env.get('IG_ACCOUNT_URL') if is_valid_http_url(env.get('IG_ACCOUNT_URL') or '') else 'https://www.instagram.com/'
    try:
        info, _ = _call_api(
            'GET',
            f'{graph_host}/{media_id}',
            params={'fields': 'permalink', 'access_token': token},
        )
        if info.get('permalink'):
            permalink = info['permalink']
    except Exception:
        pass

    return {'id': media_id, 'url': permalink}


def resolve_linkedin_author_urn(token: str) -> tuple[str | None, str | None]:
    """Resolves the LinkedIn member Author URN and display name from an OAuth Bearer token."""
    headers = {'Authorization': f'Bearer {token}'}
    try:
        info, _ = _call_api('GET', 'https://api.linkedin.com/v2/userinfo', headers=headers)
        if info.get('sub'):
            return f"urn:li:person:{info['sub']}", info.get('name') or info.get('email')
    except Exception:
        pass
    try:
        me, _ = _call_api('GET', 'https://api.linkedin.com/v2/me', headers=headers)
        if me.get('id'):
            full = ' '.join(p for p in [me.get('localizedFirstName'), me.get('localizedLastName')] if p).strip()
            return f"urn:li:person:{me['id']}", full or None
    except Exception:
        pass
    return None, None


def resolve_gmb_account_and_location(access_token: str) -> tuple[str | None, str | None, str | None]:
    """Resolves the first GMB Account ID, Location ID, and storefront title using an access token."""
    headers = {'Authorization': f'Bearer {access_token}'}
    acc_data, _ = _call_api(
        'GET',
        'https://mybusinessaccountmanagement.googleapis.com/v1/accounts',
        headers=headers,
    )
    accounts = acc_data.get('accounts') or []
    if not accounts:
        return None, None, None
    acc_name = accounts[0].get('name') or ''
    acc_id = acc_name.split('/')[-1] if acc_name else None
    if not acc_id:
        return None, None, None

    loc_data, _ = _call_api(
        'GET',
        f'https://mybusinessbusinessinformation.googleapis.com/v1/accounts/{acc_id}/locations',
        headers=headers,
        params={'readMask': 'name,title'},
    )
    locations = loc_data.get('locations') or []
    if not locations:
        return acc_id, None, accounts[0].get('accountName')
    loc_name = locations[0].get('name') or ''
    loc_id = loc_name.split('/')[-1] if loc_name else None
    return acc_id, loc_id, locations[0].get('title') or accounts[0].get('accountName')


def _publish_linkedin(post: dict, env: dict) -> dict:
    _require_env(env, 'LINKEDIN_TOKEN')
    author_urn = env.get('LINKEDIN_AUTHOR_URN')
    if not author_urn:
        author_urn, _ = resolve_linkedin_author_urn(env['LINKEDIN_TOKEN'])
    if not author_urn:
        raise RuntimeError(
            'Missing LINKEDIN_AUTHOR_URN and could not auto-detect it from LINKEDIN_TOKEN (ensure openid/profile scope or paste urn:li:person:... manually).'
        )

    headers = {
        'Authorization': f"Bearer {env['LINKEDIN_TOKEN']}",
        'Linkedin-Version': env.get('LINKEDIN_VERSION') or '202511',
        'X-Restli-Protocol-Version': '2.0.0',
        'Content-Type': 'application/json',
    }

    media_urn = None
    image_file = post.get('image_file')
    image_url = post.get('image_url')
    if image_url or image_file:
        init_data, _ = _call_api(
            'POST',
            'https://api.linkedin.com/rest/images?action=initializeUpload',
            headers=headers,
            json={'initializeUploadRequest': {'owner': author_urn}},
        )
        upload_url = init_data['value']['uploadUrl']
        media_urn = init_data['value']['image']
        img_bytes, img_mime = _load_image_bytes(post)
        _call_api(
            'PUT',
            upload_url,
            headers={'Authorization': headers['Authorization'], 'Content-Type': img_mime},
            data=img_bytes,
        )

    payload = {
        'author': author_urn,
        'commentary': post.get('text', ''),
        'visibility': 'PUBLIC',
        'distribution': {
            'feedDistribution': 'MAIN_FEED',
            'targetEntities': [],
            'thirdPartyDistributionChannels': [],
        },
        'lifecycleState': 'PUBLISHED',
        'isReshareDisabledByAuthor': False,
    }
    if media_urn:
        payload['content'] = {'media': {'id': media_urn}}

    _, resp_headers = _call_api('POST', 'https://api.linkedin.com/rest/posts', headers=headers, json=payload)
    post_id = resp_headers.get('x-restli-id') or f'urn:li:share:{int(time.time() * 1000)}'
    return {'id': post_id, 'url': f'https://www.linkedin.com/feed/update/{quote(post_id, safe="")}'}


def _publish_gmb(post: dict, env: dict) -> dict:
    _require_env(env, 'GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'GOOGLE_REFRESH_TOKEN')
    image_url = post.get('image_url')
    if image_url and not is_public_url(image_url):
        raise RuntimeError(
            'Google Business Profile API requires a publicly reachable PUBLIC_BASE_URL to fetch attached images.'
        )

    tok_data, _ = _call_api('POST', 'https://oauth2.googleapis.com/token', data={
        'client_id': env['GOOGLE_CLIENT_ID'],
        'client_secret': env['GOOGLE_CLIENT_SECRET'],
        'refresh_token': env['GOOGLE_REFRESH_TOKEN'],
        'grant_type': 'refresh_token',
    })
    access_token = tok_data['access_token']

    account_id = env.get('GMB_ACCOUNT_ID')
    location_id = env.get('GMB_LOCATION_ID')
    if not account_id or not location_id:
        auto_acc, auto_loc, _ = resolve_gmb_account_and_location(access_token)
        account_id = account_id or auto_acc
        location_id = location_id or auto_loc
    if not account_id or not location_id:
        raise RuntimeError(
            'Missing GMB_ACCOUNT_ID / GMB_LOCATION_ID and no Google Business Profile location was found for this Google account.'
        )

    body = {
        'languageCode': 'en',
        'summary': post.get('text', ''),
        'topicType': 'STANDARD',
    }
    cta_url = post.get('cta_url')
    cta_type = post.get('cta_type')
    if cta_url and is_valid_http_url(cta_url):
        body['callToAction'] = {
            'actionType': cta_type if cta_type in GMB_CTA_TYPES else 'LEARN_MORE',
            'url': cta_url,
        }
    if image_url:
        body['media'] = [{'mediaFormat': 'PHOTO', 'sourceUrl': image_url}]

    endpoint = (
        f'https://mybusiness.googleapis.com/v4/accounts/{account_id}'
        f'/locations/{location_id}/localPosts'
    )
    data, _ = _call_api(
        'POST',
        endpoint,
        headers={'Authorization': f'Bearer {access_token}', 'Content-Type': 'application/json'},
        json=body,
    )
    fallback_url = env.get('GMB_ACCOUNT_URL') if is_valid_http_url(env.get('GMB_ACCOUNT_URL') or '') else 'https://business.google.com/'
    return {'id': data.get('name'), 'url': data.get('searchUrl') or fallback_url}


LIVE_ADAPTERS = {
    'facebook': _publish_facebook,
    'instagram': _publish_instagram,
    'linkedin': _publish_linkedin,
    'gmb': _publish_gmb,
}


def _sandbox_publish(platform: str, post: dict, env: dict) -> dict:
    time.sleep(0.25 + random.random() * 0.35)
    fail_list = post.get('simulate_failures') or []
    if platform in fail_list or re.search(r'\bFAIL\b', post.get('text') or ''):
        raise RuntimeError(
            f"Simulated {PLATFORM_META[platform]['name']} API error (code 190: authorization token invalid or expired)"
        )
    meta = PLATFORM_META[platform]
    raw_url = env.get(meta['accountUrlEnv']) or ''
    account_url = raw_url if is_valid_http_url(raw_url) else meta['defaultAccountUrl']
    ext_id = f"{platform}_sim_{int(time.time() * 1000)}_{random.randint(100, 999)}"
    return {'id': ext_id, 'url': account_url}


def publish(platform: str, post: dict, env: dict) -> dict:
    if env.get('PUBLISH_MODE') == 'live':
        return LIVE_ADAPTERS[platform](post, env)
    return _sandbox_publish(platform, post, env)
