import re
import tempfile
from aiohttp.test_utils import AioHTTPTestCase
from app import create_app

class Tests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        return create_app(True,self.tmp.name)

    async def test_pair_heartbeat_unpair(self):
        r=await self.client.get('/')
        csrf=re.search(r'name="csrf" value="([^"]+)"',await r.text())[1]
        self.assertEqual((await self.client.post('/pairing',data={'csrf':'bad'})).status,403)
        r=await self.client.post('/pairing',data={'csrf':csrf})
        token=(await r.text()).splitlines()[1]
        payload=dict(id='test',name='<test>',model='S3',firmware='2.0.0-beta.3',width=320,height=480,pairing_token=token)
        r=await self.client.post('/api/v1/pair',json=payload)
        self.assertEqual(r.status,201)
        auth={'Authorization':'Bearer '+(await r.json())['token']}
        self.assertEqual((await self.client.post('/api/v1/pair',json=payload)).status,401)
        self.assertEqual((await self.client.post('/api/v1/devices/test/heartbeat')).status,401)
        self.assertEqual((await self.client.post('/api/v1/devices/test/heartbeat',headers=auth)).status,200)
        devices=(await (await self.client.get('/api/v1/devices')).json())['devices']
        self.assertTrue(devices[0]['online'])
        self.assertNotIn('token_hash',devices[0])
        self.assertIn('&lt;test&gt;',await (await self.client.get('/')).text())
        self.assertEqual((await self.client.post('/unpair',data={'csrf':csrf,'id':'test'},allow_redirects=False)).status,303)
        self.assertEqual((await self.client.post('/api/v1/devices/test/heartbeat',headers=auth)).status,401)

    async def test_health(self):
        self.assertEqual((await (await self.client.get('/api/v1/health')).json())['version'],'0.2.0')

class IngressTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        return create_app(False,self.tmp.name)

    async def test_direct_access_denied(self):
        self.assertEqual((await self.client.get('/',headers={'X-Forwarded-For':'172.30.32.2'})).status,403)

class PersistenceTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        return create_app(True,self.tmp.name)

    async def test_persistence(self):
        import sqlite3
        from pathlib import Path
        from aiohttp.test_utils import TestClient, TestServer
        csrf=re.search(r'name="csrf" value="([^"]+)"',await (await self.client.get('/')).text())[1]
        token=(await (await self.client.post('/pairing',data={'csrf':csrf})).text()).splitlines()[1]
        r=await self.client.post('/api/v1/pair',json=dict(id='p4',name='Bedroom',model='P4',firmware='2.0.0-beta.3',width=1280,height=800,pairing_token=token))
        self.assertEqual(r.status,201)
        with sqlite3.connect(Path(self.tmp.name)/'devices.sqlite3') as db:
            db.execute('UPDATE devices SET last_seen=0')
        async with TestClient(TestServer(create_app(True,self.tmp.name))) as client:
            devices=(await (await client.get('/api/v1/devices')).json())['devices']
            self.assertEqual(devices[0]['id'],'p4')
            self.assertFalse(devices[0]['online'])
