import io
import re
import tempfile
from pathlib import Path
from aiohttp.test_utils import AioHTTPTestCase, TestClient, TestServer
from PIL import Image
from app import create_app
from wallpapers import format_storage_bytes, MIB

class WallpaperTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        return create_app(True, self.tmp.name)

    async def test_upload_controls_and_preview_policy(self):
        response = await self.client.get('/wallpapers')
        page = await response.text()
        form = re.search(r'<form id="wallpaper-upload".*?</form>', page).group()
        self.assertEqual(form.count('type="submit"'), 1)
        self.assertIn('id="upload-submit" type="submit" disabled', form)
        self.assertIn('id="clear-selection" type="button"', form)
        self.assertIn("img-src 'self' blob:", response.headers['Content-Security-Policy'])

    async def test_library(self):
        page = await (await self.client.get('/wallpapers')).text()
        csrf = re.search(r'data-csrf="([^"]+)"',page)[1]
        raw = io.BytesIO()
        Image.new('RGBA',(300,500),(255,0,0,128)).save(raw,format='PNG')
        headers = {'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'}
        self.assertEqual((await self.client.post('/api/v1/wallpapers',data=raw.getvalue())).status,403)
        self.assertEqual((await self.client.post('/api/v1/wallpapers',data=b'not image',headers=headers)).status,400)
        response = await self.client.post('/api/v1/wallpapers?name=%3Ctest%3E.png',data=raw.getvalue(),headers=headers)
        self.assertEqual(response.status,201)
        ident = (await response.json())['id']
        self.assertEqual((Path(self.tmp.name)/'wallpapers'/ident/'original').read_bytes(),raw.getvalue())
        for kind,size in [('thumb.jpg',(320,200)),('p4.jpg',(1280,800))]:
            response = await self.client.get(f'/wallpapers/{ident}/{kind}')
            self.assertEqual(response.status,200)
            with Image.open(io.BytesIO(await response.read())) as im:
                self.assertEqual(im.size,size)
                self.assertEqual(im.mode,'RGB')
        crop_url=f'/api/v1/wallpapers/{ident}/crop'
        settings=dict(target='p4',zoom=2,x=0.1,y=0.9)
        self.assertEqual((await self.client.post(crop_url,json=settings)).status,403)
        self.assertEqual((await self.client.post(crop_url,json=dict(settings,zoom=0),headers={'X-CSRF-Token':csrf})).status,400)
        self.assertEqual((await self.client.post(crop_url,json=settings,headers={'X-CSRF-Token':csrf})).status,200)
        self.assertEqual((await (await self.client.get(crop_url)).json())['p4'],dict(zoom=2,x=0.1,y=0.9))
        p4=(Path(self.tmp.name)/'wallpapers'/ident/'p4.jpg').read_bytes()
        self.assertEqual((await self.client.post(crop_url,json=dict(settings,target='s3'),headers={'X-CSRF-Token':csrf})).status,200)
        with Image.open(io.BytesIO(await (await self.client.get(f'/wallpapers/{ident}/s3.jpg')).read())) as im:
            self.assertEqual(im.size,(320,480))
        self.assertEqual((Path(self.tmp.name)/'wallpapers'/ident/'p4.jpg').read_bytes(),p4)
        self.assertEqual((Path(self.tmp.name)/'wallpapers'/ident/'original').read_bytes(),raw.getvalue())
        self.assertEqual((await self.client.get(f'/wallpapers/{ident}/preview')).status,200)
        self.assertIn('&lt;test&gt;.png',await (await self.client.get('/wallpapers')).text())
        async with TestClient(TestServer(create_app(True,self.tmp.name))) as other:
            self.assertIn(ident,await (await other.get('/wallpapers')).text())
        self.assertEqual((await self.client.post(f'/wallpapers/{ident}/delete',data={'csrf':'bad'})).status,403)
        response=await self.client.post(f'/wallpapers/{ident}/delete',data={'csrf':csrf},allow_redirects=False)
        self.assertEqual(response.status,303)
        self.assertEqual((await self.client.get(f'/wallpapers/{ident}/p4.jpg')).status,404)
        self.assertFalse((Path(self.tmp.name)/'wallpapers'/ident).exists())

    async def test_storage_display(self):
        page = await (await self.client.get('/wallpapers')).text()
        self.assertIn('id="storage-used">0 B', page)
        self.assertIn('id="storage-usage">of 2.00 GiB used', page)
        self.assertIn('id="storage-percent">0.0%', page)
        self.assertIn('id="storage-remaining">2.00 GiB available', page)
        self.assertIn('Physical disk space', page)
        self.assertIn('id="storage-free">', page)
        self.assertEqual(format_storage_bytes(round(1195.7 * MIB)), '1.17 GiB')
        self.assertEqual(format_storage_bytes(round(804.3 * MIB)), '804.3 MiB')
        self.assertEqual(format_storage_bytes(109601 * MIB), '107.03 GiB')
        self.assertEqual(format_storage_bytes(1024), '1.0 KiB')
        self.assertEqual(format_storage_bytes(MIB**2), '1.00 TiB')
        async with TestClient(TestServer(create_app(True,self.tmp.name,wallpaper_storage_mib=64))) as other:
            page = await (await other.get('/wallpapers')).text()
            self.assertIn('id="storage-remaining">64.0 MiB available', page)
            root = Path(self.tmp.name)/'wallpapers'
            existing = root/('a'*32)
            existing.mkdir()
            (existing/'meta.json').write_text('{"id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","name":"test","width":1280,"height":800}')
            with (existing/'original').open('wb') as f:
                f.truncate(65*MIB)
            page = await (await other.get('/wallpapers')).text()
            self.assertIn('id="storage-remaining">0 B available · 1.0 MiB over limit', page)
            self.assertIn('id="storage-meter" max="67108864" value="67108864"', page)

    async def test_storage_quota(self):
        page = await (await self.client.get('/wallpapers')).text()
        csrf = re.search(r'data-csrf="([^"]+)"',page)[1]
        url = '/api/v1/wallpapers/storage'
        headers = {'X-CSRF-Token':csrf}
        self.assertEqual((await (await self.client.get(url)).json())['limit_mib'],2048)
        self.assertNotIn('id="storage-form"', page)
        self.assertEqual((await self.client.post(url,json={'limit_mib':64},headers=headers)).status,405)
        root=Path(self.tmp.name)/'wallpapers'
        (root/'settings.json').write_text('{"limit_mib":64}')
        existing=root/('a'*32);existing.mkdir()
        with (existing/'original').open('wb') as f: f.truncate(64*1048576)
        raw=io.BytesIO();Image.new('RGB',(100,100)).save(raw,format='PNG')
        async with TestClient(TestServer(create_app(True,self.tmp.name))) as other:
            self.assertEqual((await (await other.get(url)).json())['limit_mib'],64)
            # Get CSRF from dashboard because the synthetic quota file has no metadata.
            csrf2=re.search(r'name="csrf" value="([^"]+)"',await (await other.get('/')).text())[1]
            r=await other.post('/api/v1/wallpapers',data=raw.getvalue(),headers={'X-CSRF-Token':csrf2,'Content-Type':'application/octet-stream'})
            self.assertEqual(r.status,400);self.assertIn('64 MiB',await r.text())
        async with TestClient(TestServer(create_app(True,self.tmp.name,wallpaper_storage_mib=2048))) as other:
            state=await (await other.get(url)).json()
            self.assertEqual(state['limit_mib'],2048)
            self.assertGreaterEqual(state['used_bytes'],64*1048576)
            self.assertTrue((existing/'original').exists())

    async def test_duplicates_and_upgrade(self):
        async def upload(client, name, raw):
            page=await (await client.get('/wallpapers')).text()
            csrf=re.search(r'data-csrf="([^"]+)"',page)[1]
            return await client.post('/api/v1/wallpapers?name='+name,data=raw,headers={'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'})
        buf=io.BytesIO();Image.new('RGB',(100,100),'red').save(buf,format='PNG');raw=buf.getvalue()
        r=await upload(self.client,'first.png',raw);self.assertEqual(r.status,201)
        ident=(await r.json())['id']
        root=Path(self.tmp.name)/'wallpapers'
        before=(root/ident/'meta.json').read_bytes()
        r=await upload(self.client,'renamed.png',raw);self.assertEqual(r.status,200)
        result=await r.json();self.assertTrue(result['duplicate']);self.assertEqual(result['id'],ident)
        self.assertEqual((root/ident/'meta.json').read_bytes(),before)
        async with TestClient(TestServer(create_app(True,self.tmp.name))) as other:
            r=await upload(other,'renamed.png',raw);self.assertEqual(r.status,200)
            self.assertEqual((await r.json())['id'],ident)
        buf=io.BytesIO();Image.new('RGB',(100,100),'blue').save(buf,format='PNG')
        r=await upload(self.client,'first.png',buf.getvalue());self.assertEqual(r.status,201)
        page=await (await self.client.get('/wallpapers')).text();csrf=re.search(r'data-csrf="([^"]+)"',page)[1]
        await self.client.post(f'/wallpapers/{ident}/delete',data={'csrf':csrf},allow_redirects=False)
        r=await upload(self.client,'first.png',raw);self.assertEqual(r.status,201)
        self.assertNotEqual((await r.json())['id'],ident)

    async def test_duplicate_at_full_quota_preserves_crop(self):
        page=await (await self.client.get('/wallpapers')).text();csrf=re.search(r'data-csrf="([^"]+)"',page)[1]
        headers={'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'}
        buf=io.BytesIO();Image.new('RGB',(100,100),'red').save(buf,format='PNG');raw=buf.getvalue()
        r=await self.client.post('/api/v1/wallpapers',data=raw,headers=headers);self.assertEqual(r.status,201)
        ident=(await r.json())['id'];root=Path(self.tmp.name)/'wallpapers';p=root/ident
        r=await self.client.post(f'/api/v1/wallpapers/{ident}/crop',json=dict(target='p4',zoom=2,x=.1,y=.9),headers={'X-CSRF-Token':csrf});self.assertEqual(r.status,200)
        before={f.name:f.read_bytes() for f in p.iterdir()}
        with (p/'padding').open('wb') as f:f.truncate(2048*1048576)
        r=await self.client.post('/api/v1/wallpapers?name=renamed.png',data=raw,headers=headers);self.assertEqual(r.status,200);self.assertTrue((await r.json())['duplicate'])
        self.assertEqual({name:(p/name).read_bytes() for name in before},before)

    async def test_orientation_targets(self):
        page=await (await self.client.get('/wallpapers')).text();csrf=re.search(r'data-csrf="([^"]+)"',page)[1]
        headers={'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'}
        buf=io.BytesIO();Image.new('RGB',(100,150),'red').save(buf,format='PNG')
        r=await self.client.post('/api/v1/wallpapers',data=buf.getvalue(),headers=headers);ident=(await r.json())['id']
        import sqlite3
        with sqlite3.connect(Path(self.tmp.name)/'devices.sqlite3') as db:
            db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?)',('touchdeck_test','P4','JC8012P4A1C','test',1280,800,'',0,'mqtt-only'))
        targets=await (await self.client.get('/api/v1/wallpapers/targets')).json()
        self.assertEqual(len(targets),4)
        self.assertEqual(set(targets), {"landscape","portrait","device-touchdeck_test--p4","device-touchdeck_test--p4p"})
        for orientation, variants in [('landscape', [('p4',(1280,800)),('s3l',(480,320)),('7b',(1024,600))]), ('portrait', [('p4p',(800,1280)),('s3',(320,480)),('7bp',(600,1024))])]:
            r=await self.client.post(f'/api/v1/wallpapers/{ident}/crop',json=dict(target=orientation,zoom=1.5,x=.2,y=.8),headers={'X-CSRF-Token':csrf});self.assertEqual(r.status,200)
            for variant,size in variants:
                r=await self.client.get(f'/wallpapers/{ident}/{variant}.jpg');self.assertEqual(r.status,200)
                with Image.open(io.BytesIO(await r.read())) as im:self.assertEqual(im.size,size)
        for target,size in [('p4p',(800,1280)),('s3l',(480,320)),('device-touchdeck_test--p4p',(800,1280))]:
            r=await self.client.post(f'/api/v1/wallpapers/{ident}/crop',json=dict(target=target,zoom=1,x=.5,y=.5),headers={'X-CSRF-Token':csrf});self.assertEqual(r.status,200)
            r=await self.client.get(f'/wallpapers/{ident}/{target}.jpg');self.assertEqual(r.status,200)
            with Image.open(io.BytesIO(await r.read())) as im:self.assertEqual(im.size,size)
        r=await self.client.post(f'/api/v1/wallpapers/{ident}/crop',json=dict(target='device-unknown--p4',zoom=1,x=.5,y=.5),headers={'X-CSRF-Token':csrf});self.assertEqual(r.status,400)

    async def test_waveshare_crop_targets(self):
        import sqlite3
        page = await (await self.client.get('/wallpapers')).text()
        csrf = re.search(r'data-csrf="([^"]+)"',page)[1]
        headers = {'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'}
        buf = io.BytesIO()
        Image.new('RGB',(120,90),'red').save(buf,format='PNG')
        r = await self.client.post('/api/v1/wallpapers',data=buf.getvalue(),headers=headers)
        self.assertEqual(r.status,201)
        ident = (await r.json())['id']
        device = 'touchdeck_7b1234'
        with sqlite3.connect(Path(self.tmp.name)/'devices.sqlite3') as db:
            db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?)',
                       (device,'Waveshare','Tactula Waveshare ESP32-P4 7B','test',1024,600,'',0,'mqtt-only'))
        targets = await (await self.client.get('/api/v1/wallpapers/targets')).json()
        for fmt, size, orientation in [('7b',(1024,600),'landscape'),('7bp',(600,1024),'portrait')]:
            target = f'device-{device}--{fmt}'
            self.assertEqual((targets[target]['width'],targets[target]['height']),size)
            self.assertEqual(targets[target]['fallback'],orientation)
            self.assertFalse(targets[target]['reported'])
            r = await self.client.post(f'/api/v1/wallpapers/{ident}/crop',
                                       json=dict(target=target,zoom=2,x=.2,y=.8),headers={'X-CSRF-Token':csrf})
            self.assertEqual(r.status,200)
            r = await self.client.get(f'/wallpapers/{ident}/{target}.jpg')
            self.assertEqual(r.status,200)
            with Image.open(io.BytesIO(await r.read())) as im:
                self.assertEqual(im.size,size)
        with sqlite3.connect(Path(self.tmp.name)/'devices.sqlite3') as db:
            db.execute('UPDATE devices SET width=600,height=1024 WHERE id=?',(device,))
            db.execute('INSERT INTO display_geometry VALUES (?,?)',(device,1))
        targets = await (await self.client.get('/api/v1/wallpapers/targets')).json()
        self.assertNotIn(f'device-{device}--7b',targets)
        self.assertTrue(targets[f'device-{device}--7bp']['reported'])

    async def test_high_resolution_jpeg(self):
        from wallpapers import load_rgb
        page = await (await self.client.get('/wallpapers')).text()
        csrf = re.search(r'data-csrf="([^"]+)"',page)[1]
        raw = io.BytesIO()
        with Image.new('RGB',(8160,6120),'blue') as im:
            exif = im.getexif(); exif[274] = 6
            im.save(raw,format='JPEG',exif=exif)
        response = await self.client.post('/api/v1/wallpapers?name=50mp.jpg',data=raw.getvalue(),headers={'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'})
        self.assertEqual(response.status,201,await response.text())
        meta = await response.json()
        self.assertEqual((meta['width'],meta['height']),(6120,8160))
        original = Path(self.tmp.name)/'wallpapers'/meta['id']/'original'
        self.assertEqual(original.read_bytes(),raw.getvalue())
        with load_rgb(original) as im:
            self.assertLessEqual(max(im.size),4096)
            self.assertGreater(im.height,im.width)
        r = await self.client.get(f"/wallpapers/{meta['id']}/preview")
        self.assertEqual(r.status,200)
        r = await self.client.post(f"/api/v1/wallpapers/{meta['id']}/crop",json=dict(target='portrait',zoom=2,x=.5,y=.5),headers={'X-CSRF-Token':csrf})
        self.assertEqual(r.status,200,await r.text())
