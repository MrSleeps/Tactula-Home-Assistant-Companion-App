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
                # Existing images need no pre-generated Waveshare variants.
                for width,height in [(1024,600),(600,1024)]:
                    with sqlite3.connect(data+'/devices.sqlite3') as db:
                        db.execute('UPDATE devices SET width=?,height=? WHERE id=?',(width,height,ident))
                    doc = await client.get(manifest,headers=headers(manifest))
                    self.assertEqual(doc.status,200)
                    info = await doc.json()
                    self.assertEqual((info['width'],info['height']),(width,height))
                    r = await client.get(jpg,headers=headers(jpg))
                    self.assertEqual(r.status,200)
                    raw = await r.read()
                    self.assertLessEqual(len(raw),200*1024)
                    with Image.open(io.BytesIO(raw)) as im:
                        self.assertEqual(im.size,(width,height))
                with sqlite3.connect(data+'/devices.sqlite3') as db:
                    db.execute('UPDATE devices SET width=1280,height=800 WHERE id=?',(ident,))
                before=await (await client.get(manifest+'/0',headers=headers(manifest+'/0'))).json()
                result=await client.post(f'/api/v1/wallpapers/{image}/crop',json=dict(target='landscape',zoom=2,x=.3,y=.5),headers={'X-CSRF-Token':csrf})
                self.assertEqual(result.status,200)
                after=await (await client.get(manifest+'/0',headers=headers(manifest+'/0'))).json()
                self.assertNotEqual(before['generation'],after['generation'])
                self.assertNotEqual(before['images'][0]['revision'],after['images'][0]['revision'])
                # A pre-upgrade shared crop has metadata but no 7B derivative.
                from pathlib import Path
                variant = Path(data)/'wallpapers'/image/'7b.jpg'
                variant.unlink()
                with sqlite3.connect(data+'/devices.sqlite3') as db:
                    db.execute('UPDATE devices SET width=1024,height=600 WHERE id=?',(ident,))
                r = await client.get(jpg,headers=headers(jpg))
                self.assertEqual(r.status,200)
                with Image.open(io.BytesIO(await r.read())) as im:
                    self.assertEqual(im.size,(1024,600))
                # A device-specific crop must take precedence over the shared crop.
                target = f'device-{ident}--7b'
                result = await client.post(f'/api/v1/wallpapers/{image}/crop',
                                           json=dict(target=target,zoom=1,x=.1,y=.9),headers={'X-CSRF-Token':csrf})
                self.assertEqual(result.status,200)
                r = await client.get(jpg,headers=headers(jpg))
                self.assertEqual(r.status,200)
                self.assertEqual(await r.read(),(variant.parent/(target+'.jpg')).read_bytes())
                with sqlite3.connect(data+'/devices.sqlite3') as db:
                    db.execute('UPDATE devices SET width=1280,height=800 WHERE id=?',(ident,))
                after=await (await client.get(manifest+'/0',headers=headers(manifest+'/0'))).json()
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

    async def test_sound_catalogue_authentication(self):
        import wave
        from pathlib import Path
        from sounds import save_sound
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)/'data'
            media = Path(tmp)/'media'
            media.mkdir()
            audio = io.BytesIO()
            with wave.open(audio,'wb') as wav:
                wav.setparams((1,2,8000,0,'NONE','not compressed'))
                wav.writeframes(bytes(1600))
            name,_ = save_sound(media,'Bong.wav',audio.getvalue())
            async with TestClient(TestServer(create_app(True,data,media_root=media))) as client:
                ident='touchdeck_123abc'; key=secrets.token_bytes(32)
                with sqlite3.connect(data/'devices.sqlite3') as db:
                    db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?)',(ident,'S3','S3','test',480,320,'',0,'mqtt-only'))
                    db.execute('INSERT INTO secure_keys VALUES (?,?,?)',(ident,key,'paired'))
                path='/api/v1/delivery/sounds/0'
                def headers():
                    stamp=str(int(time.time())); nonce=secrets.token_hex(16)
                    return {'X-Tactula-Device':ident,'X-Tactula-Time':stamp,'X-Tactula-Nonce':nonce,'X-Tactula-Proof':proof(key,f'gallery-v1:{ident}:{stamp}:{nonce}:GET:{path}')}
                self.assertEqual((await client.get(path)).status,401)
                h=headers(); response=await client.get(path,headers=h)
                self.assertEqual(response.status,200)
                raw=await response.read(); digest=hashlib.sha256(raw).hexdigest()
                self.assertEqual(response.headers['X-Tactula-Digest'],digest)
                self.assertEqual(response.headers['X-Tactula-Proof'],proof(key,f'gallery-response-v1:{h["X-Tactula-Nonce"]}:{path}:{digest}'))
                self.assertEqual((await response.json())['sounds'],[{'name':'Bong','format':'WAV','alias':'bong.wav','url':'media-source://media_source/local/tactula-sounds/'+name,'duration_ms':100}])
                self.assertEqual((await client.get(path,headers=h)).status,401)
                with sqlite3.connect(data/'devices.sqlite3') as db:
                    db.execute('DELETE FROM secure_keys WHERE id=?',(ident,))
                self.assertEqual((await client.get(path,headers=headers())).status,401)

    async def test_voice_sound_delivery(self):
        import wave
        import shutil
        from pathlib import Path
        from sounds import save_sound
        if not shutil.which('ffmpeg'):
            self.skipTest('ffmpeg is required for voice cue decoding')
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)/'data'
            media = Path(tmp)/'media'; media.mkdir()
            buf = io.BytesIO()
            with wave.open(buf,'wb') as wav:
                wav.setparams((1,2,8000,0,'NONE','not compressed'))
                wav.writeframes(bytes(1600))
            name,_ = save_sound(media,'Bell.wav',buf.getvalue())
            async with TestClient(TestServer(create_app(True,data,media_root=media))) as client:
                ident='touchdeck_123abc'; key=secrets.token_bytes(32)
                with sqlite3.connect(data/'devices.sqlite3') as db:
                    db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?)',(ident,'P4','P4','test',1280,800,'',0,'mqtt-only'))
                    db.execute('INSERT INTO secure_keys VALUES (?,?,?)',(ident,key,'paired'))
                path='/api/v1/delivery/voice-sounds/'+name
                stamp=str(int(time.time())); nonce=secrets.token_hex(16)
                headers={'X-Tactula-Device':ident,'X-Tactula-Time':stamp,'X-Tactula-Nonce':nonce,'X-Tactula-Proof':proof(key,f'gallery-v1:{ident}:{stamp}:{nonce}:GET:{path}')}
                self.assertEqual((await client.get(path)).status,401)
                r=await client.get(path,headers=headers)
                self.assertEqual(r.status,200)
                raw=await r.read(); digest=hashlib.sha256(raw).hexdigest()
                self.assertEqual(len(raw),3200)
                self.assertEqual(r.headers['X-Tactula-Digest'],digest)
                self.assertEqual(r.headers['X-Tactula-Proof'],proof(key,f'gallery-response-v1:{nonce}:{path}:{digest}'))
                self.assertEqual((await client.get(path,headers=headers)).status,401)
