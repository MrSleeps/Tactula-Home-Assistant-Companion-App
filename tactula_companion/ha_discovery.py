"""Read existing MQTT devices from Home Assistant's device registry."""
import asyncio
import os
from aiohttp import ClientSession, ClientTimeout


# Canonical MQTT model strings and unrotated panel dimensions.
MODEL_DISPLAY_SIZES = {
    'tactula jc3248w535': (320, 480),
    'tactula jc8012p4a1c': (1280, 800),
    'tactula waveshare esp32-p4 7b': (1024, 600),
}


def default_display_size(model):
    return MODEL_DISPLAY_SIZES.get(model.lower(), (320, 480))


def select_devices(records):
    result = []
    for device in records:
        if not isinstance(device, dict):
            continue
        model = str(device.get('model') or '')
        if model.lower() not in MODEL_DISPLAY_SIZES:
            continue
        identifiers = device.get('identifiers') or []
        ids = [i[1] for i in identifiers if isinstance(i, (list, tuple)) and len(i) == 2 and i[0] == 'mqtt' and isinstance(i[1], str) and i[1].startswith(('touchdeck_', 'tactula_'))]
        if not ids or device.get('disabled_by'):
            continue
        result.append({'id': ids[0], 'name': device.get('name_by_user') or device.get('name') or ids[0], 'model': model, 'firmware': device.get('sw_version') or 'Unknown'})
    return sorted(result, key=lambda d: str(d['name']).casefold())


async def discover():
    token = os.getenv('SUPERVISOR_TOKEN')
    if not token:
        return {'status': 'unavailable', 'devices': []}
    try:
        async with asyncio.timeout(8):
            async with ClientSession(timeout=ClientTimeout(total=8)) as session:
                async with session.ws_connect('ws://supervisor/core/websocket', max_msg_size=8*1024*1024) as ws:
                    if (await ws.receive_json()).get('type') != 'auth_required':
                        raise ValueError('Unexpected authentication response')
                    await ws.send_json({'type': 'auth', 'access_token': token})
                    if (await ws.receive_json()).get('type') != 'auth_ok':
                        raise ValueError('Authentication failed')
                    await ws.send_json({'id': 1, 'type': 'config/device_registry/list'})
                    response = await ws.receive_json()
                    if response.get('id') != 1 or not response.get('success') or not isinstance(response.get('result'), list):
                        raise ValueError('Registry unavailable')
                    return {'status': 'ok', 'devices': select_devices(response['result'])}
    except Exception:
        # Never return Supervisor credentials or upstream response bodies.
        return {'status': 'error', 'devices': []}
