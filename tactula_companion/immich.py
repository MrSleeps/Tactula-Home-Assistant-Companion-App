"""Read-only Immich subscriptions through Home Assistant's media source."""
import asyncio
import html
import json
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from urllib.parse import quote, urlsplit

from aiohttp import ClientSession, ClientTimeout, web
from ui import chrome
from wallpapers import MAX_UPLOAD

ROOT = 'media-source://immich'
SCAN_SECONDS = 3600
MAX_IMAGES = 250
MAX_SUBSCRIPTIONS = 20
MEDIA_PATH = re.compile(r'/immich/[^/]+/[^/]+/fullsize/image/[a-zA-Z0-9.+-]+')
ESC = lambda v: html.escape(str(v), quote=True)


def valid_id(value):
    return isinstance(value, str) and len(value) <= 2048 and (
        value == ROOT or value.startswith(ROOT + '/'))


def images_from(node, limit):
    children = node.get('children')
    if not isinstance(children, list):
        raise ValueError('Immich collection did not return a list')
    result = {}
    for item in children:
        if not isinstance(item, dict):
            continue
        ident = item.get('media_content_id')
        mime = item.get('media_content_type')
        if valid_id(ident) and isinstance(mime, str) and mime.startswith('image/') and not item.get('can_expand'):
            result.setdefault(ident, str(item.get('title') or 'Immich image')[:200])
    # Stable order prevents a changing server sort order from replacing the whole cache.
    return dict(sorted(result.items())[:limit])


class ImmichClient:
    def __init__(self, session, ws):
        self.session, self.ws = session, ws
        self.counter = 0

    @classmethod
    @asynccontextmanager
    async def connect(cls):
        token = os.getenv('SUPERVISOR_TOKEN')
        if not token:
            raise ValueError('Home Assistant Supervisor is unavailable')
        async with ClientSession(timeout=ClientTimeout(total=45)) as session:
            async with session.ws_connect('ws://supervisor/core/websocket', max_msg_size=16*1024*1024) as ws:
                async with asyncio.timeout(15):
                    if (await ws.receive_json()).get('type') != 'auth_required':
                        raise ValueError('Home Assistant authentication unavailable')
                    await ws.send_json({'type': 'auth', 'access_token': token})
                    if (await ws.receive_json()).get('type') != 'auth_ok':
                        raise ValueError('Home Assistant authentication failed')
                yield cls(session, ws)

    async def command(self, kind, **params):
        self.counter += 1
        async with asyncio.timeout(45):
            await self.ws.send_json(dict(id=self.counter, type=kind, **params))
            while True:
                reply = await self.ws.receive_json()
                if reply.get('id') == self.counter:
                    if not reply.get('success'):
                        raise ValueError('Home Assistant media source request failed')
                    return reply['result']

    async def browse(self, ident):
        if not valid_id(ident):
            raise ValueError('Invalid Immich media source')
        node = await self.command('media_source/browse_media', media_content_id=ident)
        if not isinstance(node, dict) or not isinstance(node.get('children'), list):
            raise ValueError('Invalid Immich media listing')
        return node

    async def download(self, ident):
        if not valid_id(ident) or ident == ROOT:
            raise ValueError('Invalid Immich image')
        resolved = await self.command('media_source/resolve_media', media_content_id=ident)
        parts = urlsplit(resolved['url'])
        # Only use the expected HA-owned path. Never fetch arbitrary remote URLs,
        # forward the Supervisor token, follow redirects or persist signed URLs.
        if not MEDIA_PATH.fullmatch(parts.path) or '%' in parts.path or '..' in parts.path:
            raise ValueError('Unsupported Immich media URL')
        signed = await self.command('auth/sign_path', path=parts.path, expires=120)
        path = signed['path']
        signed_parts = urlsplit(path)
        if signed_parts.scheme or signed_parts.netloc or signed_parts.path != parts.path or not signed_parts.query:
            raise ValueError('Unexpected signed media URL')
        async with self.session.get('http://homeassistant:8123' + path, allow_redirects=False) as response:
            if response.status != 200 or not response.content_type.startswith('image/'):
                raise ValueError('Immich image unavailable')
            if response.content_length is not None and response.content_length > MAX_UPLOAD:
                raise ValueError('Immich image exceeds 20 MiB')
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > MAX_UPLOAD:
                    raise ValueError('Immich image exceeds 20 MiB')
            return bytes(raw)



