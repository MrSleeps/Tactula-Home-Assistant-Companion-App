"""Paired-device wallpaper API, signed responses over the dedicated LAN listener."""
import asyncio
import io
import hashlib
import json
import re
import time
from aiohttp import web
from secure_pairing import valid, proof
from wallpapers import FORMATS, crop_image, load_rgb
from PIL import ImageOps, Image


def gallery_snapshot(root, ids, size):
    revisions = {}
    for ident in ids:
        meta = json.loads((root/ident/'meta.json').read_text())
        revisions[ident] = hashlib.sha256(json.dumps(meta.get('crops', {}), sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:16]
    generation = hashlib.sha256(json.dumps([list(size), [(i, revision, ids[i]) for i, revision in revisions.items()]], separators=(',', ':')).encode()).hexdigest()
    return generation, revisions


def install(app, data, db, assigned, media_root=None, asset_alias=lambda d: d):
    root = data / 'wallpapers'
    seen = {}
    slots = asyncio.Semaphore(2)

    def authenticate(request, require_geometry=True):
        device = request.headers.get('X-Tactula-Device', '')
        nonce = request.headers.get('X-Tactula-Nonce', '')
        stamp = request.headers.get('X-Tactula-Time', '')
        signature = request.headers.get('X-Tactula-Proof', '')
        if not (re.fullmatch(r'(?:touchdeck|tactula)_[0-9a-f]{6}', device) and re.fullmatch(r'[0-9a-f]{32}', nonce) and re.fullmatch(r'[0-9]{10}', stamp)):
            raise web.HTTPUnauthorized()
        now = time.time()
        if abs(now - int(stamp)) > 60:
            raise web.HTTPUnauthorized()
        row = db.execute("SELECT secure_keys.key, devices.width, devices.height, display_geometry.rotation FROM secure_keys JOIN devices USING(id) LEFT JOIN display_geometry USING(id) WHERE secure_keys.id=? AND secure_keys.state='paired'", (device,)).fetchone()
        label = f'gallery-v1:{device}:{stamp}:{nonce}:GET:{request.path}'
        if not row or not valid(row['key'], label, signature):
            raise web.HTTPUnauthorized()
        for k, expiry in list(seen.items()):
            if expiry < now: del seen[k]
        if (device, nonce) in seen: raise web.HTTPUnauthorized()
        if len(seen) >= 4096: raise web.HTTPServiceUnavailable()
        seen[device, nonce] = int(stamp) + 61
        size = (row['width'], row['height'])
        fmt = next((k for k,v in FORMATS.items() if v == size), None)
        if require_geometry and (row['rotation'] is None or fmt is None):
            raise web.HTTPConflict(text='Awaiting supported authenticated display geometry')
        return device, fmt, size, row['key'], nonce

    def signed(raw, key, nonce, path, content_type):
        digest = hashlib.sha256(raw).hexdigest()
        return web.Response(body=raw, content_type=content_type, headers={'X-Tactula-Digest': digest, 'X-Tactula-Proof': proof(key, f"gallery-response-v1:{nonce}:{path}:{digest}")})

    async def manifest(request):
        device, fmt, size, key, nonce = authenticate(request)
        usage = assigned(device)
        ids = list(usage)
        result = {'version': 1, 'width': size[0], 'height': size[1]}
        try: result['generation'], revisions = gallery_snapshot(root, usage, size)
        except (OSError, ValueError): raise web.HTTPConflict(text='Gallery changed; retry sync')
        if 'page' in request.match_info:
            page = int(request.match_info['page'])
            total = len(ids)
            start = page * 64
            result.update(page=page, total=total, more=start + 64 < total)
            ids = ids[start:start + 64]
        result['images'] = [{'id': i, 'path': f'/api/v1/delivery/images/{i}.jpg'} for i in ids]
        if 'page' in request.match_info:
            for entry in result['images']:
                entry['revision'] = revisions[entry['id']]
                entry['usage'] = usage[entry['id']]
        return signed(json.dumps(result, separators=(',', ':')).encode(), key, nonce, request.path, 'application/json')

    async def image(request):
        device, fmt, size, key, nonce = authenticate(request)
        ident = request.match_info['id']
        if ident not in assigned(device): raise web.HTTPNotFound()
        p = root / ident
        legacy = asset_alias(device)  # resolve on the event loop, not the image thread
        def encode(im):
            for quality in range(88, 4, -4):
                out = io.BytesIO(); im.save(out, format='JPEG', quality=quality, optimize=True, progressive=False)
                if out.tell() <= 200 * 1024: return out.getvalue()
            raise web.HTTPUnprocessableEntity(text='Cannot fit JPEG within device limit')
        def render():
            meta = json.loads((p/'meta.json').read_text())
            override = f'device-{device}--{fmt}'
            orientation = 'landscape' if size[0] > size[1] else 'portrait'
            crops = meta.get('crops', {})
            # Saved device override first; shared variant next; legacy format next.
            legacy_override = f'device-{legacy}--{fmt}'
            for target in dict.fromkeys((override, legacy_override, fmt)):
                candidate = p/(target+'.jpg')
                if candidate.is_file() and (target in (override, legacy_override) or orientation in crops or fmt in crops or fmt == 'p4'):
                    raw = candidate.read_bytes()
                    if len(raw) <= 200 * 1024: return raw
                    with Image.open(io.BytesIO(raw)) as existing:
                        return encode(existing.convert("RGB"))
            im = load_rgb(p/'original')
            spec = crops.get(orientation)
            if spec:
                reference = (1280,800) if orientation == 'landscape' else (800,1280)
                im = crop_image(im, reference, **spec)
            im = ImageOps.fit(im, size, Image.Resampling.LANCZOS)
            return encode(im)
        async with slots:
            try: raw = await asyncio.to_thread(render)
            except FileNotFoundError: raise web.HTTPNotFound()
        # Check authorization again after yielding to processing/deletion/unpairing.
        current = db.execute("SELECT key FROM secure_keys WHERE id=? AND state='paired'",(device,)).fetchone()
        if ident not in assigned(device) or not current or current['key'] != key:
            raise web.HTTPNotFound()
        return signed(raw,key,nonce,request.path,'image/jpeg')

    async def sounds(request):
        device, _, _, key, nonce = authenticate(request, require_geometry=False)
        from sounds import sound_catalog
        from pathlib import Path
        try:
            async with slots:
                catalog = await asyncio.to_thread(sound_catalog, Path(media_root or '/media'))
        except OSError:
            raise web.HTTPServiceUnavailable(text='Sound library unavailable')
        current = db.execute("SELECT key FROM secure_keys WHERE id=? AND state='paired'", (device,)).fetchone()
        if not current or current['key'] != key:
            raise web.HTTPUnauthorized()
        page = int(request.match_info['page'])
        start = page * 12
        result = {'version': 1, 'page': page, 'more': start + 12 < len(catalog),
                  'sounds': catalog[start:start+12]}
        return signed(json.dumps(result, separators=(',', ':')).encode(), key, nonce, request.path, 'application/json')

    async def voice_sound(request):
        device, _, _, key, nonce = authenticate(request, require_geometry=False)
        from sounds import voice_sound_pcm
        from pathlib import Path
        import subprocess
        try:
            async with slots:
                raw = await asyncio.to_thread(voice_sound_pcm, Path(media_root or '/media'), request.match_info['name'])
        except FileNotFoundError:
            raise web.HTTPNotFound()
        except (ValueError, subprocess.SubprocessError):
            raise web.HTTPUnprocessableEntity(text='Choose a supported sound of at most two seconds')
        except OSError:
            raise web.HTTPServiceUnavailable(text='Voice sound delivery unavailable')
        current = db.execute("SELECT key FROM secure_keys WHERE id=? AND state='paired'", (device,)).fetchone()
        if not current or current['key'] != key:
            raise web.HTTPUnauthorized()
        return signed(raw, key, nonce, request.path, 'application/octet-stream')

    app.router.add_get(r'/api/v1/delivery/voice-sounds/{name:[a-z0-9_-]{1,48}-[0-9a-f]{16}\.(?:wav|mp3)}', voice_sound, allow_head=False)
    app.router.add_get(r'/api/v1/delivery/sounds/{page:[0-9]{1,2}}', sounds, allow_head=False)
    app.router.add_get('/api/v1/delivery/manifest', manifest, allow_head=False)
    app.router.add_get(r'/api/v1/delivery/manifest/{page:[0-9]{1,8}}', manifest, allow_head=False)
    app.router.add_get(r'/api/v1/delivery/images/{id:[0-9a-f]{32}}.jpg', image, allow_head=False)
