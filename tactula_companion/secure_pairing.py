"""Authenticated pairing transcript. Compare the code on both trusted UIs."""
import asyncio
import hashlib
import hmac
import json
import os
import re
from aiohttp import ClientSession, ClientTimeout
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def public_hex(private):
    return private.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint).hex()


def derive(private, peer, device, request, app_public, device_public):
    if not re.fullmatch(r'04[0-9a-f]{128}', peer):
        raise ValueError('Invalid public key')
    shared = private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(peer)))
    transcript = '|'.join(('tactula-pair-v2', device, request, app_public, device_public)).encode('ascii')
    return hashlib.sha256(shared + transcript).digest()


def proof(key, label):
    return hmac.digest(key, label.encode('ascii'), 'sha256').hex()


def code(key):
    raw = f'{int(proof(key, "code")[:12], 16) % 1000000000000:012d}'
    return "-".join(raw[i:i+4] for i in (0,4,8))


def valid(key, label, received):
    return isinstance(received, str) and hmac.compare_digest(proof(key, label), received)


async def wait_subscription(session, ws, token, topic, record=None):
    """An HA subscription result is not proof the broker has subscribed yet."""
    import secrets
    nonce = secrets.token_hex(16)
    payload = json.dumps({'mode': 'listener_ready', 'nonce': nonce}, separators=(',', ':'))
    if record is not None:
        record['diagnostic'] = 'Checking MQTT response listener…'
    for _ in range(8):
        async with session.post('http://supervisor/core/api/services/mqtt/publish',
            headers={'Authorization': 'Bearer '+token},
            json={'topic':topic,'payload':payload,'qos':0,'retain':False},
            timeout=ClientTimeout(total=3),allow_redirects=False) as response:
            if response.status != 200:
                raise RuntimeError('MQTT listener check publish failed')
        try:
            async with asyncio.timeout(0.75):
                while True:
                    msg = await ws.receive_json()
                    if not isinstance(msg,dict) or msg.get('type')!='event' or msg.get('id')!=1:
                        continue
                    event=msg.get('event')
                    if not isinstance(event,dict) or event.get('topic')!=topic or event.get('retain'):
                        continue
                    body=event.get('payload')
                    try: body=body if isinstance(body,dict) else json.loads(body)
                    except (TypeError,ValueError): continue
                    if body=={'mode':'listener_ready','nonce':nonce}:
                        if record is not None:
                            record['diagnostic']='MQTT listener verified. Waiting for touchscreen verification code…'
                        return
        except TimeoutError:
            continue
    if record is not None:
        record['diagnostic']='MQTT response listener did not receive its readiness check.'
    raise RuntimeError('MQTT response subscription not ready')


async def secure_request(device, request, record, prepare, finalize, rollback):
    """Commit only after a verified acceptance and device storage acknowledgement.

    The physical user must compare codes; MQTT alone is not trusted to authenticate
    peers. The pending credential is persisted before sending commit to avoid
    granting an untracked key if the app restarts.
    """
    token = os.getenv('SUPERVISOR_TOKEN')
    if not token:
        raise RuntimeError('Supervisor unavailable')
    base = 'touchdeck/' + device[10:] + '/companion/pair/'
    private = ec.generate_private_key(ec.SECP256R1())
    app_public = public_hex(private)
    key = None
    prepared = False
    completed = False
    commit_sent = False
    async with ClientSession(timeout=ClientTimeout(total=None, connect=8)) as session:
        async def publish(mode, **fields):
            body = dict(version=2, request_id=request, mode=mode, **fields)
            async with session.post('http://supervisor/core/api/services/mqtt/publish',
                headers={'Authorization':'Bearer '+token}, json={'topic':base+'request','payload':json.dumps(body,separators=(',',':')),'qos':0,'retain':False}, timeout=ClientTimeout(total=8),allow_redirects=False) as response:
                if response.status != 200:
                    raise RuntimeError('MQTT publish failed')
        try:
            async with session.ws_connect('ws://supervisor/core/websocket',max_msg_size=65536) as ws:
                async with asyncio.timeout(20):
                    if (await ws.receive_json()).get('type') != 'auth_required': raise RuntimeError('HA authentication unavailable')
                    await ws.send_json({'type':'auth','access_token':token})
                    if (await ws.receive_json()).get('type') != 'auth_ok': raise RuntimeError('HA authentication failed')
                    await ws.send_json({'id':1,'type':'mqtt/subscribe','topic':base+'response'})
                    reply=await ws.receive_json()
                    if reply.get('id') != 1 or not reply.get('success'): raise RuntimeError('MQTT subscription failed')
                    await wait_subscription(session, ws, token, base+'response', record)
                    await publish('pair', public=app_public, expires_in=120)
                async with asyncio.timeout(120):
                    while True:
                        msg=await ws.receive_json()
                        if msg.get('type') != 'event' or msg.get('id') != 1: continue
                        event=msg.get('event')
                        if not isinstance(event,dict) or event.get('topic') != base+'response': continue
                        try:
                            payload=event.get('payload','')
                            body=payload if isinstance(payload,dict) else json.loads(payload)
                        except (ValueError,TypeError): continue
                        if not isinstance(body,dict) or body.get('version')!=2 or body.get('device_id')!=device or body.get('request_id')!=request: continue
                        if body.get('mode') not in (None,'pair') or event.get('retain'): continue
                        status=body.get('status')
                        if status=='hello' and key is None:
                            peer=body.get('public')
                            try: key=derive(private,peer,device,request,app_public,peer)
                            except (ValueError,TypeError):
                                record['diagnostic']='Invalid device public key received'
                                continue
                            record['code']=code(key)
                            record['status']='compare'
                        elif key and status=='accepted' and not prepared and valid(key,'accept',body.get('proof')):
                            # Both physical and browser confirmation are required.
                            await record['verified'].wait()
                            prepare(key)
                            prepared=True
                            record['status']='saving'
                            commit_sent=True
                            await publish('commit',proof=proof(key,'commit'))
                        elif key and prepared and status=='saved' and valid(key,'saved',body.get('proof')):
                            finalize()
                            completed=True
                            return 'paired'
                        elif key and status in ('declined','expired','error') and valid(key,status,body.get('proof')):
                            return 'incomplete' if prepared else status
        except TimeoutError:
            return 'incomplete' if prepared else 'expired'
        finally:
            if prepared and not completed and not commit_sent:
                rollback()
            # After commit has been sent, retain pending key for explicit recovery.


