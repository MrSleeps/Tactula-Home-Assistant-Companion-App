"""Ingress-only sound library backed by Home Assistant local media."""
import asyncio
import hashlib
import html
import math
import os
import re
import secrets
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path
from aiohttp import web
from mutagen.mp3 import MP3
from mutagen.wave import WAVE
from mutagen import MutagenError
from ui import chrome

FOLDER = 'tactula-sounds'
MAX_SOUND = 10 * 1024 * 1024
MAX_TOTAL = 100 * 1024 * 1024
MAX_FILES = 100
NAME = re.compile(r'[a-z0-9_-]{1,48}-[0-9a-f]{16}\.(?:wav|mp3)')
MIME = {'.wav': 'audio/wav', '.mp3': 'audio/mpeg'}


@contextmanager
def sound_dir(root, create=False):
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if create:
            try:
                os.mkdir(FOLDER, 0o755, dir_fd=root_fd)
            except FileExistsError:
                pass
        fd = os.open(FOLDER, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
        try:
            yield fd
        finally:
            os.close(fd)
    finally:
        os.close(root_fd)


def entries(fd):
    result = []
    for name in sorted(os.listdir(fd)):
        if not NAME.fullmatch(name):
            continue
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISREG(st.st_mode):
            result.append((name, st.st_size))
    return result


def sound_duration_ms(fd, name):
    """Read the audio stream duration, not a guess based on file size."""
    try:
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_SOUND:
                return 0
            info = (WAVE(stream) if name.endswith('.wav') else MP3(stream)).info
            length = float(info.length)
            if not math.isfinite(length) or not 0 < length <= 10800:
                return 0
            return math.ceil(length * 1000)
    except (OSError, ValueError, MutagenError, OverflowError, EOFError):
        return 0


def sound_library(root):
    with sound_dir(root) as fd:
        return [(name, size, sound_duration_ms(fd, name)) for name, size in entries(fd)]


def display_name(name):
    return name.rsplit('-', 1)[0].replace('-', ' ').replace('_', ' ').strip().capitalize()


def sound_alias(name):
    """Stable original-name alias reconstructed from the stored digest name."""
    stem, suffix = name.rsplit('.', 1)
    return stem.rsplit('-', 1)[0] + '.' + suffix


def sound_catalog(root):
    try:
        sounds = sound_library(root)
    except FileNotFoundError:
        sounds = []
    return [{'name': display_name(name), 'format': Path(name).suffix[1:].upper(),
             'alias': sound_alias(name), 'url': 'media-source://media_source/local/' + FOLDER + '/' + name,
             'duration_ms': duration} for name, size, duration in sounds]


def voice_sound_pcm(root, name):
    """Decode a short content-addressed shared cue for local 16 kHz playback."""
    if not NAME.fullmatch(name):
        raise FileNotFoundError(name)
    with sound_dir(root) as fd:
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_SOUND:
                raise ValueError('Invalid sound file')
            raw = stream.read(MAX_SOUND + 1)
        duration = sound_duration_ms(fd, name)
    if len(raw) > MAX_SOUND or hashlib.sha256(raw).hexdigest()[:16] != name.rsplit('-',1)[1].split('.')[0]:
        raise ValueError('Sound changed')
    if not 0 < duration <= 2000:
        raise ValueError('Voice cues must be at most two seconds')
    # Bound both decode duration and output. No file/URL access by the decoder.
    result = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error',
                             '-protocol_whitelist', 'pipe', '-i', 'pipe:0',
                             '-t', '2.001', '-ac', '1', '-ar', '16000',
                             '-f', 's16le', 'pipe:1'], input=raw,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=5, check=True)
    pcm = result.stdout
    if not pcm or len(pcm) % 2 or len(pcm) > 64000:
        raise ValueError('Decoded sound exceeds two seconds')
    return pcm


