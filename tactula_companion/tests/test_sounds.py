import io
import re
import tempfile
import unittest
import wave
from pathlib import Path
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer
from app import create_app


def wav():
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as f:
        f.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        f.writeframes(b'\0\0' * 800)
    return buf.getvalue()


class SoundTests(unittest.IsolatedAsyncioTestCase):
    async def test_upload_preview_delete_and_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'media'
            root.mkdir()
            data = Path(tmp)/'data'
            async with TestClient(TestServer(create_app(True, data, media_root=root))) as c:
                page = await (await c.get('/sounds')).text()
                for control in ('drop-zone', 'sound-files', 'upload-queue', 'upload-progress', 'upload-rows'):
                    self.assertIn('id="' + control + '"', page)
                self.assertIn('multiple hidden', page)
                script = await c.get('/sounds.js')
                self.assertEqual(script.status, 200)
                self.assertIn('e.dataTransfer.files', await script.text())
                csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
                def form(token=csrf, name='Alarm.WAV', raw=None):
                    d = FormData()
                    d.add_field('csrf', token)
                    d.add_field('sound', wav() if raw is None else raw, filename=name)
                    return d
                self.assertEqual((await c.post('/sounds/upload', data=form('bad'))).status, 403)
                self.assertEqual((await c.post('/sounds/upload', data=form(raw=b'bad'))).status, 400)
                self.assertEqual((await c.post('/sounds/upload', data=form(name='bad.html'))).status, 400)
                self.assertEqual((await c.post('/sounds/upload', data=form(), allow_redirects=False)).status, 303)
                self.assertEqual((await c.post('/sounds/upload', data=form(), allow_redirects=False)).status, 303)
                response = await c.post('/sounds/upload', data=form(), headers={'Accept':'application/json'})
                self.assertEqual(response.status, 200)
                self.assertTrue((await response.json())['duplicate'])
                files = list((root/'tactula-sounds').iterdir())
                self.assertEqual(len(files), 1)
                name = files[0].name
                self.assertIn('media-source://media_source/local/tactula-sounds/' + name,
                              await (await c.get('/sounds')).text())
                page = await (await c.get('/sounds')).text()
                self.assertIn('#tactula-duration-ms=100', page)
                self.assertIn('Copy URL', page)
                self.assertIn('<strong>Alarm</strong>', page)
                self.assertEqual((await c.get('/api/v1/delivery/sounds/0')).status, 401)
                preview = await c.get('/sounds/play/' + name)
                self.assertEqual(preview.content_type, 'audio/wav')
                self.assertEqual(await preview.read(), wav())
                self.assertEqual((await c.post('/sounds/delete/' + name, data={'csrf':'bad'})).status, 403)
                self.assertEqual((await c.post('/sounds/delete/' + name, data={'csrf':csrf}, allow_redirects=False)).status, 303)
                self.assertFalse(files[0].exists())
                # Refuse a symlinked library, including writes outside the dedicated folder.
                (root/'tactula-sounds').rmdir()
                (root/'tactula-sounds').symlink_to(data, target_is_directory=True)
                self.assertEqual((await c.post('/sounds/upload', data=form(), allow_redirects=False)).status, 503)

    async def test_ingress_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            async with TestClient(TestServer(create_app(False, tmp))) as c:
                self.assertEqual((await c.get('/sounds')).status, 403)
