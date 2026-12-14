from layout_copy import install as install_layout_copy
from galleries import install as install_galleries
from delivery import install as install_delivery, gallery_snapshot
"""Tactula Companion: local registry and authenticated device API."""
import hashlib
import html
import logging
import asyncio
import json
import ssl
import os
import secrets
import sqlite3
import time
from pathlib import Path
from ui import chrome
from aiohttp import web
from ha_discovery import discover, default_display_size
from sources import install as install_sources
from media_folders import install as install_media
from immich import install as install_immich
from sounds import install as install_sounds
from wallpapers import install as install_wallpapers
from ha_pairing import publish_request, request_message, confirm_request
from secure_pairing import secure_request, check_devices, revoke_device, advertise_gallery, mqtt_ready
from identity_migration import migration_candidates, migrate_verified, legacy_identity

VERSION = '0.8.17'
ROOT = Path(__file__).resolve().parent
INGRESS_IP = '172.30.32.2'
ONLINE_SECONDS = 90


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def create_app(local_test=False, data_dir=None, device_tls=False, wallpaper_delivery=True, wallpaper_storage_mib=0, remote_cache_mib=1024, smithsonian_api_key="", github_token="", media_root=None):
    pairing_enabled = local_test or device_tls
    started = time.monotonic()
    data = Path(data_dir or os.getenv('TACTULA_DATA_DIR', '/data'))
    data.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(data / 'devices.sqlite3')
    db.row_factory = sqlite3.Row
    db.executescript('''CREATE TABLE IF NOT EXISTS devices (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, model TEXT NOT NULL,
        firmware TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
        ip TEXT NOT NULL, last_seen REAL NOT NULL, token_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS pairing (hash TEXT PRIMARY KEY, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS secure_keys (id TEXT PRIMARY KEY, key BLOB NOT NULL, state TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS display_geometry (id TEXT PRIMARY KEY, rotation INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS device_identity_aliases (id TEXT PRIMARY KEY, legacy_id TEXT UNIQUE NOT NULL);
        CREATE TRIGGER IF NOT EXISTS clear_display_geometry AFTER DELETE ON devices BEGIN DELETE FROM display_geometry WHERE id=OLD.id; END;''')
    with db:
        db.execute("UPDATE devices SET last_seen=0 WHERE id IN (SELECT id FROM secure_keys)")
    os.chmod(data / 'devices.sqlite3', 0o600)
    csrf = secrets.token_urlsafe(32)

    @web.middleware
    async def guard(request, handler):
        device_route = request.path.startswith('/api/v1/delivery/') or request.path == '/api/v1/pair' or (request.path.startswith('/api/v1/devices/') and request.path.endswith('/heartbeat'))
        gallery_route = request.path.startswith('/api/v1/delivery/')
        socket = request.transport.get_extra_info('sockname') if request.transport else None
        gallery_listener = bool(socket and socket[1] == 9274)
        if gallery_route and not wallpaper_delivery:
            raise web.HTTPServiceUnavailable(text="Wallpaper delivery disabled in Home Assistant app configuration")
        if gallery_listener and not gallery_route:
            raise web.HTTPForbidden()
        if not local_test:
            if gallery_route:
                if not gallery_listener: raise web.HTTPForbidden()
            elif device_route:
                if not device_tls or not request.secure:
                    raise web.HTTPForbidden()
            elif request.secure or request.remote != INGRESS_IP:
                raise web.HTTPForbidden()
        response = await handler(request)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
            'Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' blob:; media-src 'self'; base-uri 'none'; form-action 'self'"})
        return response

    def asset_alias(device_id):
        return legacy_identity(db, device_id)

    def rows():
        return [dict(row, online=time.time()-row['last_seen'] < ONLINE_SECONDS) for row in db.execute('SELECT devices.id,name,model,firmware,width,height,ip,last_seen,rotation FROM devices LEFT JOIN display_geometry ON devices.id=display_geometry.id ORDER BY name')]

    async def overview(request):
        devices = rows()
        online = sum(d['online'] for d in devices)
        device_summary = ''.join(
            '<li class="device-row"><div class="device-info"><strong class="device-name">'
            + html.escape(str(d['name'])) + '</strong><span class="device-meta">'
            + html.escape(str(d['model'])) + '</span></div><span class="device-state '
            + ('is-online">Online' if d['online'] else 'is-offline">Offline')
            + '</span></li>' for d in devices
        ) or '<li>No devices registered.</li>'
        body = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Overview · Tactula Companion</title><link rel="stylesheet" href="./style.css?v={VERSION}"><body><main>{chrome(VERSION, 'overview')}<article>
