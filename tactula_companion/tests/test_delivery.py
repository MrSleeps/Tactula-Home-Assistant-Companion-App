import io
import re
import secrets
import sqlite3
import tempfile
import time
import unittest
from PIL import Image
from aiohttp.test_utils import TestClient, TestServer
from app import create_app
from secure_pairing import proof
import hashlib

class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_delivery(self):
        with tempfile.TemporaryDirectory() as data:
            async with TestClient(TestServer(create_app(True,data))) as client:
                csrf=re.search(r'name="csrf" value="([^"]+)"',await (await client.get('/')).text())[1]
                ident='touchdeck_123abc'; key=secrets.token_bytes(32)
                with sqlite3.connect(data+'/devices.sqlite3') as db:
                    db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?)',(ident,'P4','P4','test',1280,800,'',0,'mqtt-only'))
                    db.execute('INSERT INTO secure_keys VALUES (?,?,?)',(ident,key,'paired'))
                    db.execute('INSERT INTO display_geometry VALUES (?,?)',(ident,3))
                buf=io.BytesIO(); Image.new('RGB',(30,20),'blue').save(buf,format='PNG')
                r=await client.post('/api/v1/wallpapers?name=blue.png',data=buf.getvalue(),headers={'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream'})
                image=(await r.json())['id']
                r=await client.post('/galleries/create',data={'csrf':csrf,'name':'Bedroom'},allow_redirects=False); gid=r.headers['Location'].split('=')[-1]
                def headers(path):
                    stamp=str(int(time.time())); nonce=secrets.token_hex(16)
                    return {'X-Tactula-Device':ident,'X-Tactula-Time':stamp,'X-Tactula-Nonce':nonce,'X-Tactula-Proof':proof(key,f'gallery-v1:{ident}:{stamp}:{nonce}:GET:{path}')}
                manifest='/api/v1/delivery/manifest'; jpg=f'/api/v1/delivery/images/{image}.jpg'
                self.assertEqual((await client.get(manifest)).status,401)
                self.assertEqual((await client.get(jpg,headers=headers(jpg))).status,404)
                await client.post(f'/galleries/{gid}/save',data={'csrf':csrf,'name':'Bedroom','devices':ident,'images':image},allow_redirects=False)
                h=headers(manifest); r=await client.get(manifest,headers=h)
                raw=await r.read(); digest=hashlib.sha256(raw).hexdigest()
                self.assertEqual(r.headers['X-Tactula-Digest'],digest)
                self.assertEqual(r.headers['X-Tactula-Proof'],proof(key,f'gallery-response-v1:{h["X-Tactula-Nonce"]}:{manifest}:{digest}'))
                self.assertEqual((await r.json())['images'],[{'id':image,'path':jpg}])
                for page in (0,1):
                    path=f'{manifest}/{page}'; hpage=headers(path)
                    result=await client.get(path,headers=hpage); self.assertEqual(result.status,200)
                    raw=await result.read(); digest=hashlib.sha256(raw).hexdigest()
                    self.assertEqual(result.headers['X-Tactula-Proof'],proof(key,f'gallery-response-v1:{hpage["X-Tactula-Nonce"]}:{path}:{digest}'))
                    doc=await result.json(); self.assertEqual(doc['page'],page); self.assertEqual(doc['total'],1); self.assertFalse(doc['more'])
                    self.assertEqual(doc['images'],[{'id':image,'path':jpg,'revision':hashlib.sha256(b'{}').hexdigest()[:16], 'usage':3}] if page==0 else [])
                    self.assertEqual(len(doc['generation']),64)
                self.assertEqual((await client.get(manifest,headers=h)).status,401)
                self.assertEqual((await client.get(jpg,headers=headers(manifest))).status,401)
                r=await client.get(jpg,headers=headers(jpg)); self.assertEqual(r.status,200)
                self.assertEqual(Image.open(io.BytesIO(await r.read())).size,(1280,800))
                before=await (await client.get(manifest+'/0',headers=headers(manifest+'/0'))).json()
                result=await client.post(f'/api/v1/wallpapers/{image}/crop',json=dict(target='landscape',zoom=2,x=.3,y=.5),headers={'X-CSRF-Token':csrf})
                self.assertEqual(result.status,200)
                after=await (await client.get(manifest+'/0',headers=headers(manifest+'/0'))).json()
                self.assertNotEqual(before['generation'],after['generation'])
                self.assertNotEqual(before['images'][0]['revision'],after['images'][0]['revision'])
                await client.post(f'/galleries/{gid}/save',data={'csrf':csrf,'name':'Bedroom','devices':ident,'images':image,'usage':'2'},allow_redirects=False)
                changed=await (await client.get(manifest+'/0',headers=headers(manifest+'/0'))).json()
                self.assertNotEqual(after['generation'],changed['generation'])
                self.assertEqual(after['images'][0]['revision'],changed['images'][0]['revision'])
                self.assertEqual(changed['images'][0]['usage'],2)
                r=await client.post('/galleries/create',data={'csrf':csrf,'name':'Wallpaper'},allow_redirects=False)
                gid2=r.headers['Location'].split('=')[-1]
                await client.post(f'/galleries/{gid2}/save',data={'csrf':csrf,'name':'Wallpaper','devices':ident,'images':image,'usage':'1'},allow_redirects=False)
                merged=await (await client.get(manifest+'/0',headers=headers(manifest+'/0'))).json()
                self.assertEqual(merged['total'],1)
                self.assertEqual(merged['images'][0]['usage'],3)
                self.assertEqual(merged['generation'],after['generation'])
                with sqlite3.connect(data+'/devices.sqlite3') as db:
                    db.execute('UPDATE devices SET width=800,height=1280 WHERE id=?',(ident,))
                r=await client.get(jpg,headers=headers(jpg)); self.assertEqual(Image.open(io.BytesIO(await r.read())).size,(800,1280))
                with sqlite3.connect(data+'/devices.sqlite3') as db: db.execute('DELETE FROM secure_keys WHERE id=?',(ident,))
                self.assertEqual((await client.get(jpg,headers=headers(jpg))).status,401)
