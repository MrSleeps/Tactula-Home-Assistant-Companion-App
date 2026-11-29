import unittest, tempfile, io, re
from unittest.mock import patch
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from app import create_app
from sources import candidates

class SourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_smithsonian_key_required(self):
        with self.assertRaisesRegex(ValueError,'Smithsonian API key'):
            await anext(candidates(None,'smithsonian'))
    async def test_remote_import(self):
        async def mock_candidates(*args):
            yield 'sample','https://example.com/image.jpg','Test photo','Test credit',{'example.com'}
        async def mock_fetch(*args,**kwargs):
            b=io.BytesIO(); Image.new('RGB',(100,100),'blue').save(b,'JPEG'); return b.getvalue()
        with tempfile.TemporaryDirectory() as tmp, patch('sources.candidates',mock_candidates), patch('sources.fetch',mock_fetch):
            async with TestClient(TestServer(create_app(True,tmp))) as c:
                r=await c.get('/sources'); body=await r.text(); self.assertIn('Smithsonian',body)
                token=re.search(r'name="csrf" value="([^"]+)"',body)[1]
                self.assertEqual((await c.post('/sources/noaa',data={'csrf':'bad','hours':'24','action':'refresh'})).status,403)
                self.assertEqual((await c.post('/sources/noaa',data={'csrf':token,'hours':'24','action':'refresh'},allow_redirects=False)).status,303)
                import asyncio
                for _ in range(100):
                    if '1 new, 0 failed' in await (await c.get('/sources')).text(): break
                    await asyncio.sleep(.05)
                self.assertIn('Test credit',await (await c.get('/wallpapers')).text())
                self.assertIn('1 new, 0 failed',await (await c.get('/sources')).text())
                from pathlib import Path
                import json
                ident=next(iter(json.loads(Path(tmp,'sources.json').read_text())['noaa']['images'].values()))
                preview=await (await c.get('/sources?view=noaa')).text()
                self.assertIn(f'./wallpapers/{ident}/thumb.jpg',preview)
                self.assertIn('Test credit',preview)
                self.assertIn('View downloaded images (1)',await (await c.get('/sources')).text())
                self.assertIn('No images downloaded yet',await (await c.get('/sources?view=bing')).text())
                self.assertEqual((await c.get('/sources?view=unknown')).status,404)
                r=await c.post('/galleries/create',data={'csrf':token,'name':'Remotes'},allow_redirects=False)
                gid=r.headers['Location'].split('=')[-1]
                r=await c.post(f'/galleries/{gid}/save',data={'csrf':token,'name':'Remotes','sources':'noaa','images':ident},allow_redirects=False)
                self.assertEqual(r.status,303)
                body=await (await c.get(f'/galleries?gallery={gid}')).text()
                self.assertIn('1 unique images · 0 uploaded · 1 remote · 1 sources · 0 media images · 0 media folders · 0 assigned devices',body)
                self.assertIn('Subscribed source and media images (1)',body)
                self.assertIn('remote-preview',body)
                self.assertIn('NOAA GOES Satellite · 1 cached',body)
                self.assertIn(f'./wallpapers/{ident}/thumb.jpg',body)


    async def test_rate_limit_redirect(self):
        import json, time
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp,'sources.json').write_text(json.dumps({'_spotlight_history':[time.time()]}))
            async with TestClient(TestServer(create_app(True,tmp))) as c:
                body=await (await c.get('/sources')).text()
                token=re.search(r'name="csrf" value="([^"]+)"',body)[1]
                r=await c.post('/sources/spotlight_gb',data={'csrf':token,'hours':'24','action':'refresh'},allow_redirects=False)
                self.assertEqual(r.status,303)
                self.assertEqual(r.headers['Location'],'../sources?limited=spotlight_gb')
                body=await (await c.get('/sources?limited=spotlight_gb')).text()
                self.assertIn('Your cached pictures are unchanged',body)
                self.assertIn('Next manual refresh in',body)

    async def test_nasa_image_download_limit(self):
        from sources import fetch, image_fetch_limit, DEFAULT_FETCH_LIMIT, NASA_IMAGE_LIMIT
        class Content:
            async def iter_chunked(self, size):
                for _ in range(144):
                    yield b'x' * size
        class Response:
            status = 200
            content = Content()
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
        class Session:
            def get(self, *args, **kwargs): return Response()
        url='https://www.nasa.gov/photo.jpg'
        with self.assertRaisesRegex(ValueError, '8 MiB'):
            await fetch(Session(),url,{'www.nasa.gov'})
        result=await fetch(Session(),url,{'www.nasa.gov'},limit=image_fetch_limit('nasa_iotd'))
        self.assertEqual(len(result),9*1024*1024)
        self.assertEqual(image_fetch_limit('earth'),NASA_IMAGE_LIMIT)
        self.assertEqual(image_fetch_limit('spotlight_gb'),DEFAULT_FETCH_LIMIT)

    async def test_upstream_backoff_persists(self):
        from sources import UpstreamError
        from pathlib import Path
        import json, time, asyncio
        async def blocked(*args):
            raise UpstreamError(429,'7200')
            yield
        with tempfile.TemporaryDirectory() as tmp, patch('sources.candidates',blocked):
            async with TestClient(TestServer(create_app(True,tmp))) as c:
                token=re.search(r'name="csrf" value="([^"]+)"',await (await c.get('/sources')).text())[1]
                await c.post('/sources/commons',data={'csrf':token,'hours':'24','action':'refresh'},allow_redirects=False)
                for _ in range(100):
                    state=json.loads(Path(tmp,'sources.json').read_text())['commons']
                    if state.get('retry_until'): break
                    await asyncio.sleep(.01)
                self.assertGreater(state['retry_until'],time.time()+7100)
                self.assertIn('429',state['status'])
