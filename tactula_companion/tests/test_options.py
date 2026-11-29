import json
import tempfile
import unittest
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
from app import create_app, read_options

class OptionsTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'options.json'
            self.assertTrue(read_options(path)['wallpaper_delivery'])
            path.write_text(json.dumps(dict(wallpaper_delivery=False,wallpaper_storage_mib=4096,log_level='debug')))
            options=read_options(path)
            self.assertEqual(options['wallpaper_storage_mib'],4096)
            async with TestClient(TestServer(create_app(True,tmp,wallpaper_delivery=False,wallpaper_storage_mib=4096))) as client:
                self.assertEqual((await client.get('/api/v1/delivery/manifest')).status,503)
                self.assertEqual((await client.get('/api/v1/devices')).status,200)
                self.assertEqual((await (await client.get('/api/v1/wallpapers/storage')).json())['limit_mib'],4096)
            for bad in [dict(wallpaper_delivery='false'),dict(wallpaper_storage_mib=True),dict(log_level='trace')]:
                path.write_text(json.dumps(bad))
                with self.assertRaises(ValueError): read_options(path)
