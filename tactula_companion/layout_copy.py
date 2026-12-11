"""Copy only dashboard pages and PNG icons between paired local devices."""
import asyncio
import copy
import ipaddress
import json
import logging
import re
import secrets

from aiohttp import BasicAuth, ClientError, ClientSession, ClientTimeout, FormData, web

ICON = re.compile(r'[a-z0-9_]+_(?:on|off)\.png')
PNG = b'\x89PNG\r\n\x1a\n'
MAX_ICON = 512 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_JSON = 512 * 1024
NETWORKS = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


class TransferError(Exception):
    pass


def device_address(device):
    try:
        ip = ipaddress.IPv4Address(device['ip'])
    except (ValueError, KeyError):
        raise TransferError('Device has no usable local IPv4 address.')
    if not any(ip in network for network in NETWORKS):
        raise TransferError('Copying is restricted to private LAN IPv4 addresses.')
    return str(ip)


def layout_for(source, target):
    src, dst = source.get('deck'), target.get('deck')
    if not isinstance(src, dict) or not isinstance(dst, dict) or src.get('schema') != 1 or dst.get('schema') != 1:
        raise TransferError('Unsupported dashboard schema.')
    pages = src.get('pages')
    if not isinstance(pages, list) or not pages:
        raise TransferError('Source has no pages.')
    cols, rows = target.get('grid_max_cols'), target.get('grid_max_rows')
    if type(cols) is not int or type(rows) is not int:
        raise TransferError('Target firmware does not report grid limits.')
    for page in pages:
        for orientation, grid in page.get('layouts', {}).items():
            if grid.get('cols', 0) > cols or grid.get('rows', 0) > rows:
                raise TransferError(f"Page {page.get('name', page.get('id', ''))} ({orientation}) exceeds the target's {cols} × {rows} grid. Adjust the source layout first.")
    result = copy.deepcopy(dst)
    result['pages'] = copy.deepcopy(pages)
    # Return-to-page IDs belong to the layout, unlike theme and LED settings.
    result.pop('navigation', None)
    result.pop('pageReturn', None)
    for key in ('navigation', 'pageReturn'):
        if key in src:
            result[key] = copy.deepcopy(src[key])
    return result


