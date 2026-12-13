import asyncio
import io
import json
import re
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from app import create_app
from immich import ROOT, images_from, install, ImmichClient


COLLECTION = ROOT + '/account|albums|album'
PHOTO = COLLECTION + '|asset|photo.jpg|image/jpeg'
VIDEO = COLLECTION + '|video|clip.mp4|video/mp4'


def item(ident, mime, title):
    return dict(media_content_id=ident, media_content_type=mime, title=title, can_expand=False)


class ImmichTests(unittest.IsolatedAsyncioTestCase):
    def test_filter_and_limit(self):
        children = [item(VIDEO, 'video/mp4', 'Video'), item(PHOTO, 'image/jpeg', 'Photo'),
                    item('media-source://other/photo', 'image/jpeg', 'Other'),
                    item(PHOTO, 'image/jpeg', 'Duplicate')]
        self.assertEqual(images_from({'children': children}, 100), {PHOTO: 'Photo'})
        self.assertEqual(len(images_from({'children': children + [
            item(PHOTO + '2', 'image/jpeg', 'Another')]}, 1)), 1)

    async def test_immich_under_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            async with TestClient(TestServer(create_app(True, tmp))) as client:
                sources = await (await client.get('/sources')).text()
                self.assertIn('id="immich"', sources)
                self.assertIn('href="./immich">Manage Immich subscriptions', sources)
                self.assertNotIn('<a href="./immich">Immich</a></nav>', sources)
                page = await (await client.get('/immich')).text()
                self.assertIn('href="./sources" aria-current="page"', page)
                self.assertIn('href="./sources#immich">Back to sources', page)
                self.assertNotIn('href="./immich" aria-current="page"', page)

    async def test_reject_unexpected_media_path(self):
        client = ImmichClient(None, None)

        async def command(kind, **params):
            return {'url': 'https://example.com/api/config'}

        client.command = command
        with self.assertRaisesRegex(ValueError, 'Unsupported Immich media URL'):
            await client.download(PHOTO)

    async def test_cached_subscription_is_delivered_and_retained_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            key = 'a' * 32
            state_path = data/'immich-subscriptions.json'
            state_path.write_text(json.dumps({key: dict(source=COLLECTION, name='Photos', limit=100, files={})}))
            buf = io.BytesIO()
            Image.new('RGB', (40, 30), 'blue').save(buf, format='JPEG')
            raw = buf.getvalue()
            downloads = []
            failure = False

            class FakeClient:
                async def browse(self, ident):
                    if failure:
                        raise ValueError('Unavailable')
                    return {'title': 'Photos', 'children': [item(PHOTO, 'image/jpeg', 'Photo'),
                                                            item(VIDEO, 'video/mp4', 'Video')]}

                async def download(self, ident):
                    downloads.append(ident)
                    return raw

            @asynccontextmanager
            async def connect():
                yield FakeClient()

            def install_fake(*args, **kwargs):
                return install(*args, **kwargs, client_factory=connect)

            async def wait_for_status(prefix):
                for _ in range(300):
                    cfg = json.loads(state_path.read_text())[key]
                    if cfg.get('status', '').startswith(prefix):
                        return cfg
                    await asyncio.sleep(.02)
                self.fail('Timed out waiting for subscription status')

            with patch('app.install_immich', install_fake):
                app = create_app(True, tmp, media_root=data/'media')
            async with TestClient(TestServer(app)) as client:
                cfg = await wait_for_status('1 images cached')
                image = cfg['files'][PHOTO]['id']
                self.assertEqual(downloads, [PHOTO])
                sources = await (await client.get('/sources')).text()
                self.assertIn('Photos</a>', sources)
                self.assertIn('Automatic sync: hourly', sources)
                self.assertIn(f'./immich/{key}/delete', sources)
                self.assertIn(f'./immich/{key}/refresh', sources)
                self.assertIn(f'./immich?view={key}', sources)
                from urllib.parse import quote
                page = await (await client.get('/immich?source=' + quote(COLLECTION, safe=''))).text()
                self.assertIn('Already subscribed.', page)
                self.assertNotIn('Subscribe to collection</button>', page)
                preview = await (await client.get(f'/immich?view={key}')).text()
                self.assertIn(f'./wallpapers/{image}/thumb.jpg', preview)
                csrf = re.search(r'name="csrf" value="([^"]+)"', await (await client.get('/')).text())[1]
                token = (await (await client.post('/pairing', data={'csrf': csrf})).json())['token']
                self.assertEqual((await client.post('/api/v1/pair', json=dict(id='p4', name='P4', model='p4',
                    firmware='test', width=1280, height=800, pairing_token=token))).status, 201)
                response = await client.post('/galleries/create', data={'csrf': csrf, 'name': 'Photos'}, allow_redirects=False)
                gid = response.headers['Location'].split('=')[-1]
                response = await client.post(f'/galleries/{gid}/save', data=dict(csrf=csrf, name='Photos',
                    devices='p4', media_folders=key, usage='2'), allow_redirects=False)
                self.assertEqual(response.status, 303)
                manifest = await (await client.get('/api/v1/galleries/devices/p4')).json()
                self.assertEqual(manifest['images'], [image])
                self.assertEqual((await client.get(f'/wallpapers/{image}/p4.jpg')).status, 200)
                failure = True
                self.assertEqual((await client.post(f'/immich/{key}/refresh', data={'csrf': csrf},
                    allow_redirects=False)).status, 303)
                cfg = await wait_for_status('Immich unavailable')
                self.assertEqual(cfg['files'][PHOTO]['id'], image)
                self.assertTrue((data/'wallpapers'/image/'meta.json').is_file())
                self.assertEqual((await (await client.get('/api/v1/galleries/devices/p4')).json())['images'], [image])
                response = await client.post(f'/immich/{key}/delete',
                    data={'csrf': csrf, 'return_to': 'sources'}, allow_redirects=False)
                self.assertEqual(response.status, 303)
                self.assertEqual(response.headers['Location'], '../../sources#immich')
                self.assertNotIn(key, json.loads(state_path.read_text()))
                self.assertEqual((await (await client.get('/api/v1/galleries/devices/p4')).json())['images'], [])
