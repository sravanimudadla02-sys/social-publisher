import io
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from PIL import Image

from server.app import create_app
from server.db import get_default_db_path
from server.publishers import (
    _ensure_jpeg_for_instagram,
    _publish_facebook,
    _publish_gmb,
    _publish_instagram,
    _publish_linkedin,
    extract_metadata,
    get_platform_config,
    to_text,
    validate_post,
)


class PublishersUnitTest(unittest.TestCase):
    def test_to_text_preserves_lists_links_and_entities(self):
        html = (
            '<h2>🔥 Flash Sale!</h2><p>Save 25% &amp; enjoy:</p>'
            '<ol><li>Fast shipping</li><li>Free returns</li></ol>'
            '<ul><li>Valid today</li></ul>'
            '<p><a href="https://example.com/shop">Shop Now</a> #Sale</p>'
        )
        txt = to_text(html)
        self.assertIn('🔥 Flash Sale!', txt)
        self.assertIn('Save 25% & enjoy:', txt)
        self.assertIn('1. Fast shipping', txt)
        self.assertIn('2. Free returns', txt)
        self.assertIn('• Valid today', txt)
        self.assertIn('Shop Now (https://example.com/shop) #Sale', txt)

    def test_extract_metadata_unique_hashtags_and_links(self):
        html = '<p>Visit <a href="https://example.com/diwali">here</a> #Diwali #Festive #Diwali</p>'
        text = to_text(html)
        meta = extract_metadata(html, text)
        self.assertEqual(meta['hashtags'], ['#Diwali', '#Festive'])
        self.assertEqual(meta['links'], ['https://example.com/diwali'])

    def test_validate_post_rules(self):
        self.assertEqual(
            validate_post('instagram', text='Happy Diwali!', has_image=False),
            ['Instagram requires an image (JPG, PNG, or WebP).'],
        )
        many_tags = ' '.join(f'#tag{i}' for i in range(31))
        ig_errs = validate_post('instagram', text=many_tags, has_image=True)
        self.assertEqual(len(ig_errs), 1)
        self.assertIn('max 30 hashtags', ig_errs[0])

        gmb_errs = validate_post('gmb', text='a' * 1501, has_image=False)
        self.assertEqual(len(gmb_errs), 1)
        self.assertIn('1,500', gmb_errs[0])

    def test_get_platform_config_masks_secrets(self):
        cfg = get_platform_config({
            'PUBLISH_MODE': 'live',
            'META_PAGE_ID': '123',
            'META_PAGE_TOKEN': 'secret_tok_9876',
        })
        self.assertEqual(cfg['mode'], 'live')
        self.assertTrue(cfg['platforms']['facebook']['configured'])
        self.assertFalse(cfg['platforms']['instagram']['configured'])
        self.assertEqual(cfg['platforms']['instagram']['missingEnv'], ['META_IG_USER_ID'])
        self.assertEqual(cfg['fields']['META_PAGE_TOKEN']['preview'], '••••9876')
        self.assertNotIn('secret_tok_9876', json.dumps(cfg))

    def test_ensure_jpeg_for_instagram_converts_png(self):
        tmp_dir = tempfile.mkdtemp(prefix='ig-jpg-')
        try:
            png_path = os.path.join(tmp_dir, 'sample.png')
            Image.new('RGBA', (16, 16), (255, 0, 0, 128)).save(png_path, format='PNG')
            converted_url = _ensure_jpeg_for_instagram(
                {'image_file': 'sample.png', 'image_url': 'https://demo.example.com/uploads/sample.png', 'upload_dir': tmp_dir},
                'https://demo.example.com',
            )
            self.assertEqual(converted_url, 'https://demo.example.com/uploads/sample-ig.jpg')
            self.assertTrue(os.path.exists(os.path.join(tmp_dir, 'sample-ig.jpg')))
        finally:
            for name in os.listdir(tmp_dir):
                os.remove(os.path.join(tmp_dir, name))
            os.rmdir(tmp_dir)

    def test_vercel_env_uses_writable_temp_db_path(self):
        prev = os.environ.get('VERCEL')
        os.environ['VERCEL'] = '1'
        try:
            db_path = get_default_db_path()
            self.assertIn('social_publisher.db', db_path)
            self.assertNotIn(os.path.join('server', 'data.db'), db_path)
        finally:
            if prev is None:
                os.environ.pop('VERCEL', None)
            else:
                os.environ['VERCEL'] = prev


class FlaskApiIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix='social-pub-py-')
        self.fail_instagram = True

        def fake_publish(platform, post, env):
            if platform == 'instagram' and self.fail_instagram:
                raise RuntimeError('Instagram temporary outage')
            return {'id': f'{platform}_123', 'url': f'https://social.example/{platform}/123'}

        self.app = create_app({
            'db_path': ':memory:',
            'upload_dir': self.tmp_dir,
            'env': {'PORT': '3000', 'PUBLISH_MODE': 'sandbox'},
            'publish_fn': fake_publish,
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.extensions['db'].close()
        for name in os.listdir(self.tmp_dir):
            os.remove(os.path.join(self.tmp_dir, name))
        os.rmdir(self.tmp_dir)

    def test_health_config_templates_and_draft_lifecycle(self):
        health = self.client.get('/api/health').get_json()
        self.assertTrue(health['ok'])
        self.assertEqual(health['database'], 'connected')
        self.assertEqual(health['driver'], 'python-sqlite3')
        self.assertEqual(health['counts']['templates'], 4)

        cfg_res = self.client.put('/api/config', json={
            'mode': 'live',
            'publicBaseUrl': 'https://demo.example.com',
            'values': {
                'IG_ACCOUNT_NAME': '@mybrand_ig',
                'IG_ACCOUNT_URL': 'https://www.instagram.com/mybrand_ig/',
                'META_PAGE_ID': 'page_999',
                'META_PAGE_TOKEN': 'super_secret_token_1234',
            },
        })
        self.assertEqual(cfg_res.status_code, 200)
        cfg = cfg_res.get_json()
        self.assertEqual(cfg['mode'], 'live')
        self.assertEqual(cfg['platforms']['instagram']['accountName'], '@mybrand_ig')
        self.assertEqual(cfg['platforms']['instagram']['accountUrl'], 'https://www.instagram.com/mybrand_ig/')
        self.assertTrue(cfg['platforms']['facebook']['configured'])
        self.assertEqual(cfg['fields']['META_PAGE_TOKEN']['preview'], '••••1234')
        self.assertNotIn('super_secret_token_1234', json.dumps(cfg))

        # Custom template create & delete
        tpl_res = self.client.post('/api/templates', json={
            'name': 'Custom Eid Offer',
            'category': 'festival',
            'html': '<p>Eid Mubarak! #Eid</p>',
        })
        self.assertEqual(tpl_res.status_code, 201)
        tpl = tpl_res.get_json()
        self.assertEqual(tpl['is_default'], 0)
        self.assertEqual(len(self.client.get('/api/templates').get_json()), 5)
        self.assertEqual(self.client.delete(f"/api/templates/{tpl['id']}").status_code, 200)

        # Save draft and promote to published
        draft_res = self.client.post('/api/drafts', json={
            'category': 'announcement',
            'html': '<p>Draft announcement #News</p>',
        })
        self.assertEqual(draft_res.status_code, 201)
        draft = draft_res.get_json()
        self.assertEqual(draft['post_status'], 'draft')
        self.assertEqual(len(self.client.get('/api/posts?postStatus=draft').get_json()), 1)

        pub_res = self.client.post('/api/publish', json={
            'draftId': draft['id'],
            'category': 'announcement',
            'html': '<p>Final announcement #News</p>',
            'platforms': ['linkedin'],
        })
        self.assertEqual(pub_res.status_code, 200)
        published = pub_res.get_json()
        self.assertEqual(published['id'], draft['id'])
        self.assertEqual(published['post_status'], 'published')
        self.assertEqual(published['results'][0]['status'], 'success')

    def test_upload_publish_partial_failure_retry_and_history(self):
        up_res = self.client.post(
            '/api/upload',
            data={'image': (io.BytesIO(b'fake-png-bytes'), 'banner.png', 'image/png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(up_res.status_code, 200)
        uploaded = up_res.get_json()
        self.assertTrue(uploaded['file'])

        pub_res = self.client.post('/api/publish', json={
            'category': 'festival',
            'html': '<p>Happy Diwali! ✨ #Diwali #FestivalWishes</p>',
            'image': uploaded['file'],
            'imageOriginalName': 'banner.png',
            'ctaType': 'LEARN_MORE',
            'ctaUrl': 'https://example.com/diwali',
            'platforms': ['instagram', 'facebook', 'gmb', 'linkedin'],
        })
        self.assertEqual(pub_res.status_code, 200)
        post = pub_res.get_json()
        self.assertEqual(post['category'], 'festival')
        self.assertEqual(len(post['results']), 4)

        by_plat = {r['platform']: r for r in post['results']}
        self.assertEqual(by_plat['instagram']['status'], 'failed')
        self.assertEqual(by_plat['facebook']['status'], 'success')
        self.assertEqual(by_plat['gmb']['status'], 'success')
        self.assertEqual(by_plat['linkedin']['status'], 'success')

        self.fail_instagram = False
        retry_res = self.client.post(f"/api/posts/{post['id']}/retry", json={'platform': 'instagram'})
        self.assertEqual(retry_res.status_code, 200)
        retried = retry_res.get_json()
        ig_after = next(r for r in retried['results'] if r['platform'] == 'instagram')
        self.assertEqual(ig_after['status'], 'success')
        self.assertEqual(ig_after['attempts'], 2)

        hist = self.client.get('/api/posts?category=festival&q=Diwali').get_json()
        self.assertEqual(len(hist), 1)

        del_res = self.client.delete(f"/api/posts/{post['id']}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(len(self.client.get('/api/posts').get_json()), 0)

    def test_instagram_oauth_flow_and_graph_instagram_publish(self):
        self.client.put('/api/config', json={
            'values': {
                'IG_APP_ID': 'ig_app_123',
                'IG_APP_SECRET': 'ig_secret_456',
            },
        })

        start_res = self.client.get('/auth/instagram/start')
        self.assertEqual(start_res.status_code, 302)
        loc = urlparse(start_res.headers['Location'])
        self.assertEqual(loc.netloc, 'api.instagram.com')
        qs = parse_qs(loc.query)
        self.assertEqual(qs['client_id'], ['ig_app_123'])
        state_val = qs['state'][0]

        short_resp = MagicMock(ok=True)
        short_resp.json.return_value = {'access_token': 'short_tok', 'user_id': '178414000999'}
        long_resp = MagicMock(ok=True)
        long_resp.json.return_value = {'access_token': 'long_tok_9876'}
        me_resp = MagicMock(ok=True)
        me_resp.json.return_value = {'user_id': '178414000999', 'username': 'myshop_ig'}

        with patch('server.app.requests.post', return_value=short_resp), \
             patch('server.app.requests.get', side_effect=[long_resp, me_resp]):
            cb_res = self.client.get(f'/auth/instagram/callback?code=auth_code_1&state={state_val}')
            self.assertEqual(cb_res.status_code, 302)
            self.assertIn('ig_connected=myshop_ig', cb_res.headers['Location'])

        cfg = self.client.get('/api/config').get_json()
        self.assertEqual(cfg['mode'], 'live')
        self.assertTrue(cfg['platforms']['instagram']['oauthConnected'])
        self.assertTrue(cfg['platforms']['instagram']['configured'])
        self.assertEqual(cfg['platforms']['instagram']['accountName'], '@myshop_ig')
        self.assertEqual(cfg['platforms']['instagram']['accountUrl'], 'https://www.instagram.com/myshop_ig/')

        # Verify _publish_instagram targets graph.instagram.com when IG_USER_TOKEN is active
        calls = []

        def fake_call_api(method, url, **kwargs):
            calls.append((method, url))
            if url.endswith('/media'):
                return {'id': 'creation_1'}, {}
            if 'creation_1' in url:
                return {'status_code': 'FINISHED'}, {}
            if url.endswith('/media_publish'):
                return {'id': 'media_99'}, {}
            return {'permalink': 'https://www.instagram.com/p/demo/'}, {}

        with patch('server.publishers._call_api', side_effect=fake_call_api):
            res = _publish_instagram(
                {'text': 'Hello IG', 'image_url': 'https://demo.example.com/uploads/pic.jpg'},
                {'IG_USER_TOKEN': 'long_tok_9876', 'IG_LOGIN_USER_ID': '178414000999'},
            )
            self.assertEqual(res['id'], 'media_99')
            self.assertEqual(res['url'], 'https://www.instagram.com/p/demo/')
            self.assertTrue(all('graph.instagram.com' in u for _, u in calls))

    def test_instagram_unified_login_oauth_flow(self):
        self.client.put('/api/config', json={
            'values': {
                'IG_APP_ID': '2340970453411927',
                'IG_APP_SECRET': 'secret_xyz',
                'IG_CONFIG_ID': '2333616257283536',
            },
        })

        start_res = self.client.get('/auth/instagram/start')
        self.assertEqual(start_res.status_code, 302)
        loc = urlparse(start_res.headers['Location'])
        self.assertEqual(loc.netloc, 'www.facebook.com')
        qs = parse_qs(loc.query)
        self.assertEqual(qs['client_id'], ['2340970453411927'])
        self.assertEqual(qs['config_id'], ['2333616257283536'])
        state_val = qs['state'][0]

        tok_resp = MagicMock(ok=True)
        tok_resp.json.return_value = {'access_token': 'EAA_unified_tok'}
        ig_resp = MagicMock(ok=True)
        ig_resp.json.return_value = {'data': [{'id': '178414000777', 'username': 'kim__nights'}]}

        with patch('server.app.requests.get', side_effect=[tok_resp, ig_resp]):
            cb_res = self.client.get(f'/auth/instagram/callback?code=uni_code_1&state={state_val}')
            self.assertEqual(cb_res.status_code, 302)
            self.assertIn('ig_connected=kim__nights', cb_res.headers['Location'])

        cfg = self.client.get('/api/config').get_json()
        self.assertEqual(cfg['mode'], 'live')
        self.assertTrue(cfg['platforms']['instagram']['oauthConnected'])
        self.assertTrue(cfg['platforms']['instagram']['configured'])
        self.assertEqual(cfg['platforms']['instagram']['accountName'], '@kim__nights')
        self.assertEqual(cfg['platforms']['instagram']['accountUrl'], 'https://www.instagram.com/kim__nights/')
        self.assertTrue(any('sp_cfg=' in h for h in cb_res.headers.getlist('Set-Cookie')))

    def test_public_blob_url_rejected_when_temporary_and_accepted_when_https(self):
        bad_blob = self.client.post('/api/publish', json={
            'html': '<p>Hello</p>',
            'imageUrl': 'blob:https://social-publisher-amber.vercel.app/1234',
            'platforms': ['facebook'],
        })
        self.assertEqual(bad_blob.status_code, 400)

        good_url = 'https://abc123.public.blob.vercel-storage.com/media/banner.jpg'
        ok_res = self.client.post('/api/publish', json={
            'html': '<p>Banner launch! #Launch</p>',
            'imageUrl': good_url,
            'imageOriginalName': 'banner.jpg',
            'platforms': ['facebook', 'instagram', 'gmb', 'linkedin'],
        })
        self.assertEqual(ok_res.status_code, 200)
        post = ok_res.get_json()
        self.assertEqual(post['image'], good_url)
        self.assertEqual(post['imageUrl'], good_url)

    def test_all_four_live_adapters_with_public_blob_url(self):
        blob_url = 'https://abc123.public.blob.vercel-storage.com/media/promo.jpg'
        env = {
            'META_PAGE_ID': 'page_123',
            'META_PAGE_TOKEN': 'meta_tok',
            'META_IG_USER_ID': 'ig_123',
            'LINKEDIN_TOKEN': 'li_tok',
            'LINKEDIN_AUTHOR_URN': 'urn:li:person:abc',
            'GOOGLE_CLIENT_ID': 'g_cid',
            'GOOGLE_CLIENT_SECRET': 'g_csec',
            'GOOGLE_REFRESH_TOKEN': 'g_ref',
            'GMB_ACCOUNT_ID': 'acc_1',
            'GMB_LOCATION_ID': 'loc_1',
        }

        fb_calls = []

        def fake_fb(method, url, **kwargs):
            fb_calls.append((method, url, kwargs))
            return {'post_id': 'page_123_456'}, {}

        with patch('server.publishers._call_api', side_effect=fake_fb):
            fb_res = _publish_facebook({'text': 'FB Photo', 'image_url': blob_url}, env)
            self.assertEqual(fb_res['id'], 'page_123_456')
            self.assertTrue(fb_calls[0][1].endswith('/page_123/photos'))
            self.assertEqual(fb_calls[0][2]['data']['url'], blob_url)

        li_calls = []

        def fake_li(method, url, **kwargs):
            li_calls.append((method, url, kwargs))
            if 'initializeUpload' in url:
                return {'value': {'uploadUrl': 'https://li.upload/bin', 'image': 'urn:li:image:77'}}, {}
            if method == 'PUT':
                return {}, {}
            return {}, {'x-restli-id': 'urn:li:share:88'}

        img_resp = MagicMock(ok=True, content=b'jpeg-bytes', headers={'Content-Type': 'image/jpeg'})
        with patch('server.publishers.requests.get', return_value=img_resp), \
             patch('server.publishers._call_api', side_effect=fake_li):
            li_res = _publish_linkedin({'text': 'LI Photo', 'image_url': blob_url}, env)
            self.assertEqual(li_res['id'], 'urn:li:share:88')
            self.assertEqual(li_calls[1][0], 'PUT')
            self.assertEqual(li_calls[1][2]['data'], b'jpeg-bytes')
            self.assertEqual(li_calls[2][2]['json']['content']['media']['id'], 'urn:li:image:77')

        gmb_calls = []

        def fake_gmb(method, url, **kwargs):
            gmb_calls.append((method, url, kwargs))
            if 'oauth2.googleapis.com' in url:
                return {'access_token': 'g_access'}, {}
            return {'name': 'accounts/acc_1/locations/loc_1/localPosts/9', 'searchUrl': 'https://g.co/post/9'}, {}

        with patch('server.publishers._call_api', side_effect=fake_gmb):
            gmb_res = _publish_gmb(
                {'text': 'GMB Photo', 'image_url': blob_url, 'cta_type': 'SHOP', 'cta_url': 'https://example.com'},
                env,
            )
            self.assertEqual(gmb_res['url'], 'https://g.co/post/9')
            post_body = gmb_calls[1][2]['json']
            self.assertEqual(post_body['media'], [{'mediaFormat': 'PHOTO', 'sourceUrl': blob_url}])
            self.assertEqual(post_body['callToAction'], {'actionType': 'SHOP', 'url': 'https://example.com'})

    def test_facebook_user_token_falls_back_to_page_token_on_283(self):
        env = {'META_PAGE_ID': '61597137358766', 'META_PAGE_TOKEN': 'user_tok'}
        seen_tokens = []

        def fake_call(method, url, **kwargs):
            if method == 'GET' and '61597137358766' in url:
                return {'access_token': 'real_page_tok'}, {}
            seen_tokens.append(kwargs['data']['access_token'])
            if kwargs['data']['access_token'] == 'user_tok':
                raise RuntimeError('(#283) Requires pages_manage_metadata permission to manage the object')
            return {'post_id': '61597137358766_999'}, {}

        with patch('server.publishers._call_api', side_effect=fake_call):
            res = _publish_facebook({'text': 'Hello Socia'}, env)
            self.assertEqual(res['id'], '61597137358766_999')
            self.assertEqual(seen_tokens, ['user_tok', 'real_page_tok'])

    def test_instagram_auto_resolves_linked_ig_user_id_from_facebook_page(self):
        env = {'META_PAGE_ID': 'page_555', 'META_PAGE_TOKEN': 'page_tok'}

        def fake_call(method, url, **kwargs):
            if method == 'GET' and url.endswith('/page_555'):
                return {'instagram_business_account': {'id': 'ig_linked_999'}}, {}
            if url.endswith('/ig_linked_999/media'):
                return {'id': 'creation_5'}, {}
            if url.endswith('/creation_5'):
                return {'status_code': 'FINISHED'}, {}
            if url.endswith('/ig_linked_999/media_publish'):
                return {'id': 'media_5'}, {}
            return {'permalink': 'https://www.instagram.com/p/linked/'}, {}

        with patch('server.publishers._call_api', side_effect=fake_call):
            res = _publish_instagram(
                {'text': 'Linked IG post', 'image_url': 'https://demo.example.com/uploads/pic.jpg'},
                env,
            )
            self.assertEqual(res['id'], 'media_5')
            self.assertEqual(res['url'], 'https://www.instagram.com/p/linked/')

    def test_linkedin_and_gmb_oauth_and_auto_id_resolution(self):
        # LinkedIn OAuth
        self.client.put('/api/config', json={
            'values': {'LINKEDIN_CLIENT_ID': 'li_cid', 'LINKEDIN_CLIENT_SECRET': 'li_sec'},
        })
        li_start = self.client.get('/auth/linkedin/start')
        self.assertEqual(li_start.status_code, 302)
        li_state = parse_qs(urlparse(li_start.headers['Location']).query)['state'][0]

        li_tok_resp = MagicMock(ok=True)
        li_tok_resp.json.return_value = {'access_token': 'li_oauth_tok_123'}
        with patch('server.app.requests.post', return_value=li_tok_resp), \
             patch('server.app.resolve_linkedin_author_urn', return_value=('urn:li:person:auto1', 'Jane Doe')):
            li_cb = self.client.get(f'/auth/linkedin/callback?code=li_code&state={li_state}')
            self.assertEqual(li_cb.status_code, 302)
            self.assertIn('li_connected=Jane', li_cb.headers['Location'])

        # Google Business Profile OAuth
        self.client.put('/api/config', json={
            'values': {'GOOGLE_CLIENT_ID': 'g_cid', 'GOOGLE_CLIENT_SECRET': 'g_sec'},
        })
        g_start = self.client.get('/auth/google/start')
        self.assertEqual(g_start.status_code, 302)
        g_state = parse_qs(urlparse(g_start.headers['Location']).query)['state'][0]

        g_tok_resp = MagicMock(ok=True)
        g_tok_resp.json.return_value = {'access_token': 'g_acc_1', 'refresh_token': 'g_ref_tok_1'}
        with patch('server.app.requests.post', return_value=g_tok_resp), \
             patch('server.app.resolve_gmb_account_and_location', return_value=('acc_77', 'loc_88', 'My Cafe')):
            g_cb = self.client.get(f'/auth/google/callback?code=g_code&state={g_state}')
            self.assertEqual(g_cb.status_code, 302)
            self.assertIn('gmb_connected=My%20Cafe', g_cb.headers['Location'])

        cfg = self.client.get('/api/config').get_json()
        self.assertTrue(cfg['platforms']['linkedin']['oauthConnected'])
        self.assertTrue(cfg['platforms']['linkedin']['configured'])
        self.assertTrue(cfg['platforms']['gmb']['oauthConnected'])
        self.assertTrue(cfg['platforms']['gmb']['configured'])

        # Auto-resolve LinkedIn Author URN and GMB Account/Location during publish when omitted
        def fake_li_auto(method, url, **kwargs):
            if 'userinfo' in url:
                return {'sub': 'member99', 'name': 'Jane Doe'}, {}
            return {}, {'x-restli-id': 'urn:li:share:auto_1'}

        with patch('server.publishers._call_api', side_effect=fake_li_auto):
            res_li = _publish_linkedin({'text': 'Hello LinkedIn'}, {'LINKEDIN_TOKEN': 'tok_only'})
            self.assertEqual(res_li['id'], 'urn:li:share:auto_1')

        def fake_gmb_auto(method, url, **kwargs):
            if 'oauth2.googleapis.com' in url:
                return {'access_token': 'g_access'}, {}
            if 'mybusinessaccountmanagement' in url:
                return {'accounts': [{'name': 'accounts/901', 'accountName': 'My Biz'}]}, {}
            if 'mybusinessbusinessinformation' in url:
                return {'locations': [{'name': 'locations/902', 'title': 'Main Branch'}]}, {}
            self.assertIn('/accounts/901/locations/902/localPosts', url)
            return {'name': 'accounts/901/locations/902/localPosts/1', 'searchUrl': 'https://g.co/post/auto'}, {}

        with patch('server.publishers._call_api', side_effect=fake_gmb_auto):
            res_gmb = _publish_gmb(
                {'text': 'Hello GMB'},
                {'GOOGLE_CLIENT_ID': 'c', 'GOOGLE_CLIENT_SECRET': 's', 'GOOGLE_REFRESH_TOKEN': 'r'},
            )
            self.assertEqual(res_gmb['url'], 'https://g.co/post/auto')

    def test_meta_webhook_verification_and_blob_mode_detection(self):
        cfg_client = get_platform_config({'BLOB_READ_WRITE_TOKEN': 'rw_tok'})
        self.assertTrue(cfg_client['blobUploadEnabled'])
        self.assertEqual(cfg_client['blobUploadMode'], 'client')

        cfg_presigned = get_platform_config({
            'VERCEL_OIDC_TOKEN': 'oidc_tok',
            'BLOB_WEBHOOK_PUBLIC_KEY': '-----BEGIN PUBLIC KEY-----\nABC\n-----END PUBLIC KEY-----',
        })
        self.assertTrue(cfg_presigned['blobUploadEnabled'])
        self.assertEqual(cfg_presigned['blobUploadMode'], 'presigned')
        self.assertTrue(cfg_presigned['blobWebhookPublicKeySet'])

        self.client.put('/api/config', json={'values': {'META_WEBHOOK_VERIFY_TOKEN': 'verify_123'}})
        ok = self.client.get('/webhooks/meta?hub.mode=subscribe&hub.verify_token=verify_123&hub.challenge=998877')
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_data(as_text=True), '998877')

        bad = self.client.get('/webhooks/meta?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=998877')
        self.assertEqual(bad.status_code, 403)

        evt = self.client.post('/webhooks/meta', json={'object': 'instagram', 'entry': []})
        self.assertEqual(evt.status_code, 200)


if __name__ == '__main__':
    unittest.main()