async def check_devices(keys):
    """One fresh challenge per device; only a matching HMAC proves liveness."""
    import secrets
    token = os.getenv('SUPERVISOR_TOKEN')
    if not token or not keys:
        return set()
    challenges = {device:secrets.token_hex(16) for device in keys}
    alive = set()
    async with ClientSession(timeout=ClientTimeout(total=None,connect=8)) as session:
        async with session.ws_connect('ws://supervisor/core/websocket',max_msg_size=65536) as ws:
            async with asyncio.timeout(20):
                if (await ws.receive_json()).get('type')!='auth_required': return alive
                await ws.send_json({'type':'auth','access_token':token})
                if (await ws.receive_json()).get('type')!='auth_ok': return alive
                await ws.send_json({'id':1,'type':'mqtt/subscribe','topic':'touchdeck/+/companion/pair/response'})
                reply=await ws.receive_json()
                if reply.get('id')!=1 or not reply.get('success'): return alive
                await wait_subscription(session, ws, token, 'touchdeck/'+next(iter(keys))[10:]+'/companion/pair/response')
                for device,key in keys.items():
                    nonce=challenges[device]
                    message={'version':2,'mode':'heartbeat','request_id':nonce,'proof':proof(key,'challenge:'+nonce)}
                    async with session.post('http://supervisor/core/api/services/mqtt/publish',headers={'Authorization':'Bearer '+token},json={'topic':'touchdeck/'+device[10:]+'/companion/pair/request','payload':json.dumps(message,separators=(',',':')),'qos':0,'retain':False},timeout=ClientTimeout(total=3),allow_redirects=False) as response:
                        if response.status!=200: continue
            try:
                async with asyncio.timeout(5):
                    while len(alive)<len(keys):
                        msg=await ws.receive_json()
                        if msg.get('type')!='event' or msg.get('id')!=1: continue
                        event=msg.get('event')
                        if not isinstance(event,dict): continue
                        try:
                            payload=event.get('payload','')
                            body=payload if isinstance(payload,dict) else json.loads(payload)
                        except (ValueError,TypeError): continue
                        if not isinstance(body,dict): continue
                        device=body.get('device_id')
                        if not isinstance(device,str) or device not in keys: continue
                        nonce=challenges[device]
                        if (event.get('topic')=='touchdeck/'+device[10:]+'/companion/pair/response' and body.get('version')==2 and body.get('mode')=='heartbeat' and body.get('status')=='online' and body.get('request_id')==nonce and valid(keys[device],'heartbeat:'+nonce,body.get('proof'))):
                            alive.add(device)
            except TimeoutError:
                pass
    return alive


async def revoke_device(device, key):
    import secrets
    token = os.getenv('SUPERVISOR_TOKEN')
    if not token:
        return False
    nonce = secrets.token_hex(16)
    message = {'version':2,'mode':'revoke','request_id':nonce,'proof':proof(key,'revoke:'+nonce)}
    async with ClientSession(timeout=ClientTimeout(total=5)) as session:
        async with session.post('http://supervisor/core/api/services/mqtt/publish',headers={'Authorization':'Bearer '+token},json={'topic':'touchdeck/'+device[10:]+'/companion/pair/request','payload':json.dumps(message,separators=(',',':')),'qos':0,'retain':False},allow_redirects=False) as response:
            return response.status==200
