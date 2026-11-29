import unittest, tempfile, json
from aiohttp.test_utils import TestClient, TestServer
from app import create_app
from extra_sources import candidates, LABELS
from ui import PAGES

class UIAndProviders(unittest.IsolatedAsyncioTestCase):
    async def test_shared_navigation(self):
        with tempfile.TemporaryDirectory() as tmp:
            async with TestClient(TestServer(create_app(True,tmp))) as c:
                for path in ('/','/devices','/wallpapers','/galleries','/sources','/diagnostics','/media'):
                    body=await (await c.get(path)).text()
                    for _,url,name in PAGES:
                        self.assertIn(f'href="{url}"',body)
                        self.assertIn(f'>{name}</a>',body)
                    self.assertEqual(body.count('aria-current="page"'),1)
                status=await (await c.get('/api/v1/sources/status')).json()
                self.assertTrue(set(LABELS)<=status.keys())
    async def test_nasa_rss_rejects_other_hosts(self):
        async def fetch(*args,**kwargs):
            return b'<rss><channel><item><link>https://www.nasa.gov/a</link><title>Good</title><enclosure url="https://www.nasa.gov/photo.jpg"/></item><item><link>https://www.nasa.gov/b</link><enclosure url="https://example.com/photo.jpg"/></item></channel></rss>'
        result=[x async for x in candidates(None,'nasa_iotd',fetch)]
        self.assertEqual(len(result),1)
        self.assertEqual(result[0][2],'Good')
    async def test_artic_public_domain_only(self):
        async def fetch(*args,**kwargs):
            return json.dumps({'data':[{'id':1,'image_id':'a'*32,'is_public_domain':True},{'id':2,'image_id':'b'*32,'is_public_domain':False}]}).encode()
        result=[x async for x in candidates(None,'artic',fetch)]
        self.assertEqual([x[0] for x in result],['1'])
