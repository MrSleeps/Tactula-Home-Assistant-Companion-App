import re
import tempfile
from aiohttp.test_utils import AioHTTPTestCase
from app import create_app, VERSION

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
        token=(await r.json())['token']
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
        self.assertEqual((await self.client.post('/rename-device',data={'csrf':'bad','id':'test','name':'Bedroom'})).status,403)
        self.assertEqual((await self.client.post('/rename-device',data={'csrf':csrf,'id':'test','name':' '})).status,400)
        self.assertEqual((await self.client.post('/rename-device',data={'csrf':csrf,'id':'test','name':'Bedroom'})).status,200)
        renamed=(await (await self.client.get('/api/v1/devices')).json())['devices'][0]
        self.assertEqual((renamed['id'],renamed['name']),('test','Bedroom'))
        self.assertEqual((await self.client.post('/api/v1/devices/test/heartbeat',headers=auth)).status,200)
        self.assertEqual((await self.client.post('/unpair',data={'csrf':csrf,'id':'test'},allow_redirects=False)).status,303)
        self.assertEqual((await self.client.post('/api/v1/devices/test/heartbeat',headers=auth)).status,401)

    async def test_health(self):
        self.assertEqual((await (await self.client.get('/api/v1/health')).json())['version'],VERSION)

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
        token=(await (await self.client.post('/pairing',data={'csrf':csrf})).json())['token']
        r=await self.client.post('/api/v1/pair',json=dict(id='p4',name='Bedroom',model='P4',firmware='2.0.0-beta.3',width=1280,height=800,pairing_token=token))
        self.assertEqual(r.status,201)
        from contextlib import closing
        with closing(sqlite3.connect(Path(self.tmp.name)/'devices.sqlite3')) as db, db:
            db.execute('UPDATE devices SET last_seen=0')
        async with TestClient(TestServer(create_app(True,self.tmp.name))) as client:
            devices=(await (await client.get('/api/v1/devices')).json())['devices']
            self.assertEqual(devices[0]['id'],'p4')
            self.assertFalse(devices[0]['online'])

    async def test_cancel_pairing(self):
        csrf=re.search(r'name="csrf" value="([^"]+)"',await (await self.client.get('/')).text())[1]
        token=(await (await self.client.post('/pairing',data={'csrf':csrf})).json())['token']
        self.assertEqual((await self.client.post('/pairing/cancel',data={'csrf':'bad'})).status,403)
        self.assertEqual((await self.client.post('/pairing/cancel',data={'csrf':csrf})).status,200)
        payload=dict(id='s3',name='Office',model='S3',firmware='2.0.0-beta.3',width=320,height=480,pairing_token=token)
        self.assertEqual((await self.client.post('/api/v1/pair',json=payload)).status,401)


class TransportTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        return create_app(False,self.tmp.name,device_tls=True)

    async def test_http_device_api_denied(self):
        for path in ('/api/v1/pair','/api/v1/devices/test/heartbeat'):
            r=await self.client.post(path,headers={'X-Forwarded-Proto':'https','X-Forwarded-For':'172.30.32.2'})
            self.assertEqual(r.status,403)

    async def test_tls_separation(self):
        import ssl, subprocess
        from pathlib import Path
        from unittest.mock import patch
        from aiohttp.test_utils import TestClient, TestServer
        directory=Path(self.tmp.name)
        cert,key=directory/'cert.pem',directory/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
        server_ssl=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server_ssl.load_cert_chain(cert,key)
        client_ssl=ssl.create_default_context(cafile=str(cert))
        # Emulate the Supervisor peer for the admin listener only.
        with patch('app.INGRESS_IP','127.0.0.1'):
            csrf=re.search(r'name="csrf" value="([^"]+)"',await (await self.client.get('/')).text())[1]
            token=(await (await self.client.post('/pairing',data={'csrf':csrf})).json())['token']
            server = TestServer(create_app(False,self.tmp.name,device_tls=True), scheme='https')
            await server.start_server(ssl=server_ssl)
            async with TestClient(server) as tls:
                # TestServer's ssl setting is passed at startup through server_kwargs.
                self.assertEqual((await tls.get('/',ssl=client_ssl)).status,403)
                r=await tls.post('/api/v1/pair',ssl=client_ssl,json=dict(id='tls',name='Office',model='S3',firmware='2.0.0-beta.3',width=320,height=480,pairing_token=token))
                self.assertEqual(r.status,201)
                auth={'Authorization':'Bearer '+(await r.json())['token']}
                self.assertEqual((await tls.post('/api/v1/devices/tls/heartbeat',ssl=client_ssl,headers=auth)).status,200)
                self.assertEqual((await tls.get('/api/v1/devices',ssl=client_ssl)).status,403)
