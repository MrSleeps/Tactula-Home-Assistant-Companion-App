"""Ingress-only wallpaper library. Originals and generated JPEGs are persistent."""
import asyncio
import html
import hashlib
import logging
import io
import json
import math
import os
import re
import secrets
import shutil
import tempfile
from pathlib import Path
from ui import chrome
from aiohttp import web
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD = 20 * 1024 * 1024
MIB = 1024 * 1024
DEFAULT_STORAGE_MIB = 2048
MAX_PIXELS = 40_000_000
MAX_JPEG_PIXELS = 200_000_000
# Pillow checks dimensions before draft() can reduce the decode. Keep a hard
# ceiling, then enforce the stricter non-JPEG limit before decoding.
Image.MAX_IMAGE_PIXELS = MAX_JPEG_PIXELS
JPEG_WORK_SIZE = 4096
SIZE = (1280, 800)
FORMATS = {"p4": SIZE, "p4p": (800,1280), "s3": (320,480), "s3l": (480,320),
           "7b": (1024,600), "7bp": (600,1024)}
# Keep the existing shared crop reference sizes first for backward compatibility.
SHARED = {"landscape": ("p4", "s3l", "7b"), "portrait": ("p4p", "s3", "7bp")}
FORMAT_LABELS = {"p4":"P4 · Landscape · 1280 × 800", "p4p":"P4 · Portrait · 800 × 1280",
                 "s3":"S3 · Portrait · 320 × 480", "s3l":"S3 · Landscape · 480 × 320",
                 "7b":"Waveshare 7B · Landscape · 1024 × 600",
                 "7bp":"Waveshare 7B · Portrait · 600 × 1024"}


def crop_image(image, size, zoom=1, x=.5, y=.5):
    w, h = image.size
    scale = max(size[0]/w, size[1]/h)*zoom
    cw, ch = size[0]/scale, size[1]/scale
    left, top = (w-cw)*x, (h-ch)*y
    return image.resize(size, Image.Resampling.LANCZOS, box=(left, top, min(w,left+cw), min(h,top+ch)))


def decode_rgb(src):
    if src.format not in ('JPEG', 'PNG', 'WEBP'):
        raise ValueError('Unsupported image format: '+str(src.format))
    limit = MAX_JPEG_PIXELS if src.format == 'JPEG' else MAX_PIXELS
    if src.width * src.height > limit:
        raise ValueError(f'Image resolution {src.width} × {src.height} exceeds {limit//1_000_000} megapixels.')
    original_size = src.size
    if src.getexif().get(274) in (5,6,7,8):
        original_size = original_size[::-1]
    if src.format == 'JPEG' and max(src.size) > JPEG_WORK_SIZE:
        # Choose the largest native JPEG reduction that retains enough detail
        # for screen-sized crops, without decoding the full sensor raster.
        ratio = min(1, JPEG_WORK_SIZE/max(src.size))
        src.draft('RGB', tuple(max(1,int(v*ratio)) for v in src.size))
        src.thumbnail((JPEG_WORK_SIZE,JPEG_WORK_SIZE), Image.Resampling.LANCZOS)
    im = ImageOps.exif_transpose(src)
    if im.mode == 'RGB':
        return im.copy(), original_size
    rgba = im.convert('RGBA')
    bg = Image.new('RGB', rgba.size, 'black')
    bg.paste(rgba, mask=rgba.getchannel('A'))
    return bg, original_size


def load_rgb(path):
    with Image.open(path) as src:
        return decode_rgb(src)[0]


def format_storage_bytes(size):
    for unit, scale, precision in (('TiB', MIB**2, 2), ('GiB', MIB*1024, 2),
                                   ('MiB', MIB, 1), ('KiB', 1024, 1)):
        if size >= scale:
            return f'{size/scale:.{precision}f} {unit}'
    return f'{size} B'