def subscription_rows(state, available, csrf, return_to='immich'):
    cards = []
    for key, cfg in state.items():
        last = time.strftime('%d %b %Y, %H:%M UTC', time.gmtime(cfg['last_scan'])) if cfg.get('last_scan') else 'Never'
        source = cfg.get('source', '').split('|')
        kind = source[1].capitalize() if len(source) > 1 else 'Collection'
        href = './immich?source=' + quote(cfg['source'], safe='')
        hidden = f'<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="return_to" value="{return_to}">'
        cards.append(f'<div class="immich-subscription"><h3><a href="{ESC(href)}">{ESC(cfg["name"])}</a></h3><p>{ESC(kind)} · {len(available(key))} unique cached images · Limit: {cfg["limit"]} · Automatic sync: hourly</p><p>{ESC(cfg.get("status","Waiting for sync"))} · Last scan: {last}</p><div class="media-actions"><a href="./immich?view={key}">View downloaded images</a><form method="post" action="./immich/{key}/refresh">{hidden}<button>Sync now</button></form><form method="post" action="./immich/{key}/delete">{hidden}<button class="danger-action">Remove subscription</button></form></div></div>')
    return ''.join(cards) or '<p>No Immich subscriptions yet.</p>'


def render_source_card(data, csrf):
    path = data/'immich-subscriptions.json'
    state = json.loads(path.read_text()) if path.exists() else {}
    def available(key):
        return list(dict.fromkeys(v['id'] for v in state[key].get('files', {}).values()
                                  if (data/'wallpapers'/v['id']/'meta.json').is_file()))
    return ('<section class="source-card" id="immich"><h3>Immich</h3>'
            '<p>Use photos from your Home Assistant Immich integration. Subscriptions refresh automatically every hour.</p>'
            '<p><a class="source-preview-link" href="./immich">Manage Immich subscriptions</a></p>'
            '<h4>Subscribed collections</h4>' + subscription_rows(state, available, csrf, 'sources') + '</section>')


