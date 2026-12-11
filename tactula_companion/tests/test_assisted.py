import json
import re
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from aiohttp.test_utils import AioHTTPTestCase
from app import create_app
from ha_pairing import request_message

class ProtocolTests(unittest.TestCase):
    def test_target(self):
        m=request_message('touchdeck_abcdef','abc')
        self.assertEqual(m['topic'],'touchdeck/abcdef/companion/pair/request')
        self.assertEqual(request_message('tactula_abcdef','abc'), dict(m, topic='tactula/abcdef/companion/pair/request'))
        self.assertFalse(m['retain'])
        self.assertEqual(json.loads(m['payload'])['mode'],'probe')
        for bad in ('touchdeck_#','touchdeck_abcdef/+', 'tactula_abcdef/+', 'tactula_#', 'other'):
            with self.assertRaises(ValueError): request_message(bad,'abc')

class AssistedTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        return create_app(True,self.tmp.name)

    async def test_publish_target_only(self):
        csrf=re.search(r'id="ha-csrf" type="hidden" value="([^"]+)"',await (await self.client.get('/')).text())[1]
        with patch('app.mqtt_ready', AsyncMock(return_value=True)), patch('app.discover',AsyncMock(return_value={'status':'ok','devices':[{'id':'touchdeck_abcdef'}]})), patch('app.publish_request',AsyncMock()) as pub:
            path='/api/v1/assisted-request'
            self.assertEqual((await self.client.post(path,data={'id':'touchdeck_abcdef','csrf':'bad'})).status,403)
            self.assertEqual((await self.client.post(path,data={'id':'touchdeck_123456','csrf':csrf})).status,404)
            r=await self.client.post(path,data={'id':'touchdeck_abcdef','csrf':csrf})
            self.assertEqual(r.status,200)
            self.assertEqual((await r.json())['status'],'published')
            pub.assert_awaited_once()
            self.assertEqual((await self.client.post(path,data={'id':'touchdeck_abcdef','csrf':csrf})).status,429)
            self.assertEqual((await (await self.client.get('/api/v1/devices')).json())['devices'],[])


class ConfirmationTests(unittest.TestCase):
    def test_matching_decision(self):
        from ha_pairing import matching_decision
        event={'topic':'touchdeck/abcdef/companion/pair/response','payload':json.dumps({'version':1,'mode':'confirm','device_id':'touchdeck_abcdef','request_id':'a','status':'accepted'})}
        self.assertEqual(matching_decision(event,'touchdeck_abcdef','a'),'accepted')
        self.assertIsNone(matching_decision(event,'touchdeck_abcdef','b'))
        self.assertIsNone(matching_decision(event,'touchdeck_123456','a'))
        self.assertIsNone(matching_decision({'topic':event['topic'],'payload':'[]'},'touchdeck_abcdef','a'))

class ConfirmationEndpointTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        return create_app(True,self.tmp.name)

    async def test_confirmation_does_not_register(self):
        import asyncio
        csrf=re.search(r'id="ha-csrf" type="hidden" value="([^"]+)"',await (await self.client.get('/')).text())[1]
        with patch('app.mqtt_ready', AsyncMock(return_value=True)), patch('app.discover',AsyncMock(return_value={'status':'ok','devices':[{'id':'touchdeck_abcdef'}]})),patch('app.confirm_request',AsyncMock(return_value='accepted')):
            response=await self.client.post('/api/v1/assisted-confirm',data={'id':'touchdeck_abcdef','csrf':csrf})
            self.assertEqual(response.status,202)
            rid=(await response.json())['request_id']
            await asyncio.sleep(0)
            result=await (await self.client.get('/api/v1/assisted-confirm/'+rid)).json()
            self.assertEqual(result['status'],'accepted')
            self.assertEqual((await (await self.client.get('/api/v1/devices')).json())['devices'],[])


    async def test_mqtt_disconnected_blocks_assisted_pairing(self):
        csrf=re.search(r'id="ha-csrf" type="hidden" value="([^"]+)"',await (await self.client.get('/')).text())[1]
        device={'id':'touchdeck_abcdef','name':'Office','model':'S3','firmware':'2.0.0'}
        with patch('app.discover',AsyncMock(return_value={'status':'ok','devices':[device]})), patch('app.mqtt_ready',AsyncMock(return_value=False)), patch('app.publish_request',AsyncMock()) as pub, patch('app.secure_request',AsyncMock()) as secure, patch('app.confirm_request',AsyncMock()) as confirm:
            response=await self.client.get('/api/v1/discovered')
            self.assertFalse((await response.json())['mqtt_ready'])
            for path in ('assisted-request','assisted-confirm','secure-pair'):
                response=await self.client.post('/api/v1/'+path,data={'id':device['id'],'csrf':csrf})
                self.assertEqual(response.status,503)
                self.assertIn('MQTT is unavailable',await response.text())
            pub.assert_not_awaited()
            secure.assert_not_awaited()
            confirm.assert_not_awaited()
