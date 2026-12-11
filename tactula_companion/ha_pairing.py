"""Targeted Home Assistant MQTT pairing requests (no credentials in probes)."""
import asyncio
import json
import os
import re
from aiohttp import ClientSession, ClientTimeout


def device_topic(device_id):
    if not re.fullmatch(r'(?:touchdeck|tactula)_[0-9a-f]{6}', device_id):
        raise ValueError('Invalid Tactula identifier')
    return device_id.replace('_', '/', 1) + '/companion/pair/'


def request_message(device_id, request_id, mode="probe"):
    if not re.fullmatch(r'(?:touchdeck|tactula)_[0-9a-f]{6}', device_id):
        raise ValueError('Invalid Tactula identifier')
    return {'topic': device_topic(device_id) + 'request',
            'payload': json.dumps({'version': 1, 'request_id': request_id, 'expires_in': 120, 'mode': mode}, separators=(',', ':')),
            'qos': 0, 'retain': False}


async def publish_request(device_id, request_id, mode="probe"):
    payload = request_message(device_id, request_id, mode)
    token = os.getenv('SUPERVISOR_TOKEN')
    if not token:
        raise RuntimeError('Supervisor unavailable')
    async with ClientSession(timeout=ClientTimeout(total=8)) as session:
        async with session.post('http://supervisor/core/api/services/mqtt/publish',
                                headers={'Authorization': 'Bearer ' + token}, json=payload,
                                allow_redirects=False) as response:
            if response.status != 200:
                raise RuntimeError('MQTT publish failed')


def matching_decision(event, device_id, request_id):
    if not isinstance(event, dict) or event.get('topic') != device_topic(device_id) + 'response':
        return None
    try:
        body = json.loads(event.get('payload', ''))
        if not isinstance(body, dict):
            return None
        if (body.get('version') == 1 and body.get('mode') == 'confirm' and
            body.get('device_id') == device_id and body.get('request_id') == request_id and
            body.get('status') in ('accepted', 'declined', 'expired')):
            return body['status']
    except (ValueError, TypeError):
        pass
    return None


async def confirm_request(device_id, request_id):
    token = os.getenv('SUPERVISOR_TOKEN')
    if not token:
        raise RuntimeError('Supervisor unavailable')
    topic = device_topic(device_id) + 'response'
    async with ClientSession(timeout=ClientTimeout(total=None, connect=8)) as session:
        async with session.ws_connect('ws://supervisor/core/websocket', max_msg_size=65536) as ws:
            async with asyncio.timeout(10):
                if (await ws.receive_json()).get('type') != 'auth_required':
                    raise RuntimeError('Unexpected HA authentication response')
                await ws.send_json({'type':'auth','access_token':token})
                if (await ws.receive_json()).get('type') != 'auth_ok':
                    raise RuntimeError('HA authentication failed')
                await ws.send_json({'id':1,'type':'mqtt/subscribe','topic':topic})
                reply = await ws.receive_json()
                if reply.get('id') != 1 or not reply.get('success'):
                    raise RuntimeError('MQTT subscription unavailable')
                await publish_request(device_id, request_id, 'confirm')
            try:
                async with asyncio.timeout(125):
                    while True:
                        msg = await ws.receive_json()
                        if msg.get('type') == 'event' and msg.get('id') == 1:
                            decision = matching_decision(msg.get('event'), device_id, request_id)
                            if decision:
                                return decision
            except TimeoutError:
                return 'expired'
