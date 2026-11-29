import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from app import create_app
from media_folders import scan_files, read_image


class MediaTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_subscription_lifecycle(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'media'; root.mkdir()
            data=Path(temp)/'data'; data.mkdir()
            photos=root/'Photos'; photos.mkdir(); child=photos/'nested'; child.mkdir()
            a=photos/'a.png'; b=child/'b.png'; duplicate=child/'duplicate.png'
            Image.new('RGB',(40,30),'blue').save(a)
            Image.new('RGB',(40,30),'red').save(b)
            duplicate.write_bytes(a.read_bytes())
            original=a.read_bytes()
            outside=Path(temp)/'outside'; outside.mkdir(); Image.new('RGB',(40,30),'green').save(outside/'outside.png')
            (photos/'link.png').symlink_to(outside/'outside.png'); (photos/'linked-dir').symlink_to(outside,target_is_directory=True)
            async with TestClient(TestServer(create_app(True,data,media_root=root))) as c:
                body=await (await c.get('/media?folder=Photos')).text()
                self.assertIn('nested/',body); self.assertNotIn('linked-dir/',body)
                csrf=re.search(r'name="csrf" value="([^"]+)"',body)[1]
                for folder in ('../outside','Photos/linked-dir','/Photos'):
                    self.assertEqual((await c.post('/media/add',data={'csrf':csrf,'folder':folder},allow_redirects=False)).status,400)
                self.assertEqual((await c.post('/media/add',data={'csrf':'wrong','folder':'Photos'})).status,403)
                r=await c.post('/media/add',data={'csrf':csrf,'folder':'Photos','recursive':'on'},allow_redirects=False)
                self.assertEqual(r.status,303)
                statefile=data/'media-folders.json'
                def state(): return json.loads(statefile.read_text())
                key=next(iter(state()))
                async def until(predicate):
                    for _ in range(200):
                        if predicate(): return
                        await asyncio.sleep(.025)
                    self.fail('Timed out waiting for media scan')
                await until(lambda:len(state()[key]['files'])==3)
                files=state()[key]['files']; aid=files['Photos/a.png']['id']; bid=files['Photos/nested/b.png']['id']
                self.assertEqual(files['Photos/nested/duplicate.png']['id'],aid)
                self.assertNotEqual(aid,bid)
                self.assertEqual(a.read_bytes(),original)
                self.assertIn('2 unique images',await (await c.get('/media')).text())
                self.assertIn(aid,await (await c.get('/media?view='+key)).text())
                token=(await (await c.post('/pairing',data={'csrf':csrf})).json())['token']
                self.assertEqual((await c.post('/api/v1/pair',json=dict(id='p4',name='p4',model='p4',firmware='test',width=1280,height=800,pairing_token=token))).status,201)
                r=await c.post('/galleries/create',data={'csrf':csrf,'name':'Media'},allow_redirects=False); gid=r.headers['Location'].split('=')[-1]
                r=await c.post(f'/galleries/{gid}/save',data={'csrf':csrf,'name':'Media','media_folders':key,'all_devices':'on'},allow_redirects=False)
                self.assertEqual(r.status,303)
                async def assigned(): return (await (await c.get('/api/v1/galleries/devices/p4')).json())['images']
                self.assertEqual(set(await assigned()),{aid,bid})
                self.assertIn('2 media images',await (await c.get('/galleries?gallery='+gid)).text())
                # A missing mount/folder retains previous assignments.
                moved=root/'Unavailable'; photos.rename(moved)
                await c.post(f'/media/{key}/refresh',data={'csrf':csrf},allow_redirects=False)
                await until(lambda:'unavailable' in state()[key]['status'])
                self.assertEqual(set(await assigned()),{aid,bid})
                moved.rename(photos)
                b.unlink(); Image.new('RGB',(40,30),'yellow').save(a)
                await c.post(f'/media/{key}/refresh',data={'csrf':csrf},allow_redirects=False)
                await until(lambda:len(state()[key]['files'])==2 and state()[key]['files']['Photos/a.png']['id']!=aid)
                new=state()[key]['files']['Photos/a.png']['id']
                self.assertEqual(set(await assigned()),{aid,new})
                await until(lambda:not (data/'wallpapers'/bid).exists())
                # Explicit selections survive removal of a subscription.
                await c.post(f'/galleries/{gid}/save',data={'csrf':csrf,'name':'Media','media_folders':key,'images':aid,'all_devices':'on'},allow_redirects=False)
                await c.post(f'/media/{key}/delete',data={'csrf':csrf},allow_redirects=False)
                await until(lambda:not (data/'wallpapers'/new).exists())
                self.assertEqual(await assigned(),[aid]); self.assertTrue(a.exists()); self.assertTrue(duplicate.exists())
            async with TestClient(TestServer(create_app(True,data,media_root=root))) as c:
                self.assertEqual((await (await c.get('/api/v1/galleries/devices/p4')).json())['images'],[aid])

    async def test_non_recursive_and_safe_read(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); sub=root/'sub'; sub.mkdir(); (root/'a.jpg').write_bytes(b'a'); (sub/'b.jpg').write_bytes(b'b')
            self.assertEqual(set(scan_files(root,'',False)),{'a.jpg'})
            self.assertEqual(set(scan_files(root,'',True)),{'a.jpg','sub/b.jpg'})
            sig=scan_files(root,'',False)['a.jpg']; self.assertEqual(read_image(root,'a.jpg',sig),b'a')
            (root/'a.jpg').unlink(); (root/'a.jpg').symlink_to(sub/'b.jpg')
            with self.assertRaises((ValueError,OSError)): read_image(root,'a.jpg',sig)

    async def test_automatic_periodic_scan(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp, patch('media_folders.SCAN_SECONDS', .03):
            root=Path(temp)/'media'; root.mkdir(); data=Path(temp)/'data'; data.mkdir()
            async with TestClient(TestServer(create_app(True,data,media_root=root))) as c:
                csrf=re.search(r'name="csrf" value="([^"]+)"',await (await c.get('/media')).text())[1]
                await c.post('/media/add',data={'csrf':csrf,'folder':''},allow_redirects=False)
                photo=root/'new.png'; Image.new('RGB',(40,30),'blue').save(photo)
                statefile=data/'media-folders.json'
                for _ in range(200):
                    cfg=next(iter(json.loads(statefile.read_text()).values()))
                    if len(cfg['files'])==1: break
                    await asyncio.sleep(.025)
                self.assertEqual(len(cfg['files']),1)
                photo.unlink()
                for _ in range(200):
                    cfg=next(iter(json.loads(statefile.read_text()).values()))
                    if not cfg['files']: break
                    await asyncio.sleep(.025)
                self.assertEqual(cfg['files'],{})

    async def test_skipped_jpeg_reason(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'media'; root.mkdir(); data=Path(temp)/'data'; data.mkdir()
            (root/'bad.jpg').write_bytes(b'not a jpeg')
            Image.new('RGB',(40,30),'blue').save(root/'good.jpeg')
            async with TestClient(TestServer(create_app(True,data,media_root=root))) as c:
                csrf=re.search(r'name="csrf" value="([^"]+)"',await (await c.get('/media')).text())[1]
                await c.post('/media/add',data={'csrf':csrf,'folder':''},allow_redirects=False)
                for _ in range(200):
                    cfg=next(iter(json.loads((data/'media-folders.json').read_text()).values()))
                    if cfg.get('last_scan'): break
                    await asyncio.sleep(.025)
                self.assertEqual(len(cfg['files']),1)
                self.assertEqual(cfg['errors'][0]['file'],'bad.jpg')
                body=await (await c.get('/media')).text()
                self.assertIn('bad.jpg',body)
                self.assertIn('Invalid or unsupported image.',body)
