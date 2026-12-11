import unittest
from cryptography.hazmat.primitives.asymmetric import ec
from secure_pairing import public_hex, derive, code, proof, valid

class SecureProtocol(unittest.TestCase):
    def test_keys_and_proofs(self):
        a,b=ec.generate_private_key(ec.SECP256R1()),ec.generate_private_key(ec.SECP256R1())
        ap,bp=public_hex(a),public_hex(b)
        args=('touchdeck_abcdef','1'*32,ap,bp)
        ka=derive(a,bp,*args);kb=derive(b,ap,*args)
        self.assertEqual(ka,kb)
        self.assertEqual(code(ka),code(kb))
        self.assertTrue(valid(ka,'accept',proof(kb,'accept')))
        self.assertFalse(valid(ka,'saved',proof(kb,'accept')))
        self.assertNotEqual(ka,derive(a,bp,args[0],'2'*32,ap,bp))
        with self.assertRaises(ValueError): derive(a,'04'+'0'*128,*args)

import asyncio
import re
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch
from aiohttp.test_utils import AioHTTPTestCase
from app import create_app

class PairLifecycle(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        return create_app(True,self.tmp.name)

    async def test_persistent_pair_and_unpair(self):
        device={'id':'touchdeck_abcdef','name':'Office','model':'tactula JC3248W535','firmware':'dev'}
        key=b'a'*32
        async def simulate(device_id,rid,record,prepare,finalize,rollback):
            self.assertEqual(device_id,device['id']);prepare(key);finalize();return 'paired'
        csrf=re.search(r'id="ha-csrf" type="hidden" value="([^"]+)"',await (await self.client.get('/')).text())[1]
        with patch('app.mqtt_ready', AsyncMock(return_value=True)), patch('app.discover',AsyncMock(return_value={'status':'ok','devices':[device]})),patch('app.secure_request',simulate),patch('app.revoke_device',AsyncMock(return_value=True)) as revoke:
            path='/api/v1/secure-pair'
            self.assertEqual((await self.client.post(path,data={'id':device['id'],'csrf':'bad'})).status,403)
            r=await self.client.post(path,data={'id':device['id'],'csrf':csrf});self.assertEqual(r.status,202)
            await asyncio.sleep(0)
            result=await (await self.client.get('/api/v1/assisted-confirm/'+(await r.json())['request_id'])).json()
            self.assertEqual(result['status'],'paired')
            devices=(await (await self.client.get('/api/v1/devices')).json())['devices'];self.assertEqual(devices[0]['id'],device['id']);self.assertNotIn('key',devices[0])
            with sqlite3.connect(Path(self.tmp.name)/'devices.sqlite3') as db:
                self.assertEqual(db.execute('SELECT key,state FROM secure_keys').fetchone(),(key,'paired'))
            self.assertEqual((await self.client.post(path,data={'id':device['id'],'csrf':csrf})).status,409)
            self.assertEqual((await self.client.post('/unpair',data={'id':device['id'],'csrf':csrf},allow_redirects=False)).status,303)
            revoke.assert_awaited_once_with(device['id'],key)
            self.assertEqual((await (await self.client.get('/api/v1/devices')).json())['devices'],[])

class ExchangeTests(unittest.IsolatedAsyncioTestCase):
    async def test_exchange_waits_for_browser_and_valid_proof(self):
        import json
        import os
        from secure_pairing import secure_request
        device,rid='tactula_abcdef','a'*32
        queue=asyncio.Queue()
        queue.put_nowait({'type':'auth_required'})
        sent=[]
        server_key=None
        readiness_checks=0
        class Context:
            def __init__(self,value): self.value=value
            async def __aenter__(self): return self.value
            async def __aexit__(self,*args): pass
        class Socket:
            async def receive_json(self): return await queue.get()
            async def send_json(self,body):
                if body['type']=='auth': queue.put_nowait({'type':'auth_ok'})
                elif body['type']=='mqtt/subscribe': queue.put_nowait({'id':1,'success':True})
        def reply(status,**fields):
            payload=dict(version=2,device_id=device,request_id=rid,status=status,**fields)
            queue.put_nowait({'type':'event','id':1,'event':{'topic':'touchdeck/abcdef/companion/pair/response','payload':json.dumps(payload)}})
        class Session:
            def ws_connect(self,*a,**kw): return Context(Socket())
            def post(self,*a,**kw):
                nonlocal server_key, readiness_checks
                assert kw['json']['topic'].startswith('touchdeck/abcdef/companion/pair/')
                body=json.loads(kw['json']['payload']);sent.append(body['mode'])
                if body['mode']=='listener_ready':
                    readiness_checks+=1
                    if readiness_checks>1:
                        queue.put_nowait({'type':'event','id':1,'event':{'topic':kw['json']['topic'],'payload':kw['json']['payload'],'retain':False}})
                elif body['mode']=='pair':
                    if readiness_checks != 2: raise AssertionError('Pair sent before listener ready')
                    priv=ec.generate_private_key(ec.SECP256R1());pub=public_hex(priv)
                    server_key=derive(priv,body['public'],device,rid,body['public'],pub)
                    reply('hello',public=pub)
                    reply('accepted',proof='0'*64)
                    reply('accepted',proof=proof(server_key,'accept'))
                elif body['mode']=='commit':
                    if not valid(server_key,'commit',body['proof']): raise AssertionError('Invalid commit')
                    reply('saved',proof=proof(server_key,'saved'))
                return Context(type('Response',(),{'status':200})())
        record={'verified':asyncio.Event()}; prepared=[]; finalized=[]
        with patch.dict(os.environ,{'SUPERVISOR_TOKEN':'test'}),patch('secure_pairing.ClientSession',lambda **kw: Context(Session())):
            task=asyncio.create_task(secure_request(device,rid,record,prepared.append,lambda:finalized.append(True),lambda:None))
            for _ in range(100):
                if record.get('status')=='compare': break
                await asyncio.sleep(0.02)
            self.assertEqual(record['status'],'compare')
            self.assertEqual(record['code'],code(server_key))
            self.assertEqual(prepared,[])
            self.assertEqual(sent,['listener_ready','listener_ready','pair'])
            record['verified'].set()
            self.assertEqual(await asyncio.wait_for(task,2),'paired')
            self.assertEqual(prepared,[server_key]);self.assertEqual(finalized,[True])

class RetryTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        return create_app(True,self.tmp.name)

    async def test_resume_cancel_retry(self):
        device={'id':'touchdeck_abcdef','name':'Office','model':'tactula JC3248W535','firmware':'dev'}
        async def pending(*args):
            await asyncio.Event().wait()
        csrf=re.search(r'id="ha-csrf" type="hidden" value="([^"]+)"',await (await self.client.get('/')).text())[1]
        with patch('app.mqtt_ready', AsyncMock(return_value=True)), patch('app.discover',AsyncMock(return_value={'status':'ok','devices':[device]})),patch('app.secure_request',pending):
            data={'id':device['id'],'csrf':csrf}
            first=await self.client.post('/api/v1/secure-pair',data=data)
            rid=(await first.json())['request_id']
            second=await self.client.post('/api/v1/secure-pair',data=data)
            self.assertEqual(second.status,202)
            self.assertEqual((await second.json())['request_id'],rid)
            cancel='/api/v1/assisted-confirm/'+rid+'/cancel'
            self.assertEqual((await self.client.post(cancel,data={'csrf':'bad'})).status,403)
            self.assertEqual((await self.client.post(cancel,data={'csrf':csrf})).status,200)
            self.assertEqual((await (await self.client.get('/api/v1/assisted-confirm/'+rid)).json())['status'],'cancelled')
            third=await self.client.post('/api/v1/secure-pair',data=data)
            self.assertEqual(third.status,202)
            self.assertNotEqual((await third.json())['request_id'],rid)
