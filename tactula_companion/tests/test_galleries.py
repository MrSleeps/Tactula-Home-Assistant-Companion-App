import io
import re
import tempfile
import unittest
from PIL import Image
from aiohttp.test_utils import TestClient, TestServer
from app import create_app

class GalleryTests(unittest.IsolatedAsyncioTestCase):
    async def test_membership_and_persistence(self):
        with tempfile.TemporaryDirectory() as data:
            async with TestClient(TestServer(create_app(True,data))) as client:
                csrf=re.search(r'name="csrf" value="([^"]+)"',await (await client.get('/')).text())[1]
                for ident in ('p4','s3'):
                    token=(await (await client.post('/pairing',data={'csrf':csrf})).json())['token']
                    self.assertEqual((await client.post('/api/v1/pair',json=dict(id=ident,name=ident,model=ident,firmware='test',width=1280,height=800,pairing_token=token))).status,201)
                buf=io.BytesIO(); Image.new('RGB',(30,20),'blue').save(buf,format='PNG')
                r=await client.post('/api/v1/wallpapers?name=blue.png',data=buf.getvalue(),headers={'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'})
                self.assertEqual(r.status,201); image=(await r.json())['id']
                async def create(name):
                    r=await client.post('/galleries/create',data={'csrf':csrf,'name':name},allow_redirects=False)
                    self.assertEqual(r.status,303); return r.headers['Location'].split('=')[-1]
                g=await create('Bedroom'); shared=await create('Shared')
                self.assertEqual((await client.post(f'/galleries/{g}/save',data={'csrf':'wrong','name':'bad'})).status,403)
                for ident,form in ((g,{'devices':'p4'}),(shared,{'all_devices':'on'})):
                    r=await client.post(f'/galleries/{ident}/save',data=dict(csrf=csrf,name='Gallery',images=image,**form),allow_redirects=False); self.assertEqual(r.status,303)
                async def manifest(ident): return (await (await client.get(f'/api/v1/galleries/devices/{ident}')).json())['images']
                self.assertEqual(await manifest('p4'),[image]); self.assertEqual(await manifest('s3'),[image])
                self.assertIn(image,await (await client.get(f'/galleries?gallery={g}')).text())
                self.assertEqual((await client.post(f'/galleries/{shared}/delete',data={'csrf':csrf},allow_redirects=False)).status,303)
                self.assertEqual(await manifest('s3'),[]); self.assertEqual(await manifest('p4'),[image])
                self.assertEqual((await client.get(f'/wallpapers/{image}/p4.jpg')).status,200)
            async with TestClient(TestServer(create_app(True,data))) as client:
                self.assertEqual((await (await client.get('/api/v1/galleries/devices/p4')).json())['images'],[image])
                csrf=re.search(r'name="csrf" value="([^"]+)"',await (await client.get('/')).text())[1]
                self.assertEqual((await client.post(f'/wallpapers/{image}/delete',data={'csrf':csrf},allow_redirects=False)).status,303)
                self.assertEqual((await (await client.get('/api/v1/galleries/devices/p4')).json())['images'],[])