def install(app, data, csrf, version, devices=lambda: [], storage_mib=0, remote_cache_mib=1024, asset_alias=lambda d: d):
    root = data / 'wallpapers'
    root.mkdir(mode=0o700, exist_ok=True)
    lock = asyncio.Lock()
    settings_path = root / 'settings.json'
    # Zero preserves the previous web UI setting on upgrade; explicit HA options win.
    limit_mib = storage_mib or DEFAULT_STORAGE_MIB
    if not storage_mib and settings_path.exists():
        try:
            legacy = json.loads(settings_path.read_text())['limit_mib']
            if type(legacy) is int and 64 <= legacy <= 1048576:
                limit_mib = legacy
        except (OSError, ValueError, KeyError, TypeError):
            logging.warning('Cannot read legacy wallpaper quota; using default')

    def usage():
        return sum(f.stat().st_size for d in root.iterdir()
                   if d.is_dir() and re.fullmatch(r'[0-9a-f]{32}', d.name)
                   for f in d.iterdir() if f.is_file())

    def storage_state():
        return dict(used_bytes=usage(), limit_mib=limit_mib,
                    free_bytes=shutil.disk_usage(root).free)

    async def storage(request):
        return web.json_response(storage_state())

    def entries():
        result = []
        for path in root.iterdir():
            if path.is_dir() and re.fullmatch(r'[0-9a-f]{32}', path.name):
                result.append(json.loads((path / 'meta.json').read_text()))
        return sorted(result, key=lambda x: (x['name'].casefold(), x['id']))

    # Build lazily in the upload worker, so upgrading does not block app startup.
    # The upload/delete lock protects this index and the underlying files.
    hashes = {}
    indexed = False

    def index_originals():
        nonlocal indexed
        if indexed:
            return
        for path in sorted(root.iterdir()):
            if not path.is_dir() or not re.fullmatch(r'[0-9a-f]{32}', path.name):
                continue
            try:
                meta = json.loads((path/'meta.json').read_text())
                with (path/'original').open('rb') as original:
                    digest = hashlib.file_digest(original, 'sha256').hexdigest()
                hashes.setdefault(digest, set()).add(path.name)
            except (OSError, ValueError):
                logging.getLogger(__name__).warning('Could not index wallpaper %s', path.name)
        indexed = True

    def store(raw, name, remote=None):
        index_originals()
        digest = hashlib.sha256(raw).hexdigest()
        for existing in sorted(hashes.get(digest, ())):
            meta = json.loads((root/existing/'meta.json').read_text())
            changed = False
            if not remote and meta.get('source') and not meta.get('personal'):
                meta['personal'] = True; changed = True
            if remote and remote.get('source') == 'media' and not meta.get('media_linked'):
                meta['media_linked'] = True; changed = True
            if changed:
                tmp = root/existing/'meta.tmp'
                tmp.write_text(json.dumps(meta)); os.replace(tmp, root/existing/'meta.json')
            return meta, True
        ident = secrets.token_hex(16)
        with tempfile.TemporaryDirectory(dir=root, prefix='.upload-') as temp:
            p = Path(temp)
            try:
                with Image.open(io.BytesIO(raw)) as src:
                    bg, dimensions = decode_rgb(src)
                    output = ImageOps.fit(bg, SIZE, Image.Resampling.LANCZOS)
                    output.save(p / 'p4.jpg', quality=88, optimize=True)
                    output.resize((320, 200), Image.Resampling.LANCZOS).save(p / 'thumb.jpg', quality=82)
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
                raise ValueError('Invalid or unsupported image.') from exc
            (p / 'original').write_bytes(raw)
            meta = dict(id=ident, name=name, width=dimensions[0], height=dimensions[1], bytes=len(raw), output_bytes=(p/'p4.jpg').stat().st_size)
            if remote: meta.update(remote)
            (p/'meta.json').write_text(json.dumps(meta))
            incoming = sum(f.stat().st_size for f in p.iterdir() if f.is_file())
            if remote and remote.get("source") != "media":
                # Protect explicit gallery selections, personal uploads and edited crops.
                gallery_path = data/'galleries.json'
                galleries = json.loads(gallery_path.read_text()).get('galleries', {}) if gallery_path.exists() else {}
                protected = {i for g in galleries.values() for i in g.get('images', [])}
                candidates = []
                remote_used = 0
                for d in root.iterdir():
                    if not re.fullmatch(r'[0-9a-f]{32}',d.name) or not (d/'meta.json').is_file(): continue
                    m = json.loads((d/'meta.json').read_text())
                    if not m.get('source') or m.get('source') == 'media': continue
                    n = sum(f.stat().st_size for f in d.iterdir() if f.is_file())
                    remote_used += n
                    if d.name not in protected and not m.get('personal') and not m.get('crops') and not m.get('media_linked'):
                        candidates.append(((d/'meta.json').stat().st_mtime, d, n))
                need = max(0, remote_used + incoming - remote_cache_mib*MIB, usage() + incoming - limit_mib*MIB)
                if need > sum(n for _,_,n in candidates): raise ValueError('Remote cache full: protected images cannot be evicted')
                # Move into staging first; if installation fails, restore all victims.
                victims = []
                try:
                    for _,d,n in sorted(candidates):
                        if need <= 0: break
                        trash = root/('.evict-'+d.name)
                        os.rename(d, trash); victims.append((d,trash)); need -= n
                    os.rename(p, root / ident)
                except BaseException:
                    for d,trash in reversed(victims): os.rename(trash,d)
                    raise
                for d,trash in victims:
                    for ids in hashes.values(): ids.discard(d.name)
                    shutil.rmtree(trash)
                hashes.setdefault(digest,set()).add(ident)
                return meta, False
            used = usage() + incoming
            if used > limit_mib * MIB:
                raise ValueError(f'Wallpaper storage limit reached ({limit_mib} MiB).')
            os.rename(p, root / ident)
        hashes.setdefault(digest, set()).add(ident)
        return meta, False

    def crop_targets():
        result = {k: dict(width=FORMATS[v[0]][0], height=FORMATS[v[0]][1], label=k.title(), legacy=list(v)) for k,v in SHARED.items()}
        for d in devices():
            # MQTT registry dimensions are model defaults, not live rotation telemetry.
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', d['id']):
                continue
            pair = (d['width'], d['height'])
            reported = d.get("rotation") is not None
            formats = [k for k,v in FORMATS.items() if v == pair or (not reported and v == pair[::-1])]
            for k in formats:
                result[f"device-{d['id']}--{k}"] = dict(width=FORMATS[k][0], height=FORMATS[k][1], label=f"{d['name']} ({d['id']}) · {FORMAT_LABELS[k]}" + (" · reported orientation" if reported else " · choose orientation"), reported=reported, fallback=next(o for o, variants in SHARED.items() if k in variants), legacy=[k])
        return result

    async def targets(request):
        return web.json_response(crop_targets())

    async def page(request):
        state = storage_state()
        used = state['used_bytes']
        limit = state['limit_mib'] * MIB
        disk_free = state['free_bytes']
        remaining = max(0, limit - used)
        over = max(0, used - limit)
        quota_note = f' · {format_storage_bytes(over)} over limit' if over else ''
        disk_warning = '' if disk_free < remaining else ' hidden'
        cards = []
        for item in entries():
            ident = item['id']; name = html.escape(item['name']); credit = html.escape(item.get('credit',''))
            cards.append(f'''<div class="wallpaper-card"><a href="./wallpapers/{ident}/p4.jpg" target="_blank" rel="noopener"><img loading="lazy" src="./wallpapers/{ident}/thumb.jpg" alt="{name}"></a><div class="wallpaper-info"><strong>{name}</strong><p>{credit}</p><p>{item['width']} × {item['height']} original · P4 1280 × 800</p><div class="actions"><button type="button" class="crop-open" data-id="{ident}">Adjust crop</button><a href="./wallpapers/{ident}/p4.jpg" download="tactula-{ident}.jpg">Download P4 JPEG</a><form method="post" action="./wallpapers/{ident}/delete"><input type="hidden" name="csrf" value="{csrf}"><button class="danger-action">Delete</button></form></div></div></div>''')
        body = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Wallpapers · Tactula Companion</title><link rel="stylesheet" href="./style.css?v={version}"><body><main>{chrome(version, 'wallpapers')}<article><section><h2>Wallpaper library</h2><p>Upload JPEG, PNG or WebP images. Originals are retained. Library previews use 1280 × 800; gallery images are sized for each paired display. Maximum 20 MiB per image; JPEG up to 200 MP, PNG and WebP up to 40 MP; <span id="storage-limit-label">{format_storage_bytes(limit)} total storage.</span></p><div class="storage-settings"><h3>Wallpaper storage</h3><div role="status" aria-live="polite"><p class="storage-summary"><span><strong id="storage-used">{format_storage_bytes(used)}</strong> <span id="storage-usage">of {format_storage_bytes(limit)} used</span></span><strong id="storage-percent">{used/limit*100:.1f}%</strong></p><progress id="storage-meter" max="{limit}" value="{min(used, limit)}" aria-label="Wallpaper storage quota usage"></progress><p class="storage-summary storage-detail"><span>Library quota</span><span id="storage-remaining">{format_storage_bytes(remaining)} available{quota_note}</span></p></div><div class="storage-disk"><div><strong>Physical disk space</strong><p>Available on the filesystem hosting the wallpaper library</p></div><strong id="storage-free">{format_storage_bytes(disk_free)} free</strong></div><p id="storage-disk-warning"{disk_warning}>Physical disk space is lower than the remaining library quota and may limit uploads.</p><p>Includes originals, previews and generated images. Change the library limit in Home Assistant → Apps → Tactula Companion → Configuration, then restart the app. Lowering the limit never deletes existing files.</p></div><form id="wallpaper-upload" data-csrf="{csrf}"><div id="drop-zone" tabindex="0" role="button" aria-label="Choose or drop images"><strong>Drag and drop images here</strong><span>or click to browse · JPEG, PNG, WebP</span></div><input id="wallpaper-files" type="file" accept="image/jpeg,image/png,image/webp" multiple hidden><div id="upload-queue" hidden><div class="queue-heading"><strong id="file-selection" aria-live="polite"></strong><div class="actions"><button id="clear-selection" type="button" class="secondary-action">Clear selection</button><button id="upload-submit" type="submit" disabled>Upload images</button></div></div><progress id="upload-progress" aria-label="Files processed" hidden></progress><div class="queue-scroll"><table class="upload-table"><thead><tr><th>Preview</th><th>Filename</th><th>Size</th><th>Status</th></tr></thead><tbody id="upload-rows"></tbody></table></div></div></form><p id="upload-status" role="status" aria-live="polite"></p></section><section><h2>Library ({len(cards)})</h2><p>Click a thumbnail to preview the optimised JPEG. Assign images to galleries to deliver them to paired devices.</p><div class="wallpaper-grid">{''.join(cards) or '<p>No wallpapers yet.</p>'}</div></section></article></div></main><dialog id="crop-dialog"><h2>Adjust wallpaper</h2><p>Drag the image to position it. Scroll or use the slider to zoom.</p><label for="crop-mode">Crop for</label><select id="crop-mode"><option value="device">Registered device</option><option value="format">Shared orientation</option></select><label for="crop-target">Orientation / device</label><select id="crop-target"></select><p id="crop-target-note"></p><div id="crop-frame"><img id="crop-image" draggable="false" alt="Wallpaper crop preview"><div class="crop-guides"></div></div><label>Zoom <input id="crop-zoom" type="range" min="1" max="4" step="0.01" value="1"></label><label>Horizontal <input id="crop-x" type="range" min="0" max="1" step="0.005" value="0.5"></label><label>Vertical <input id="crop-y" type="range" min="0" max="1" step="0.005" value="0.5"></label><p id="crop-status" role="status"></p><div class="actions"><button id="crop-reset">Reset</button><button id="crop-cancel">Cancel</button><button id="crop-save">Save selected crop</button></div></dialog><script src="./wallpapers.js?v={version}" defer></script></body></html>'''
        return web.Response(text=body, content_type='text/html')

    async def upload(request):
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''), csrf):
            raise web.HTTPForbidden()
        if request.content_type != 'application/octet-stream':
            raise web.HTTPUnsupportedMediaType()
        if lock.locked():
            raise web.HTTPTooManyRequests(text='Another image is being processed. Try again.')
        async with lock:
            raw = bytearray()
            async for chunk in request.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > MAX_UPLOAD:
                    raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=len(raw))
            name = request.query.get('name','Wallpaper')[:200] or 'Wallpaper'
            try:
                meta, duplicate = await asyncio.to_thread(store, bytes(raw), name)
            except ValueError as exc:
                raise web.HTTPBadRequest(text=str(exc)) from exc
        return web.json_response(dict(meta, duplicate=duplicate), status=200 if duplicate else 201)

    def directory(request):
        ident = request.match_info['id']
        if not re.fullmatch(r'[0-9a-f]{32}', ident) or not (root / ident).is_dir():
            raise web.HTTPNotFound()
        return root / ident

    async def image(request):
        p = directory(request) / request.match_info['kind']
        if not p.is_file(): raise web.HTTPNotFound()
        return web.Response(body=p.read_bytes(), content_type='image/jpeg', headers={'Cache-Control':'no-store'})

    async def preview(request):
        p = directory(request)
        def render():
            im = load_rgb(p/'original')
            im.thumbnail((1800,1800), Image.Resampling.LANCZOS)
            out = io.BytesIO(); im.save(out, format='JPEG', quality=90)
            return out.getvalue()
        async with lock:
            raw = await asyncio.to_thread(render)
        return web.Response(body=raw, content_type='image/jpeg', headers={'Cache-Control':'no-store'})

    async def crop_state(request):
        p = directory(request)
        crops = json.loads((p/'meta.json').read_text()).get('crops', {})
        # Show a migrated legacy crop as the current device's override until
        # the owner saves a new crop. Do not copy or rewrite image files.
        for device in devices():
            current = device['id']; legacy = asset_alias(current)
            if legacy == current: continue
            for fmt in FORMATS:
                old = f'device-{legacy}--{fmt}'; new = f'device-{current}--{fmt}'
                if old in crops: crops.setdefault(new, crops[old])
        return web.json_response(crops)

    async def save_crop(request):
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''), csrf):
            raise web.HTTPForbidden()
        try:
            body = await request.json()
            target = body['target']; zoom, x, y = (float(body[k]) for k in ('zoom','x','y'))
            spec = crop_targets()[target] if target not in FORMATS else dict(width=FORMATS[target][0], height=FORMATS[target][1])
            size = (spec["width"], spec["height"])
            if not all(math.isfinite(v) for v in (zoom,x,y)) or not (1<=zoom<=4 and 0<=x<=1 and 0<=y<=1): raise ValueError()
        except (ValueError, KeyError, TypeError, OverflowError):
            raise web.HTTPBadRequest(text='Invalid crop settings')
        async with lock:
            p = directory(request)
            def render():
                im = crop_image(load_rgb(p/'original'), size, zoom,x,y)
                meta = json.loads((p/'meta.json').read_text())
                with tempfile.TemporaryDirectory(dir=root) as t:
                    temp=Path(t); out=temp/(target+'.jpg'); im.save(out,quality=88,optimize=True)
                    names=[target+'.jpg']
                    if target in SHARED:
                        for variant in SHARED[target]:
                            output=ImageOps.fit(im, FORMATS[variant], Image.Resampling.LANCZOS)
                            output.save(temp/(variant+'.jpg'),quality=88,optimize=True)
                            names.append(variant+'.jpg')
                    if target in ('p4','landscape'):
                        im.resize((320,200),Image.Resampling.LANCZOS).save(temp/'thumb.jpg',quality=82); names.append('thumb.jpg'); meta['output_bytes']=(temp/'p4.jpg').stat().st_size
                    meta.setdefault('crops',{})[target]=dict(zoom=zoom,x=x,y=y)
                    (temp/'meta.json').write_text(json.dumps(meta)); names.append('meta.json')
                    previous=usage()
                    used=previous+sum((temp/name).stat().st_size-((p/name).stat().st_size if (p/name).exists() else 0) for name in names)
                    if used>limit_mib*MIB and used>previous: raise ValueError(f'Wallpaper storage limit reached ({limit_mib} MiB).')
                    for name in names: os.replace(temp/name,p/name)
            try: await asyncio.to_thread(render)
            except ValueError as exc: raise web.HTTPBadRequest(text=str(exc)) from exc
        return web.json_response({'ok':True, 'target':target, 'width':size[0], 'height':size[1]})

    async def delete(request):
        form = await request.post()
        if not secrets.compare_digest(str(form.get('csrf','')), csrf):
            raise web.HTTPForbidden()
        async with lock:
            p = directory(request)
            shutil.rmtree(p)
            for ids in hashes.values():
                ids.discard(p.name)
        raise web.HTTPSeeOther(location='../../wallpapers')

    async def script(request):
        return web.Response(text=Path(__file__).with_name('wallpapers.js').read_text(), content_type='application/javascript')

    app.add_routes([web.get('/wallpapers',page),web.get('/api/v1/wallpapers/storage',storage),web.get('/wallpapers.js',script),web.get('/api/v1/wallpapers/targets',targets),web.post('/api/v1/wallpapers',upload),web.get(r'/wallpapers/{id}/{kind:thumb\.jpg|landscape\.jpg|portrait\.jpg|p4\.jpg|p4p\.jpg|s3\.jpg|s3l\.jpg|7b\.jpg|7bp\.jpg|device-[A-Za-z0-9_-]+--(?:p4|p4p|s3|s3l|7b|7bp)\.jpg}',image),web.post('/wallpapers/{id}/delete',delete),web.get('/wallpapers/{id}/preview',preview),web.get('/api/v1/wallpapers/{id}/crop',crop_state),web.post('/api/v1/wallpapers/{id}/crop',save_crop)])

    async def import_image(raw,name,source,credit,url):
        async with lock:
            return await asyncio.to_thread(store,raw,name,dict(source=source,credit=credit,source_url=url))
    def prune_media_sync():
        def read_state(filename):
            p=data/filename
            return json.loads(p.read_text()) if p.exists() else {}
        media={**read_state('media-folders.json'), **read_state('immich-subscriptions.json')}
        linked={f['id'] for folder in media.values() for f in folder.get('files',{}).values()}
        galleries=read_state('galleries.json').get('galleries',{})
        selected={i for g in galleries.values() for i in g.get('images',[])}
        sources=read_state('sources.json')
        remote={i for source in sources.values() if isinstance(source,dict) for i in source.get('images',{}).values()}
        for d in root.iterdir():
            if not re.fullmatch(r'[0-9a-f]{32}',d.name) or not (d/'meta.json').is_file(): continue
            m=json.loads((d/'meta.json').read_text())
            if d.name not in linked and m.get('media_linked'):
                m.pop('media_linked',None)
                tmp=d/'meta.tmp'; tmp.write_text(json.dumps(m)); os.replace(tmp,d/'meta.json')
            if m.get('source')=='media' and d.name not in linked|selected|remote and not m.get('personal') and not m.get('crops'):
                shutil.rmtree(d)
                for ids in hashes.values(): ids.discard(d.name)
    async def prune_media():
        async with lock:
            # Keep the reference check and cache deletion atomic relative to gallery/source edits.
            prune_media_sync()
    import_image.prune_media = prune_media
    return import_image
