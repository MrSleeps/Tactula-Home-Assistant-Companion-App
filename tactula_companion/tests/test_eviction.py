import io, json, tempfile, unittest
from pathlib import Path
from aiohttp import web
from PIL import Image
from wallpapers import install, MIB

class EvictionTests(unittest.IsolatedAsyncioTestCase):
    async def test_remote_eviction_protects_manual_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp)
            importer=install(web.Application(),data,'csrf','test',remote_cache_mib=1)
            async def add(color):
                b=io.BytesIO(); Image.new('RGB',(100,100),color).save(b,'PNG')
                return (await importer(b.getvalue(),color,'bing','credit','https://example.com'))[0]['id']
            old=await add('red'); protected=await add('blue')
            root=data/'wallpapers'
            (data/'galleries.json').write_text(json.dumps({'galleries':{'g':{'images':[protected]}}}))
            with (root/old/'padding').open('wb') as f: f.truncate(MIB)
            fresh=await add('green')
            self.assertFalse((root/old).exists())
            self.assertTrue((root/protected).exists())
            self.assertTrue((root/fresh).exists())