def install(app, data, csrf, version, import_image, prune=None, client_factory=ImmichClient.connect):
    path = data/'immich-subscriptions.json'
    state = json.loads(path.read_text()) if path.exists() else {}
    wake = asyncio.Event()
    task = None
    lock = asyncio.Lock()

    def save():
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(state))
        os.replace(temp, path)

    def folders():
        return {key: 'Immich: ' + cfg['name'] for key, cfg in state.items()}

    def exists(ident):
        return (data/'wallpapers'/ident/'meta.json').is_file()

    def available(key):
        return list(dict.fromkeys(v['id'] for v in state.get(key, {}).get('files', {}).values() if exists(v['id'])))

    async def scan(key):
        cfg = state[key]
        old = dict(cfg.get('files', {}))
        try:
            async with client_factory() as client:
                node = await client.browse(cfg['source'])
                candidates = images_from(node, cfg['limit'])
                # Some HA Immich versions return an empty listing on upstream
                # failure. Keep a populated cache rather than wiping devices.
                if not candidates and old:
                    cfg['status'] = 'Empty or unavailable collection; previous images retained'
                    save()
                    return
                updated = {}
                failures = 0
                for ident, name in candidates.items():
                    entry = old.get(ident)
                    if entry and exists(entry['id']):
                        updated[ident] = entry
                        continue
                    try:
                        raw = await client.download(ident)
                        meta, _ = await import_image(raw, name, 'media', 'Immich via Home Assistant', '')
                        updated[ident] = {'id': meta['id']}
                        # Protect completed imports from the existing media prune
                        # even while the rest of the collection is downloading.
                        cfg['files'] = {**old, **updated}
                        save()
                    except (ValueError, OSError, asyncio.TimeoutError):
                        failures += 1
                if failures:
                    cfg['files'] = {**old, **updated}
                    cfg['status'] = f'{len(updated)} available · {failures} skipped; previous images retained'
                else:
                    cfg['files'] = updated
                    cfg['status'] = f'{len(updated)} images cached'
                cfg['last_scan'] = time.time()
                save()
        except Exception:
            cfg['status'] = 'Immich unavailable; previous images retained'
            save()

    async def scheduler():
        while True:
            wake.clear()
            async with lock:
                for key in list(state):
                    await scan(key)
                if prune:
                    await prune()
            try:
                await asyncio.wait_for(wake.wait(), SCAN_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def startup(app):
        nonlocal task
        if os.getenv('SUPERVISOR_TOKEN') or state:
            task = asyncio.create_task(scheduler())

    async def cleanup(app):
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def page(request):
        ident = request.query.get('source', ROOT)
        if not valid_id(ident):
            raise web.HTTPBadRequest(text='Invalid Immich collection')
        if 'view' in request.query:
            key = request.query['view']
            if key not in state:
                raise web.HTTPNotFound()
            ids = available(key)
            previews = ''.join(f'<a href="./wallpapers/{i}/p4.jpg"><img loading="lazy" src="./wallpapers/{i}/thumb.jpg" alt="Wallpaper"></a>' for i in ids)
            return web.Response(content_type='text/html', text=f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="./style.css?v={version}"><title>Immich photos · Tactula Companion</title><body><main>{chrome(version,"sources")}<article><section><a href="./sources#immich">Back to sources</a> · <a href="./immich">Browse Immich</a><h2>{ESC(state[key]["name"])}</h2><p>{len(ids)} cached images</p><div class="wallpaper-grid">{previews or "<p>No images downloaded yet.</p>"}</div></section></article></div></main></body></html>')
        subscribed = {cfg['source']: key for key, cfg in state.items()}
        browse = ''
        try:
            async with client_factory() as client:
                node = await client.browse(ident)
            links = []
            for item in node['children']:
                if isinstance(item, dict) and item.get('can_expand') and valid_id(item.get('media_content_id')):
                    href = './immich?source=' + quote(item['media_content_id'], safe='')
                    marker = ' · Subscribed' if item['media_content_id'] in subscribed else ''
                    links.append(f'<li><a href="{ESC(href)}">{ESC(item.get("title") or "Unnamed collection")}</a>{marker}</li>')
            count = len(images_from(node, MAX_IMAGES))
            form = ''
            # Subscribe to individual collections (including initially empty albums).
            if ident in subscribed:
                form = '<p><strong>Already subscribed.</strong> Manage this collection below or on the Sources page.</p>'
            elif ident != ROOT and not links and len(ident.split('|')) >= 3:
                form = f'<form method="post" action="./immich/add"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="source" value="{ESC(ident)}"><label>Maximum photos <input name="limit" type="number" min="1" max="{MAX_IMAGES}" value="100" required></label> <button>Subscribe to collection</button></form>'
            browse = f'<h3>{ESC(node.get("title") or "Immich")}</h3><ul>{"".join(links)}</ul><p>{count} photos (up to {MAX_IMAGES} shown in count)</p>{form}'
        except Exception:
            browse = '<p>Immich is unavailable. Check that the Home Assistant Immich integration is configured and its Media browser works. Existing downloaded photos are retained.</p>'
        cards = subscription_rows(state, available, csrf)
        content = f'<section><h2>Immich photos</h2><p>Browse collections from your existing Home Assistant integration. Companion imports selected photos into the wallpaper library and checks for new images hourly. Select the subscriptions under Home Assistant media sources in Galleries to download photos to your paired screens. Videos are ignored; originals in Immich are never changed.</p><p><a href="./sources#immich">Back to sources</a> · <a href="./immich">Immich home</a> · <a href="./galleries">Galleries</a></p>{browse}</section><h2>Subscribed collections</h2>{cards}'
        return web.Response(content_type='text/html', text=f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="./style.css?v={version}"><title>Immich · Tactula Companion</title><body><main>{chrome(version,"sources")}<article>{content}</article></div></main></body></html>')

    async def edit(request):
        form = await request.post()
        if not secrets.compare_digest(str(form.get('csrf', '')), csrf):
            raise web.HTTPForbidden()
        action = request.match_info.get('action', 'add')
        key = request.match_info.get('id')
        # Never hold up the ingress request while a large album downloads.
        if action == 'add':
            ident = str(form.get('source', ''))
            try:
                limit = int(form.get('limit', '100'))
                if not valid_id(ident) or len(ident.split('|')) < 3 or not 1 <= limit <= MAX_IMAGES:
                    raise ValueError()
                async with client_factory() as client:
                    node = await client.browse(ident)
                if any(isinstance(c, dict) and c.get('can_expand') for c in node['children']):
                    raise ValueError()
            except Exception:
                raise web.HTTPBadRequest(text='Invalid or unavailable Immich collection')
            if lock.locked():
                raise web.HTTPConflict(text='A sync is running; try again after it completes')
            async with lock:
                if not any(v['source'] == ident for v in state.values()):
                    if len(state) >= MAX_SUBSCRIPTIONS:
                        raise web.HTTPBadRequest(text='Subscription limit reached')
                    state[secrets.token_hex(16)] = {'source': ident, 'name': str(node.get('title') or 'Immich')[:100], 'limit': limit, 'files': {}}
                    save()
                wake.set()
        elif key not in state:
            raise web.HTTPNotFound()
        elif action == 'delete':
            if lock.locked():
                raise web.HTTPConflict(text='A sync is running; try again after it completes')
            async with lock:
                del state[key]
                save()
                wake.set()
        else:
            wake.set()
        if action != 'add' and form.get('return_to') == 'sources':
            raise web.HTTPSeeOther(location='../../sources#immich')
        raise web.HTTPSeeOther(location='../immich' if action == 'add' else '../../immich')

    app.add_routes([web.get('/immich', page), web.post('/immich/add', edit),
                    web.post(r'/immich/{id:[0-9a-f]{32}}/{action:refresh|delete}', edit)])
    app.on_startup.append(startup)
    app.on_cleanup.append(cleanup)
    return folders, available