def sound_name(filename, raw):
    suffix = Path(filename).suffix.lower()
    if suffix == '.wav':
        valid = len(raw) >= 44 and raw[:4] == b'RIFF' and raw[8:12] == b'WAVE'
    elif suffix == '.mp3':
        valid = len(raw) >= 10 and (raw[:3] == b'ID3' or
                (raw[0] == 0xff and raw[1] & 0xe0 == 0xe0 and raw[1] & 0x06 == 0x02))
    else:
        valid = False
    if not valid:
        raise ValueError('Choose a WAV or MP3 audio file.')
    stem = re.sub(r'[^a-z0-9_-]+', '-', Path(filename).stem.lower()).strip('-_')[:48] or 'sound'
    return stem + '-' + hashlib.sha256(raw).hexdigest()[:16] + suffix


def save_sound(root, filename, raw):
    name = sound_name(filename, raw)
    with sound_dir(root, create=True) as fd:
        existing = entries(fd)
        if any(n == name for n, _ in existing):
            return name, True
        if len(existing) >= MAX_FILES or sum(n for _, n in existing) + len(raw) > MAX_TOTAL:
            raise ValueError('Sound library is full (100 files or 100 MiB).')
        tmp = '.upload-' + secrets.token_hex(16)
        try:
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                   0o644, dir_fd=fd), 'wb') as out:
                out.write(raw)
            # Atomic publication without overwriting an existing file or symlink.
            os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            try:
                os.unlink(tmp, dir_fd=fd)
            except FileNotFoundError:
                pass
    return name, False


