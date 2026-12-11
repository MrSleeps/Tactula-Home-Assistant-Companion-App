"""Copy only dashboard pages and PNG icons between paired local devices."""
import asyncio
import copy
import ipaddress
import json
import re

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


async def transfer(source, target):
    source_info = await source.get_json('/api/deck')
    target_info = await target.get_json('/api/deck')
    deck = layout_for(source_info, target_info)
    modules = module_keys(deck)
    if modules:
        registry = await target.get_json('/api/modules/widgets', missing=True)
        available = {w.get('id') for w in (registry or {}).get('widgets', [])}
        missing = modules - available
        if missing:
            raise TransferError('Install/start the required extensions on the target first: ' + ', '.join(sorted(missing)))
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
    for name, size in src_files.items():
        icons[name] = await source.read_icon(name, size)
        originals[name] = await target.read_icon(name, dst_files[name]) if name in dst_files else None
    changed = []
    attempted_layout = False
    try:
        for name, raw in icons.items():
            if raw == originals[name]:
                continue
            changed.append(name)
            await target.upload(name, raw)
            if await target.read_icon(name, len(raw)) != raw:
                raise TransferError(f'Target PNG verification failed: {name}')
        attempted_layout = True
        await target.save(deck)
        actual = await target.get_json('/api/deck')
        if actual.get('deck', {}).get('pages') != deck['pages']:
            raise TransferError('Target layout verification failed.')
    except (TransferError, ClientError, asyncio.TimeoutError) as error:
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
    lock = asyncio.Lock()

    async def copy_layout(request):
        form = await authorize_form(request)
        if lock.locked():
            raise web.HTTPConflict(text='Another layout copy is running.')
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
            async with lock, ClientSession(timeout=ClientTimeout(total=30), trust_env=False) as session:
                source = Portal(session, devices[source_id], str(form.get('source_password', '')))
                target = Portal(session, devices[target_id], str(form.get('target_password', '')))
                result = await transfer(source, target)
        except TransferError as e:
            raise web.HTTPBadRequest(text=str(e))
        return web.json_response(result)

    app.router.add_post('/api/v1/copy-layout', copy_layout)