def migrate_legacy_widgets(deck, target):
    """Mirror known native firmware migrations using capability flags."""
    for page in deck['pages']:
        for tile in page.get('tiles', []):
            kind, entity = tile.get('type'), tile.get('entity')
            if kind == 'ha-media' and target.get('legacy_media') is False:
                if not isinstance(entity, str) or not entity.startswith('media_player.') or not 13 < len(entity.encode('utf-8')) <= 63:
                    raise TransferError('Legacy media widget needs a valid media_player entity before copying.')
                tile.update(type='module', moduleWidget='module:media-player:player', moduleSelection=entity)
                remove = ('entity', 'statusEntity', 'mediaRemote', 'tap', 'hold')
            elif kind == 'climate' and target.get('legacy_climate') is False:
                if not isinstance(entity, str) or not entity.startswith('climate.') or not 8 < len(entity.encode('utf-8')) <= 63:
                    raise TransferError('Legacy climate widget needs a valid climate entity before copying.')
                tile.update(type='module', moduleWidget='module:climate:thermostat', moduleSelection=entity)
                options = tile.setdefault('moduleOptions', {})
                options['appearance'] = 'dial' if tile.get('climateLayout') == 'circular' else 'buttons'
                colour = tile.get('color')
                if isinstance(colour, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', colour):
                    options['accent'] = colour
                remove = ('entity', 'statusEntity', 'climateLayout', 'tap', 'hold')
            else:
                continue
            for key in remove:
                tile.pop(key, None)


def needs_bambu_migration(deck, target):
    return target.get('bambu_available') is False and any(
        p.get('id') in ('office_printer', 'office_ams') or p.get('printer')
        or any(t.get('type') in ('bambu', 'printer') for t in p.get('tiles', []))
        for p in deck['pages'])


def migrate_legacy_bambu(deck, widgets, options):
    """Mirror the device editor's migration, using the target printer selection."""
    legacy = [t for p in deck['pages'] for t in p.get('tiles', []) if t.get('type') == 'bambu']
    if any(p.get('printer') or any(t.get('type') == 'printer' for t in p.get('tiles', []))
           for p in deck['pages']):
        raise TransferError('Source contains an older unsupported printer page format. Upgrade that layout first.')
    if not legacy:
        raise TransferError('Reserved legacy Bambu page has no convertible widgets.')
    registry = {w['id']: w for w in widgets if w.get('module_id') == 'bambu' and isinstance(w.get('id'), str)}
    required = {'module:bambu:' + (t.get('sub') or 'hero') for t in legacy}
    missing = required - registry.keys()
    if missing:
        raise TransferError('Install/start the current Bambu extension on the target first: ' + ', '.join(sorted(missing)))
    available = {o.get('value') for o in options if isinstance(o, dict) and isinstance(o.get('value'), str) and o['value']}
    preferred = next((w.get('setting', {}).get('default') for w in registry.values()
                      if w.get('setting', {}).get('default') in available), None)
    printer = next(iter(available)) if len(available) == 1 else preferred
    if not printer:
        raise TransferError('Configure the default Bambu printer on the destination device before copying.')
    # The v3 non-Bambu build hides reserved v2 page IDs even if all the
    # tiles are native. Allocate new IDs and repair every navigation reference.
    used = {p.get('id') for p in deck['pages']}
    renamed = {}
    for page in deck['pages']:
        old = page.get('id')
        if old in ('office_printer', 'office_ams'):
            candidate = 'module_' + old
            index = 2
            while candidate in used:
                candidate = 'module_' + old + '_' + str(index)
                index += 1
            used.add(candidate)
            renamed[old] = candidate
            page['id'] = candidate
        for tile in page.get('tiles', []):
            if tile.get('type') != 'bambu':
                continue
            key = tile.get('sub') or 'hero'
            tile.update(type='module', moduleWidget='module:bambu:' + key, moduleSelection=printer)
            tile['moduleOptions'] = {'appearance': 'classic' if tile.get('bambuLook') == 'classic' else 'dashboard'}
            if key in ('ams', 'slots'):
                unit = tile.get('bambuAmsUnit', 1)
                tile['moduleOptions']['ams_unit'] = str(unit if type(unit) is int and 1 <= unit <= 6 else 1)
            for field in ('sub', 'bambuLook', 'bambuAmsUnit'):
                tile.pop(field, None)
    for key in ('navigation', 'pageReturn'):
        nav = deck.get(key)
        if isinstance(nav, dict) and nav.get('returnPage') in renamed:
            nav['returnPage'] = renamed[nav['returnPage']]
    for page in deck['pages']:
        for tile in page.get('tiles', []):
            for key in ('tap', 'hold', 'doubleTap'):
                action = tile.get(key)
                if isinstance(action, dict) and action.get('page') in renamed:
                    action['page'] = renamed[action['page']]
    deck.pop('bambu_pages_initialized', None)


def difference_path(expected, actual, path='pages'):
    """Report where verification differs without logging config/credential values."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(expected.keys() | actual.keys()):
            if key not in expected or key not in actual:
                return f'{path}.{key}'
            if expected[key] != actual[key]:
                return difference_path(expected[key], actual[key], f'{path}.{key}')
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return f'{path} (item count)'
        for i, (a, b) in enumerate(zip(expected, actual)):
            if a != b:
                return difference_path(a, b, f'{path}[{i}]')
    return path


def module_keys(deck):
    return {tile['moduleWidget'] for page in deck['pages'] for tile in page.get('tiles', [])
            if isinstance(tile.get('moduleWidget'), str) and tile['moduleWidget']}


class Portal:
    def __init__(self, session, device, password):
        self.session = session
        self.base = 'http://' + device_address(device)
        self.auth = BasicAuth('admin', password, encoding='utf-8') if password else None
        self.name = device['name']

    async def request(self, path, *, method='GET', limit=MAX_JSON, missing=False, **kwargs):
        try:
            async with self.session.request(method, self.base + path, auth=self.auth,
                                            allow_redirects=False, **kwargs) as r:
                if missing and r.status == 404:
                    return None
                if r.status == 401:
                    raise TransferError(f'{self.name}: web portal password required or incorrect.')
                if not 200 <= r.status < 300:
                    detail = (await r.content.read(512)).decode('utf-8', 'replace')
                    raise TransferError(f'{self.name}: {path} returned HTTP {r.status}: {detail}')
                body = bytearray()
                async for chunk in r.content.iter_chunked(16384):
                    body.extend(chunk)
                    if len(body) > limit:
                        raise TransferError(f'{self.name}: response exceeds transfer limit.')
                return bytes(body)
        except (ClientError, asyncio.TimeoutError) as e:
            raise TransferError(f'{self.name}: connection failed or timed out.') from e

    async def get_json(self, path, **kwargs):
        raw = await self.request(path, **kwargs)
        if raw is None:
            return None
        try:
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ValueError, UnicodeError) as e:
            raise TransferError(f'{self.name}: invalid JSON at {path}.') from e

    async def icons(self):
        listing = await self.get_json('/api/bedroom/icons')
        if not isinstance(listing.get('files'), list):
            raise TransferError(f'{self.name}: invalid icon listing.')
        result = {}
        for item in listing['files']:
            name, size = item.get('name'), item.get('size')
            if not isinstance(name, str) or len(name) > 64 or not ICON.fullmatch(name) or type(size) is not int or not 32 < size <= MAX_ICON or name in result:
                raise TransferError(f'{self.name}: invalid PNG file metadata.')
            result[name] = size
        return listing.get('mounted') is True, result

    async def read_icon(self, name, size):
        raw = await self.request('/api/bedroom/icons/file', params={'n': name}, limit=MAX_ICON)
        if len(raw) != size or not raw.startswith(PNG):
            raise TransferError(f'{self.name}: incomplete or invalid PNG {name}.')
        return raw

    async def upload(self, name, raw):
        form = FormData()
        form.add_field('icon', raw, filename=name, content_type='image/png')
        await self.request('/api/bedroom/icons/upload', method='POST', params={'n': name}, data=form)

    async def delete(self, name):
        await self.request('/api/bedroom/icons/delete', method='POST', params={'n': name}, missing=True)

    async def save(self, deck):
        await self.request('/api/deck', method='POST', json=deck)


async def transfer(source, target, progress=lambda message, current=0, total=0: None):
    progress('Reading source layout')
    source_info = await source.get_json('/api/deck')
    progress('Reading destination layout')
    target_info = await target.get_json('/api/deck')
    deck = layout_for(source_info, target_info)
    migrate_legacy_widgets(deck, target_info)
    progress('Checking extension compatibility')
    migrate_bambu = needs_bambu_migration(deck, target_info)
    modules = module_keys(deck)
    if modules or migrate_bambu:
        registry = await target.get_json('/api/modules/widgets', missing=True)
        widgets = (registry or {}).get('widgets', [])
        if migrate_bambu:
            if not any(w.get('module_id') == 'bambu' for w in widgets):
                raise TransferError('Install/start the Bambu extension on the destination device before copying.')
            options = await target.get_json('/api/modules/native/options', params={'id': 'bambu'})
            migrate_legacy_bambu(deck, widgets, options.get('options', []))
            modules = module_keys(deck)
        available = {w.get('id') for w in widgets}
        missing = modules - available
        if missing:
            raise TransferError('Install/start the required extensions on the target first: ' + ', '.join(sorted(missing)))
    progress('Listing custom PNG icons')
    src_mounted, src_files = await source.icons()
    dst_mounted, dst_files = await target.icons()
    if not src_mounted:
        raise TransferError('Source microSD is not mounted; cannot verify or copy custom PNGs.')
    if src_files and not dst_mounted:
        raise TransferError('Mount the target microSD card before copying PNG icons.')
    if sum(src_files.values()) + sum(dst_files.get(n, 0) for n in src_files) > MAX_TOTAL:
        raise TransferError('PNG transfer exceeds 32 MiB; reduce the source icon library.')
    # Read all assets and any colliding destination files before the first write.
    icons, originals = {}, {}
    for index, (name, size) in enumerate(src_files.items(), 1):
        progress(f'Reading PNG {index} of {len(src_files)}: {name}', index - 1, len(src_files))
        icons[name] = await source.read_icon(name, size)
        originals[name] = await target.read_icon(name, dst_files[name]) if name in dst_files else None
    changed = []
    attempted_layout = False
    try:
        for index, (name, raw) in enumerate(icons.items(), 1):
            progress(f'Copying PNG {index} of {len(icons)}: {name}', index - 1, len(icons))
            if raw == originals[name]:
                continue
            changed.append(name)
            await target.upload(name, raw)
            if await target.read_icon(name, len(raw)) != raw:
                raise TransferError(f'Target PNG verification failed: {name}')
        progress('Saving destination pages')
        attempted_layout = True
        await target.save(deck)
        progress('Verifying destination pages')
        actual = await target.get_json('/api/deck')
        if actual.get('deck', {}).get('pages') != deck['pages']:
            mismatch = difference_path(deck['pages'], actual.get('deck', {}).get('pages'))
            raise TransferError(f'Target layout verification failed at {mismatch}.')
    except (Exception, asyncio.CancelledError) as error:
        progress('Restoring previous destination layout and icons')
        failures = []
        if attempted_layout:
            try:
                await target.save(target_info['deck'])
            except Exception:
                failures.append('layout')
        for name in reversed(changed):
            try:
                if originals[name] is None:
                    await target.delete(name)
                else:
                    await target.upload(name, originals[name])
            except Exception:
                failures.append(name)
        suffix = (' Automatic rollback incomplete: ' + ', '.join(failures)) if failures else ' Previous target layout and icons restored.'
        raise TransferError(str(error) + suffix) from error
    return {'pages': len(deck['pages']), 'tiles': sum(len(p.get('tiles', [])) for p in deck['pages']),
            'icons': len(icons), 'uploaded': len(changed)}


def install(app, authorize_form, rows, db):
    # One in-memory job at a time. Keep only the latest result; passwords are
    # passed directly to the running coroutine and never stored in job status.
    job = None
    task = None

    def public_status():
        return dict(job) if job else {'state': 'idle'}

    async def run(source_device, target_device, source_password, target_password):
        def progress(message, current=0, total=0):
            job.update(message=message, current=current, total=total)
        try:
            async with ClientSession(timeout=ClientTimeout(total=30), trust_env=False) as session:
                source = Portal(session, source_device, source_password)
                target = Portal(session, target_device, target_password)
                result = await transfer(source, target, progress)
            job.update(state='done', result=result, message='Copy complete', current=0, total=0)
        except TransferError as e:
            job.update(state='failed', message=str(e), current=0, total=0)
            logging.warning('Layout copy failed: %s', str(e))
        except asyncio.CancelledError:
            job.update(state='failed', message='Companion stopped during transfer. Check the destination layout before retrying.')
            raise
        except Exception:
            job.update(state='failed', message='Unexpected transfer failure. Check the Companion log and destination before retrying.')
            logging.exception('Unexpected layout copy failure')

    async def copy_layout(request):
        nonlocal job, task
        form = await authorize_form(request)
        if task is not None and not task.done():
            return web.json_response(public_status(), status=409)
        if form.get('confirm') != 'yes':
            raise web.HTTPBadRequest(text='Confirm replacement of destination pages.')
        source_id, target_id = str(form.get('source', '')), str(form.get('target', ''))
        if not source_id or source_id == target_id:
            raise web.HTTPBadRequest(text='Select two different devices.')
        paired = {r['id'] for r in db.execute("SELECT id FROM secure_keys WHERE state='paired'")}
        devices = {d['id']: d for d in rows() if d['online'] and d['id'] in paired}
        if source_id not in devices or target_id not in devices:
            raise web.HTTPBadRequest(text='Both devices must be online and securely paired.')
        try:
            if device_address(devices[source_id]) == device_address(devices[target_id]):
                raise TransferError('The devices report the same IP address.')
        except TransferError as e:
            raise web.HTTPBadRequest(text=str(e))
        job = {'id': secrets.token_urlsafe(16), 'state': 'running', 'source': source_id,
               'target': target_id, 'message': 'Starting layout copy', 'current': 0, 'total': 0}
        task = asyncio.create_task(run(devices[source_id], devices[target_id],
                                       str(form.get('source_password', '')), str(form.get('target_password', ''))))
        return web.json_response(public_status(), status=202)

    async def status(request):
        return web.json_response(public_status())

    async def stop(app):
        if task is not None and not task.done():
            # Allow rollback to finish on ordinary cancellation. Hard shutdown
            # or power loss cannot guarantee recovery.
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app.router.add_post('/api/v1/copy-layout', copy_layout)
    app.router.add_get('/api/v1/copy-layout', status)
    app.on_cleanup.append(stop)