<section><h2>Overview</h2><p>Monitor your Tactula devices and access your shared content.</p></section>
<div class="grid"><section><p>Registered devices</p><h2 id="registered">{len(devices)}</h2></section><section><p>Online devices</p><h2 id="online">{online}</h2></section><section><p>Offline devices</p><h2 id="offline">{len(devices)-online}</h2></section></div>
<section><h2>Device status</h2><p>Updates automatically.</p><ul id="overview-devices" class="device-list">{device_summary}</ul><a href="./devices">Manage devices and pairing</a></section>
<section><h2>Quick access</h2><div class="grid"><div><h2><a href="./wallpapers">Wallpapers</a></h2><p>Manage your image library.</p></div><div><h2><a href="./galleries">Galleries</a></h2><p>Organise and assign images to devices.</p></div><div><h2><a href="./sounds">Sounds</a></h2><p>Manage shared voice cues and alarms.</p></div><div><h2><a href="./sources">Sources</a></h2><p>Configure wallpaper providers.</p></div><div><h2><a href="./media">Media</a></h2><p>Browse Home Assistant media folders.</p></div><div><h2><a href="./diagnostics">Diagnostics</a></h2><p>Inspect Companion service health.</p></div></div></section>
</article></div><footer>Tactula Companion</footer></main><script src="./dashboard.js?v={VERSION}" defer></script></body></html>'''
        return web.Response(text=body, content_type='text/html')

    async def dashboard(request):
        devices = rows()
        pairing_form = f'<form id="pair-form" method="post" action="./pairing"><input type="hidden" name="csrf" value="{csrf}"><button>Create pairing token</button></form>' if pairing_enabled else '<p>Manual pairing is disabled. Pair devices using Home Assistant discovery below.</p>'
        cards = ''.join('<tr>'+''.join('<td>'+html.escape(str(d[k]))+'</td>' for k in ('name','model','firmware'))+f'<td>{d["width"]} × {d["height"]}</td><td>{html.escape(d["ip"] or "Not reported")}</td><td>{"Online" if d["online"] else "Offline"}</td><td><form method="post" action="./unpair"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{html.escape(d["id"], quote=True)}"><button class="danger-action">Unpair</button></form></td></tr>' for d in devices)
        body = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Tactula Companion</title><link rel="stylesheet" href="./style.css?v={VERSION}-devices4"><body><main>{chrome(VERSION, 'devices')}<article><div class="grid"><section><p>Registered devices</p><h2 id="registered">{len(devices)}</h2></section><section><p>Online devices</p><h2 id="online">{sum(d['online'] for d in devices)}</h2></section></div><section id="devices"><h2>Devices</h2><p>Device status updates automatically. Names are local to Companion. Firmware and IP are last reported by the device (older firmware may not report them).</p>{pairing_form}<div class="scroll"><table><thead><tr><th>Name</th><th>Model</th><th>Firmware</th><th>Display</th><th>IP address</th><th>Status</th><th>Actions</th></tr></thead><tbody id="device-rows">{cards or '<tr><td colspan="7">No devices registered.</td></tr>'}</tbody></table></div></section><section id="discovery"><h2>Pair a device</h2><p>Home Assistant must have a working MQTT broker connection before devices can be paired.</p><p id="mqtt-pairing-status" role="status" aria-live="polite">Checking MQTT connection…</p><p id="discovery-status">Checking Home Assistant device registry…</p><input id="ha-csrf" type="hidden" value="{csrf}"><ul id="discovery-list" class="device-list"></ul><p>Pair: compare the code on both screens and confirm in Home Assistant before accepting. Test confirmation is still available for older firmware.</p><p id="ha-pair-status" aria-live="polite"></p></section></article></div><footer>Development build · Tactula v2 ecosystem</footer></main><dialog id="copy-layout-dialog" aria-labelledby="copy-layout-title"><h2 id="copy-layout-title">Copy pages &amp; tiles</h2><p class="copy-intro">Transfer a dashboard layout between your Tactula devices.</p><form id="copy-layout-form"><div class="copy-device-fields"><label class="copy-field" for="copy-source">Copy from<select name="source" id="copy-source" required></select></label><label class="copy-field" for="copy-target">Copy to<select name="target" id="copy-target" required></select></label></div><div class="copy-summary"><strong>Included in the transfer</strong><p>All pages, widgets, portrait and landscape layouts, and custom PNG icons (including on/off variants).</p><p>Device identity, Wi-Fi, Home Assistant pairing and individual device settings are kept.</p></div><details id="copy-auth"><summary>Portal passwords <span class="copy-optional">(if enabled)</span></summary><div class="copy-password-fields"><label class="copy-field">Source portal password<input name="source_password" type="password" autocomplete="off"></label><label class="copy-field">Target portal password<input name="target_password" type="password" autocomplete="off"></label></div><p>Portal requests use HTTP on your local network. Only use passwords on a trusted LAN.</p></details><label class="copy-confirm"><input name="confirm" type="checkbox" value="yes" required><span><strong>Replace the destination layout</strong><span>Existing pages and matching PNG filenames will be replaced. Other target icons are kept.</span></span></label><p id="copy-status" role="status" aria-live="polite"></p><progress id="copy-progress" aria-label="Layout transfer progress" hidden></progress><div class="actions copy-actions"><button id="copy-cancel" class="secondary-action" type="button">Close</button><button id="copy-submit" class="primary-action" type="submit" disabled>Copy layout</button></div></form></dialog><dialog id="rename-dialog"><h2>Edit device name</h2><form id="rename-form"><label>Name <input id="rename-name" type="text" maxlength="100" required></label><p id="rename-status" aria-live="polite"></p><div class="actions"><button type="submit">Save name</button><button type="button" id="rename-cancel">Cancel</button></div></form></dialog><dialog id="pair-dialog"><h2>Pair a Tactula device</h2><p>Enter the server address and token in the Tactula Companion settings when compatible firmware is available.</p><textarea id="pair-token" readonly rows="2" aria-label="Pairing token"></textarea><p id="pair-countdown" aria-live="polite"></p><div class="actions"><button id="pair-copy" type="button">Copy token</button><button id="pair-regenerate" type="button">Regenerate</button><button id="pair-close" type="button">Cancel</button></div></dialog><dialog id="assisted-dialog" aria-labelledby="assisted-title" aria-describedby="assisted-message"><div class="pair-eyebrow">TACTULA COMPANION</div><h2 id="assisted-title">Pair a Tactula device</h2><p id="assisted-device" class="pair-device"></p><p id="assisted-message" role="status" aria-live="polite"></p><div id="assisted-code-panel" hidden><p class="code-label">Verification code</p><div id="assisted-code" class="verification-code"></div><p>Only confirm if the code on your touchscreen is identical.</p></div><div class="actions pair-actions"><button id="cancel-assisted" class="danger-action" type="button" hidden>Cancel request</button><button id="verify-code" class="primary-action" type="button" hidden>Codes match</button><button id="assisted-close" class="secondary-action" type="button" hidden>Close</button></div></dialog><script src="./layout_copy.js?v={VERSION}-copy3" defer></script><script src="./dashboard.js?v={VERSION}-copy1" defer></script></body></html>'''
        return web.Response(text=body, content_type='text/html')

    async def diagnostics(request):
        return web.Response(content_type='text/html', text=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="./style.css?v={VERSION}"><title>Diagnostics · Tactula Companion</title><body><main>{chrome(VERSION, "diagnostics")}<article><section><h2>Diagnostics</h2><p>Version {VERSION}</p><p>Registered devices: {len(rows())}</p><p>Online devices: {sum(d['online'] for d in rows())}</p><p>Wallpaper delivery: {"Enabled" if wallpaper_delivery else "Disabled"}</p><p>Remote cache limit: {remote_cache_mib} MiB</p><a href="./api/v1/health">View raw health data</a></section></article></div></main></body></html>''')

    async def stylesheet(request):
        return web.Response(text=(ROOT/'style.css').read_text(), content_type='text/css')

    async def health(request):
        return web.json_response(dict(status='ok', version=VERSION, api_version=1, uptime_seconds=int(time.monotonic()-started), device_pairing=pairing_enabled, wallpaper_delivery=wallpaper_delivery, remote_cache_mib=remote_cache_mib, remote_cache_active=True))

    async def authorize_form(request):
        form = await request.post()
        if not secrets.compare_digest(str(form.get('csrf','')), csrf):
            raise web.HTTPForbidden()
        return form

    async def pairing(request):
        if not pairing_enabled:
            raise web.HTTPForbidden()
        await authorize_form(request)
        token = secrets.token_urlsafe(32)
        with db:
            db.execute('DELETE FROM pairing')
            db.execute('INSERT INTO pairing VALUES (?,?)',(digest(token),time.time()+300))
        return web.json_response({'token':token,'expires_in':300})

    async def cancel_pairing(request):
        await authorize_form(request)
        with db:
            db.execute('DELETE FROM pairing')
        return web.json_response({'status':'ok'})

    async def javascript(request):
        return web.Response(text=(ROOT/'dashboard.js').read_text(), content_type='application/javascript')

    async def rename_device(request):
        form = await authorize_form(request)
        device_id = str(form.get('id',''))
        name = str(form.get('name','')).strip()
        if not name or len(name) > 100 or any(ord(c) < 32 or ord(c) == 127 for c in name):
            raise web.HTTPBadRequest(text='Enter a device name of 1–100 characters')
        with db:
            if not db.execute('UPDATE devices SET name=? WHERE id=?',(name,device_id)).rowcount:
                raise web.HTTPNotFound(text='Device not found')
        return web.json_response({'status':'ok','name':name})

    async def unpair(request):
        form = await authorize_form(request)
        device_id = str(form.get('id',''))
        if any(v['device_id']==device_id and v['status'] in ('pending','compare','saving') for v in confirmations.values()):
            raise web.HTTPConflict(text='Wait for the active pairing request to finish')
        row = db.execute('SELECT key FROM secure_keys WHERE id=?',(device_id,)).fetchone()
        with db:
            db.execute('DELETE FROM devices WHERE id=?',(device_id,))
            db.execute('DELETE FROM secure_keys WHERE id=?',(device_id,))
            db.execute('DELETE FROM device_identity_aliases WHERE id=?',(device_id,))
        # Revoke locally before best-effort device notification. An offline
        # device cannot be trusted by Companion again with its old key.
        if row:
            try:
                await revoke_device(device_id,row['key'])
            except Exception:
                logging.warning('Device revocation notification unavailable')
        raise web.HTTPSeeOther(location='./devices')

    async def register(request):
        # No LAN device endpoint in production until authenticated TLS transport is implemented.
        if not pairing_enabled:
            raise web.HTTPForbidden()
        try:
            payload = await request.json()
            fields = [payload[k] for k in ('id','name','model','firmware')]
            if not all(isinstance(x,str) and 0<len(x)<=128 for x in fields):
                raise ValueError()
            width,height = payload['width'],payload['height']
            if not all(type(x) is int and 1<=x<=4096 for x in (width,height)):
                raise ValueError()
            pairing_token = payload['pairing_token']
            if not isinstance(pairing_token,str) or len(pairing_token)>128:
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest()
        token = secrets.token_urlsafe(32)
        with db:
            used = db.execute('DELETE FROM pairing WHERE hash=? AND expires>?',(digest(pairing_token),time.time()))
            if used.rowcount != 1:
                raise web.HTTPUnauthorized()
            if db.execute('SELECT 1 FROM devices WHERE id=? UNION SELECT 1 FROM secure_keys WHERE id=?',(fields[0],fields[0])).fetchone():
                raise web.HTTPConflict(text='Unpair existing device first')
            db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?)',(*fields,width,height,request.remote or '',time.time(),digest(token)))
        return web.json_response({'token':token},status=201)

    async def heartbeat(request):
        if not pairing_enabled:
            raise web.HTTPForbidden()
        auth = request.headers.get('Authorization','')
        if not auth.startswith('Bearer '):
            raise web.HTTPUnauthorized()
        with db:
            updated=db.execute('UPDATE devices SET last_seen=?,ip=? WHERE id=? AND token_hash=?',(time.time(),request.remote or '',request.match_info['id'],digest(auth[7:])))
            if updated.rowcount != 1:
                raise web.HTTPUnauthorized()
        return web.json_response({'status':'ok'})

    discovery_lock = asyncio.Lock()
    discovery_cache = {"status": "unavailable", "devices": [], "mqtt_ready": False}
    discovery_time = -60.0

    async def discovered(request):
        nonlocal discovery_cache, discovery_time
        async with discovery_lock:
            if time.monotonic() - discovery_time >= 30:
                discovery_cache = await discover()
                discovery_cache["mqtt_ready"] = await mqtt_ready() if discovery_cache["status"] == "ok" else False
                discovery_time = time.monotonic()
        return web.json_response(dict(discovery_cache, devices=[dict(d, pairing_state=(db.execute('SELECT state FROM secure_keys WHERE id=?',(d['id'],)).fetchone() or [''])[0]) for d in discovery_cache['devices']]))

    probe_times = {}
    confirmations = {}
    confirmation_tasks = set()

    async def assisted_request(request):
        form = await authorize_form(request)
        device_id = str(form.get('id', ''))
        request_id = secrets.token_hex(16)
        try:
            request_message(device_id, request_id)
        except ValueError:
            raise web.HTTPBadRequest()
        # Validate against the actual registry, not a client-supplied MQTT topic.
        result = await discovered(request)
        records = json.loads(result.text)
        if records['status'] != 'ok' or not any(d['id'] == device_id for d in records['devices']):
            raise web.HTTPNotFound()
        if not records.get('mqtt_ready'):
            raise web.HTTPServiceUnavailable(text='Home Assistant MQTT is unavailable. Configure or reconnect MQTT before pairing.')
        now = time.monotonic()
        if now - probe_times.get(device_id, -60) < 10:
            raise web.HTTPTooManyRequests()
        probe_times[device_id] = now
        try:
            await publish_request(device_id, request_id)
        except (RuntimeError, OSError, asyncio.TimeoutError):
            raise web.HTTPBadGateway(text='Home Assistant MQTT publish failed')
        except Exception:
            logging.warning('Home Assistant MQTT request failed')
            raise web.HTTPBadGateway(text='Home Assistant MQTT publish failed')
        return web.json_response({'status': 'published', 'request_id': request_id,
                                  'topic': request_message(device_id, request_id)['topic']})

    async def assisted_confirm(request):
        form = await authorize_form(request)
        device_id = str(form.get('id', ''))
        request_id = secrets.token_hex(16)
        try:
            request_message(device_id, request_id, 'confirm')
        except ValueError:
            raise web.HTTPBadRequest()
        records = json.loads((await discovered(request)).text)
        if records['status'] != 'ok' or not any(d['id'] == device_id for d in records['devices']):
            raise web.HTTPNotFound()
        if not records.get('mqtt_ready'):
            raise web.HTTPServiceUnavailable(text='Home Assistant MQTT is unavailable. Configure or reconnect MQTT before pairing.')
        now = time.monotonic()
        for key, value in list(confirmations.items()):
            if value['status'] not in ('pending','compare','saving') and now - value['created'] > 300:
                del confirmations[key]
        if len(confirmations) >= 100 or len(confirmation_tasks) >= 8 or any(v['device_id'] == device_id and v['status'] in ('pending','compare','saving') for v in confirmations.values()):
            raise web.HTTPTooManyRequests()
        record = {'device_id':device_id,'status':'pending','created':now}
        confirmations[request_id] = record
        async def run():
            try:
                async with asyncio.timeout(145):
                    record['status'] = await confirm_request(device_id, request_id)
            except TimeoutError:
                record['status'] = 'expired'
            except Exception:
                record['status'] = 'error'
                logging.warning('Companion confirmation transport unavailable')
        task = asyncio.create_task(run())
        confirmation_tasks.add(task)
        task.add_done_callback(confirmation_tasks.discard)
        return web.json_response({'request_id':request_id,'status':'pending'},status=202)

    async def secure_pair(request):
        form = await authorize_form(request)
        device_id = str(form.get('id', ''))
        request_id = secrets.token_hex(16)
        try:
            request_message(device_id, request_id)
        except ValueError:
            raise web.HTTPBadRequest()
        records = json.loads((await discovered(request)).text)
        device = next((d for d in records['devices'] if d['id']==device_id),None) if records['status']=='ok' else None
        if not device:
            raise web.HTTPNotFound()
        if not records.get('mqtt_ready'):
            raise web.HTTPServiceUnavailable(text='Home Assistant MQTT is unavailable. Configure or reconnect MQTT before pairing.')
        if db.execute('SELECT 1 FROM devices WHERE id=? UNION SELECT 1 FROM secure_keys WHERE id=?',(device_id,device_id)).fetchone():
            raise web.HTTPConflict(text='Already paired or pending recovery')
        now = time.monotonic()
        for key, value in list(confirmations.items()):
            if value['status'] not in ('pending','compare','saving') and now-value['created']>300:
                del confirmations[key]
        for rid, existing in confirmations.items():
            if existing['device_id']==device_id and existing['status'] in ('pending','compare','saving'):
                if 'verified' in existing:
                    return web.json_response({'request_id':rid,'status':existing['status']},status=202)
                raise web.HTTPConflict(text='A confirmation test is still active. Wait for it to finish.')
        if len(confirmations)>=100 or len(confirmation_tasks)>=8:
            raise web.HTTPTooManyRequests(text='Too many active or recent requests. Please retry shortly.')
        record = {'device_id':device_id,'status':'pending','created':now,'verified':asyncio.Event()}
        confirmations[request_id]=record
        def prepare(key):
            with db:
                db.execute('INSERT INTO secure_keys VALUES (?,?,?)',(device_id,key,'pending'))
        def finalize():
            model = str(device.get('model',''))
            width,height = default_display_size(model)
            with db:
                db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?)',(device_id,str(device.get('name',device_id)),model,str(device.get('firmware','Unknown')),width,height,'',time.time(),'mqtt-only'))
                db.execute('UPDATE secure_keys SET state=? WHERE id=?',('paired',device_id))
        def rollback():
            with db:
                db.execute('DELETE FROM secure_keys WHERE id=? AND state=?',(device_id,'pending'))
        async def run():
            try:
                async with asyncio.timeout(145):
                    record['status']=await secure_request(device_id,request_id,record,prepare,finalize,rollback)
            except asyncio.CancelledError:
                raise
            except Exception:
                record['status']='incomplete' if db.execute('SELECT 1 FROM secure_keys WHERE id=?',(device_id,)).fetchone() else 'error'
                logging.warning('Secure pairing did not complete')
        task=asyncio.create_task(run())
        record['task']=task
        confirmation_tasks.add(task)
        task.add_done_callback(confirmation_tasks.discard)
        return web.json_response({'request_id':request_id,'status':'pending'},status=202)

    async def cancel_assisted(request):
        await authorize_form(request)
        record = confirmations.get(request.match_info['request_id'])
        if not record or 'task' not in record:
            raise web.HTTPNotFound()
        if record['status'] not in ('pending','compare'):
            raise web.HTTPConflict(text='Request has already finished or is saving')
        record['status']='cancelled'
        record['task'].cancel()
        await asyncio.gather(record['task'],return_exceptions=True)
        return web.json_response({'status':'cancelled'})

    async def verify_code(request):
        await authorize_form(request)
        record = confirmations.get(request.match_info['request_id'])
        if not record or 'verified' not in record or record['status']!='compare':
            raise web.HTTPConflict(text='No active code to verify')
        record['verified'].set()
        return web.json_response({'status':'verified'})

    async def assisted_status(request):
        record = confirmations.get(request.match_info['request_id'])
        if not record:
            raise web.HTTPNotFound()
        return web.json_response({'status':record['status'],'device_id':record['device_id'], 'code':record.get('code') if record['status']=='compare' else None,'verified':bool(record.get('verified') and record['verified'].is_set()), 'diagnostic':record.get('diagnostic')})

    async def list_devices(request):
        return web.json_response({'devices':rows()})

    async def monitor(app):
        next_registry_refresh = 0.0
        while True:
            try:
                active = {v['device_id'] for v in confirmations.values() if v['status'] in ('pending','compare','saving')}
                keys = {r['id']:r['key'] for r in db.execute('SELECT id,key FROM secure_keys') if r['id'] not in active}
                if keys:
                    geometry, runtime = {}, {}
                    candidates = migration_candidates(db, keys, active)
                    # A suffix match alone is not authorization. Probe the new
                    # transport with the stored key; require a fresh HMAC reply.
                    probes = dict(keys, **{new: keys[old] for new, old in candidates.items()})
                    alive = await check_devices(probes, geometry, runtime)
                    pending = {r['id'] for r in db.execute("SELECT id FROM secure_keys WHERE state='pending'")}
                    # Refresh model metadata for existing authenticated devices too.
                    # Pending pairing recovery still queries the registry immediately.
                    registry = {}
                    if alive and (alive & pending or time.monotonic() >= next_registry_refresh):
                        records = await discover()
                        next_registry_refresh = time.monotonic() + 60
                        if records['status'] == 'ok':
                            registry = {d['id']:d for d in records['devices']}
                    with db:
                        active = {v['device_id'] for v in confirmations.values() if v['status'] in ('pending','compare','saving')}
                        for new, old in candidates.items():
                            if migrate_verified(db, old, new, keys[old], alive, active):
                                keys[new] = keys.pop(old)
                                logging.info('Migrated authenticated Tactula identity %s to %s', old, new)
                        # Ignore unsuccessful alias probes; they have no local authority.
                        alive = alive & keys.keys()
                        for device_id in alive:
                            # Do not resurrect a revoked or replaced key after an await.
                            row = db.execute('SELECT key,state FROM secure_keys WHERE id=?',(device_id,)).fetchone()
                            if not row or not secrets.compare_digest(row['key'],keys[device_id]): continue
                            if row['state']=='pending' and device_id in registry:
                                d=registry[device_id]; model=str(d['model'])
                                width,height=default_display_size(model)
                                db.execute('INSERT OR IGNORE INTO devices VALUES (?,?,?,?,?,?,?,?,?)',(device_id,str(d['name']),model,str(d['firmware']),width,height,'',0,'mqtt-only'))
                                db.execute("UPDATE secure_keys SET state='paired' WHERE id=?",(device_id,))
                            if device_id in registry:
                                db.execute('UPDATE devices SET model=? WHERE id=? AND model<>?',(registry[device_id]['model'],device_id,registry[device_id]['model']))
                            db.execute('UPDATE devices SET last_seen=? WHERE id=?',(time.time(),device_id))
                            if device_id in runtime:
                                info = runtime[device_id]
                                db.execute('UPDATE devices SET firmware=?,ip=? WHERE id=?',(info['firmware'],info['ip'],device_id))
                            if device_id in geometry:
                                g = geometry[device_id]
                                db.execute('UPDATE devices SET width=?,height=? WHERE id=?',(g['width'],g['height'],device_id))
                                db.execute('INSERT OR REPLACE INTO display_geometry VALUES (?,?)',(device_id,g['rotation']))
                    if wallpaper_delivery:
                        paired = {d: keys[d] for d in alive if (row := db.execute("SELECT key FROM secure_keys WHERE id=? AND state='paired'",(d,)).fetchone()) and secrets.compare_digest(row['key'], keys[d])}
                        generations = {}
                        for d in paired:
                            row = db.execute('SELECT width,height FROM devices WHERE id=?',(d,)).fetchone()
                            if row:
                                try: generations[d] = gallery_snapshot(data/'wallpapers', assigned(d), (row['width'],row['height']))[0]
                                except (OSError, ValueError): pass
                        await advertise_gallery(paired, generations)
            except Exception:
                logging.warning('Companion authenticated status check unavailable')
            await asyncio.sleep(25)

    monitor_task = None
    async def startup(app):
        nonlocal monitor_task
        if os.getenv('SUPERVISOR_TOKEN'):
            monitor_task=asyncio.create_task(monitor(app))

    async def cleanup(app):
        if monitor_task:
            monitor_task.cancel()
            await asyncio.gather(monitor_task,return_exceptions=True)
        for task in list(confirmation_tasks):
            task.cancel()
        await asyncio.gather(*confirmation_tasks, return_exceptions=True)
        db.close()

    async def brand_mark(request):
        return web.Response(body=(ROOT/'tactula-mark.svg').read_bytes(), content_type='image/svg+xml')

    app=web.Application(middlewares=[guard],client_max_size=64*1024)
    app.add_routes([web.get('/',overview),web.get('/devices',dashboard),web.get('/diagnostics',diagnostics),web.get('/style.css',stylesheet),web.get('/tactula-mark.svg',brand_mark),web.get('/dashboard.js',javascript),web.get('/api/v1/health',health),web.get('/api/v1/devices',list_devices),web.get('/api/v1/discovered',discovered),web.post('/api/v1/assisted-request',assisted_request),web.post('/api/v1/assisted-confirm',assisted_confirm),web.post('/api/v1/secure-pair',secure_pair),web.get('/api/v1/assisted-confirm/{request_id}',assisted_status),web.post('/api/v1/assisted-confirm/{request_id}/verify',verify_code),web.post('/api/v1/assisted-confirm/{request_id}/cancel',cancel_assisted),web.post('/pairing',pairing),web.post('/pairing/cancel',cancel_pairing),web.post('/rename-device',rename_device),web.post('/unpair',unpair),web.post('/api/v1/pair',register),web.post('/api/v1/devices/{id}/heartbeat',heartbeat)])
    async def layout_javascript(request):
        return web.Response(text=(ROOT/'layout_copy.js').read_text(), content_type='application/javascript')
    app.router.add_get('/layout_copy.js', layout_javascript)
    install_layout_copy(app, authorize_form, rows, db)
    app.on_startup.append(startup)
    import_image = install_wallpapers(app, data, csrf, VERSION, rows, storage_mib=wallpaper_storage_mib, remote_cache_mib=remote_cache_mib, asset_alias=asset_alias)
    available_sources = install_sources(app,data,csrf,VERSION,import_image,smithsonian_api_key,github_token)
    media_folders, media_images = install_media(app, data, csrf, VERSION, import_image, root=media_root or Path("/media"), prune=import_image.prune_media)
    immich_folders, immich_images = install_immich(app, data, csrf, VERSION, import_image, prune=import_image.prune_media)
    def media_sources():
        return {**media_folders(), **immich_folders()}
    def media_source_images(key):
        return immich_images(key) if key in immich_folders() else media_images(key)
    install_sounds(app, csrf, VERSION, media_root or Path('/media'))
    assigned = install_galleries(app, data, csrf, VERSION, rows, available_sources, media_sources, media_source_images, asset_alias=asset_alias)
    install_delivery(app, data, db, assigned, media_root, asset_alias=asset_alias)
    app.on_cleanup.append(cleanup)
    return app


def read_options(path):
    raw = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(raw, dict):
        raise ValueError('App options must be a JSON object')
    options = dict(wallpaper_delivery=True, wallpaper_storage_mib=0,
                   remote_cache_mib=1024, log_level='info', device_tls=False,
                   certfile='fullchain.pem', keyfile='privkey.pem', smithsonian_api_key='', github_token='')
    options.update(raw)
    for name in ('wallpaper_delivery', 'device_tls'):
        if type(options[name]) is not bool:
            raise ValueError(f'Invalid {name}: expected boolean')
    for name, minimum in (('wallpaper_storage_mib', 0), ('remote_cache_mib', 64)):
        value = options[name]
        if type(value) is not int or not (minimum <= value <= 1048576 or (name == 'wallpaper_storage_mib' and value == 0)):
            raise ValueError(f'Invalid {name}: expected MiB within configured range')
    for name in ('smithsonian_api_key', 'github_token'):
        if not isinstance(options[name],str) or len(options[name])>4096: raise ValueError(f'Invalid {name}')
    if options['log_level'] not in ('debug', 'info', 'warning', 'error'):
        raise ValueError('Invalid log_level')
    return options


async def serve():
    local = os.getenv('TACTULA_LOCAL_TEST') == '1'
    options_path = Path(os.getenv('TACTULA_DATA_DIR', '/data')) / 'options.json'
    options = read_options(options_path)
    logging.getLogger().setLevel(options['log_level'].upper())
    tls_enabled = bool(options.get('device_tls', False))
    context = None
    if tls_enabled:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        # Only filenames under the HA read-only SSL mount are accepted.
        cert, key = (options.get('certfile', 'fullchain.pem'), options.get('keyfile', 'privkey.pem'))
        if any(not isinstance(x, str) or Path(x).name != x or x in ('', '.', '..') for x in (cert,key)):
            raise ValueError('Invalid TLS certificate filename')
        context.load_cert_chain(Path('/ssl') / cert, Path('/ssl') / key)
    if local:
        logging.warning('Local test mode: ingress restriction disabled; use isolated network only')
    runner = web.AppRunner(create_app(local, device_tls=tls_enabled, wallpaper_delivery=options['wallpaper_delivery'], wallpaper_storage_mib=options['wallpaper_storage_mib'], remote_cache_mib=options['remote_cache_mib'], smithsonian_api_key=options['smithsonian_api_key'], github_token=options['github_token']), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, '0.0.0.0', 8099).start()
        if options['wallpaper_delivery']:
            await web.TCPSite(runner, '0.0.0.0', 9274).start()
        if context:
            await web.TCPSite(runner, '0.0.0.0', 9275, ssl_context=context).start()
        logging.info('Tactula Companion %s started; device TLS=%s', VERSION, tls_enabled)
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    import signal
    async def main():
        task = asyncio.create_task(serve())
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(main())