def install(app, csrf, version, root):
    root = Path(root)
    lock = asyncio.Lock()
    esc = html.escape

    async def page(request):
        try:
            sounds = await asyncio.to_thread(sound_library, root)
        except FileNotFoundError:
            sounds = []
        except OSError:
            raise web.HTTPServiceUnavailable(text='Sound storage unavailable.')
        rows = []
        for name, size, duration in sounds:
            uri = 'media-source://media_source/local/' + FOLDER + '/' + name
            alarm_uri = uri + (f'#tactula-duration-ms={duration}' if duration else '')
            duration_label = f'{duration / 1000:.3f} seconds' if duration else 'Duration unavailable'
            rows.append(f'<div class="sound-card"><div class="sound-info"><strong>{esc(display_name(name))}</strong>'
                        f'<span>{esc(Path(name).suffix[1:].upper())} · {size / 1024:.1f} KiB · {duration_label}</span></div>'
                        f'<audio controls preload="metadata" src="./sounds/play/{name}"></audio>'
                        f'<div class="sound-actions"><button type="button" class="sound-copy secondary-action" data-url="{esc(alarm_uri)}">Copy URL</button>'
                        f'<form method="post" action="./sounds/delete/{name}"><input type="hidden" name="csrf" value="{csrf}">'
                        '<button class="danger-action">Remove</button></form></div>'
                        f'<details class="sound-details"><summary>Show alarm URL</summary><input aria-label="Tactula alarm URL" readonly value="{esc(alarm_uri)}"></details></div>')
        notice = '<p role="status">Sound uploaded. Select it in Tactula or copy its media URL below.</p>' if request.query.get('uploaded') else ''
        return web.Response(content_type='text/html', text=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="./style.css?v={esc(version)}-library2"><title>Sounds · Tactula Companion</title><body><main>{chrome(version,"sounds")}<article>
<section><h2>Sounds</h2><p>Upload a short WAV or MP3 for notifications and timer alarms on Home Assistant media players. Files are stored in Home Assistant Media / tactula-sounds, not on the touchscreen.</p>
<p>Choose a sound in the Tactula Audio, Notifications or Time settings, or use Copy URL to configure it manually. Your player must support the sound format.</p>
<p>Maximum 10 MiB per sound, 100 files or 100 MiB total. This library is shared with Home Assistant and other Companion installations. Removing a sound will affect notifications and alarms that use its URL.</p>
{notice}<form id="sound-upload" data-csrf="{csrf}"><div id="drop-zone" tabindex="0" role="button" aria-label="Choose or drop sounds"><strong>Drag and drop sounds here</strong><span>or click to browse · WAV, MP3</span></div>
<input id="sound-files" type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" multiple hidden>
<div id="upload-queue" hidden><div class="queue-heading"><strong id="file-selection" aria-live="polite"></strong><div class="actions"><button id="clear-selection" type="button" class="secondary-action">Clear selection</button><button id="upload-submit" type="submit" disabled>Upload sounds</button></div></div>
<progress id="upload-progress" aria-label="Sounds processed" hidden></progress><div class="queue-scroll"><table class="upload-table"><thead><tr><th>Format</th><th>Filename</th><th>Size</th><th>Status</th></tr></thead><tbody id="upload-rows"></tbody></table></div></div></form>
<p id="upload-status" role="status" aria-live="polite"></p><noscript>Enable JavaScript to use the sound uploader.</noscript></section>
<section><h2>Sound library ({len(sounds)})</h2><p id="sound-copy-status" role="status" aria-live="polite"></p><div class="sound-list">{''.join(rows) or '<p>No sounds uploaded yet.</p>'}</div></section></article></div></main><script src="./sounds.js?v={esc(version)}-library3" defer></script></body></html>''')

    async def upload(request):
        if request.content_type != 'multipart/form-data':
            raise web.HTTPBadRequest(text='Expected a sound upload.')
        reader = await request.multipart()
        field = await reader.next()
        if field is None or field.name != 'csrf':
            raise web.HTTPForbidden()
        value = await field.read_chunk(8192)
        if len(value) > 128 or not field.at_eof() or not secrets.compare_digest(value, csrf.encode()):
            raise web.HTTPForbidden()
        field = await reader.next()
        if field is None or field.name != 'sound' or not field.filename or len(field.filename) > 255:
            raise web.HTTPBadRequest(text='Choose one WAV or MP3 file.')
        raw = bytearray()
        while True:
            chunk = await field.read_chunk(65536)
            if not chunk:
                break
            raw.extend(chunk)
            if len(raw) > MAX_SOUND:
                raise web.HTTPRequestEntityTooLarge(max_size=MAX_SOUND, actual_size=len(raw))
        if await reader.next() is not None:
            raise web.HTTPBadRequest(text='Upload one sound at a time.')
        try:
            async with lock:
                name, duplicate = await asyncio.to_thread(save_sound, root, field.filename, bytes(raw))
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
        except OSError:
            raise web.HTTPServiceUnavailable(text='Cannot save sound. Check the writable Home Assistant media mount and free space.')
        if request.headers.get('Accept') == 'application/json':
            return web.json_response({'name': name, 'duplicate': duplicate})
        raise web.HTTPSeeOther(location='../sounds?uploaded=1')

    async def play(request):
        name = request.match_info['name']
        if not NAME.fullmatch(name):
            raise web.HTTPNotFound()
        try:
            with sound_dir(root) as fd:
                with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as f:
                    st = os.fstat(f.fileno())
                    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_SOUND:
                        raise web.HTTPNotFound()
                    raw = f.read(MAX_SOUND + 1)
                    if len(raw) > MAX_SOUND:
                        raise web.HTTPNotFound()
        except OSError:
            raise web.HTTPNotFound()
        return web.Response(body=raw, content_type=MIME[Path(name).suffix])

    async def delete(request):
        form = await request.post()
        if not secrets.compare_digest(str(form.get('csrf', '')).encode(), csrf.encode()):
            raise web.HTTPForbidden()
        name = request.match_info['name']
        if not NAME.fullmatch(name):
            raise web.HTTPNotFound()
        try:
            async with lock:
                with sound_dir(root) as fd:
                    if not stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                        raise web.HTTPNotFound()
                    os.unlink(name, dir_fd=fd)
        except OSError:
            raise web.HTTPNotFound()
        raise web.HTTPSeeOther(location='../../sounds')

    async def javascript(request):
        return web.Response(body=Path(__file__).with_name('sounds.js').read_bytes(), content_type='application/javascript')

    app.add_routes([web.get('/sounds.js', javascript), web.get('/sounds', page), web.post('/sounds/upload', upload),
                    web.get('/sounds/play/{name}', play), web.post('/sounds/delete/{name}', delete)])
