import re
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from aiohttp.test_utils import TestClient, TestServer
from app import create_app

class BrandingTests(unittest.IsolatedAsyncioTestCase):
    async def test_brand_and_gallery_editor(self):
        with tempfile.TemporaryDirectory() as data:
            async with TestClient(TestServer(create_app(True, data))) as client:
                response = await client.get('/')
                page = await response.text()
                self.assertIn('tactula-mark.svg', page)
                mark = await client.get('/tactula-mark.svg')
                self.assertEqual(mark.status, 200)
                self.assertEqual(mark.content_type, 'image/svg+xml')
                csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
                created = await client.post('/galleries/create', data={'csrf': csrf, 'name': 'Test'}, allow_redirects=False)
                self.assertEqual(created.status, 303)
                gid = created.headers['Location'].split('=')[-1]
                editor = await (await client.get('/galleries?gallery=' + gid)).text()
                for control in ('gallery-search', 'gallery-selected', 'gallery-count', 'gallery-image-grid', 'gallery-pagination'):
                    self.assertIn('id="' + control + '"', editor)
                self.assertIn('Save gallery', editor)

    def test_store_assets(self):
        root = Path(__file__).resolve().parents[1]
        for name in ('icon.png', 'logo.png'):
            with Image.open(root / name) as image:
                self.assertEqual(image.format, 'PNG')
                self.assertGreaterEqual(image.width, 128)
                if name == 'icon.png':
                    self.assertEqual(image.size, (128, 128))
                image.verify()
