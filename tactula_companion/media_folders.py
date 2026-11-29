"""Read-only HA media subscriptions. Cache imports through the wallpaper library."""
import asyncio
import html
import json
import logging
import os
import secrets
import stat
import time
from pathlib import Path
from urllib.parse import quote
from aiohttp import web
from ui import chrome
from wallpapers import MAX_UPLOAD

SUFFIXES = {'.jpg', '.jpeg', '.png', '.webp'}
SCAN_SECONDS = 60
MAX_FILES = 10000


def folder_path(root, name):
    if not isinstance(name, str) or len(name) > 2048 or '\\' in name or '\x00' in name:
        raise ValueError('Invalid media folder')
    parts = name.split('/') if name else []
    if any(part in ('', '.', '..') for part in parts):
        raise ValueError('Invalid media folder')
    if root.is_symlink():
        raise ValueError("Media root must not be a symbolic link")
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('Symbolic links are not supported')
    return path


def scan_files(root, name, recursive):
    folder = folder_path(root, name)
    if not folder.is_dir() or root.is_symlink():
        raise OSError('Media folder unavailable')
    result = {}
    def error(exc):
        raise exc
    for base, dirs, files in os.walk(folder, followlinks=False, onerror=error):
        dirs[:] = sorted(d for d in dirs if not (Path(base)/d).is_symlink()) if recursive else []
        for filename in sorted(files):
            p = Path(base)/filename
            if p.suffix.lower() not in SUFFIXES or p.is_symlink():
                continue
            st = p.stat(follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                continue
            result[p.relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns, st.st_ino)
            if len(result) > MAX_FILES:
                raise ValueError('Folder exceeds 10,000 images; subscribe to smaller folders')
    return result


def read_image(root, name, expected):
    # Open every component relative to a directory descriptor, refusing symlinks.
    parts = name.split('/')
    folder_path(root, name)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd); fd = child
        image_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(image_fd, 'rb') as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or (st.st_size, st.st_mtime_ns, st.st_ino) != tuple(expected):
                raise ValueError('File changed during scan')
            if st.st_size > MAX_UPLOAD:
                raise ValueError('Image exceeds 20 MiB')
            raw = f.read(MAX_UPLOAD+1)
            st = os.fstat(f.fileno())
            if len(raw) > MAX_UPLOAD or (st.st_size, st.st_mtime_ns, st.st_ino) != tuple(expected):
                raise ValueError('File changed during scan')
            return raw
    finally:
        os.close(fd)


def install(app, data, csrf, version, import_image, root=Path('/media'), prune=None):
    root = Path(root)
    path = data/'media-folders.json'
    state = json.loads(path.read_text()) if path.exists() else {}
    lock = asyncio.Lock()
    wake = asyncio.Event()
    task = None
    esc = lambda x: html.escape(str(x), quote=True)
    def save():
        tmp = path.with_suffix('.tmp'); tmp.write_text(json.dumps(state)); os.replace(tmp,path)
    def folders():
        return {key: ('/media/'+v['folder'] + (' (including subfolders)' if v['recursive'] else '')) for key,v in state.items()}
    def available(key):
        return list(dict.fromkeys(v['id'] for v in state.get(key,{}).get('files',{}).values() if (data/'wallpapers'/v['id']/'meta.json').is_file()))
    async def scan(key):
        cfg = state.get(key)
        if cfg is None: return
        try:
            files = await asyncio.to_thread(scan_files, root,cfg['folder'],cfg['recursive'])
        except (OSError, ValueError) as exc:
            cfg['status'] = f'Scan unavailable: {exc.__class__.__name__}; previous images retained'; save(); return
        old = cfg.get('files',{})
        updated = {}
        failures = 0
        errors = []
        for name, signature in files.items():
            entry = old.get(name)
            if entry and entry['signature']==list(signature) and (data/'wallpapers'/entry['id']/'meta.json').is_file():
                updated[name]=entry; continue
            try:
                raw = await asyncio.to_thread(read_image,root,name,signature)
                meta,_ = await import_image(raw,Path(name).name,'media','Home Assistant Media','')
                updated[name] = {'id':meta['id'],'signature':list(signature)}
            except (ValueError,OSError) as exc:
                failures+=1
                reason = str(exc) if isinstance(exc, ValueError) else (exc.strerror or type(exc).__name__)
                if len(errors) < 100: errors.append({"file":name,"reason":reason[:400]})
                logging.warning("Media import skipped %s: %s", name, reason)
                if entry and (data/'wallpapers'/entry['id']/'meta.json').is_file(): updated[name]=entry
            await asyncio.sleep(0)
        cfg['files']=updated; cfg['errors']=errors; cfg['status']=f'{len(updated)} files indexed · {failures} skipped'; cfg['last_scan']=time.time(); save()
    async def scheduler():
        while True:
            wake.clear()
            async with lock:
                for key in list(state):
                    try: await scan(key)
                    except Exception:
                        logging.exception('Media scan failed')
                if prune: await prune()
            try: await asyncio.wait_for(wake.wait(),SCAN_SECONDS)
            except asyncio.TimeoutError: pass
    async def startup(app):
        nonlocal task
        task=asyncio.create_task(scheduler())
    async def cleanup(app):
        if task:
            task.cancel(); await asyncio.gather(task,return_exceptions=True)
    async def page(request):
        name=request.query.get('folder','')
        try:
            current=folder_path(root,name)
            children=await asyncio.to_thread(lambda: sorted(p.name for p in current.iterdir() if not p.is_symlink() and p.is_dir()))
            mounted=not root.is_symlink()
        except (ValueError,OSError): children=[]; mounted=False
        links=''.join(f'<li><a href="./media?folder={quote((name+"/" if name else "")+child,safe="")}">{esc(child)}/</a></li>' for child in children)
        parent=f'<a href="./media?folder={quote(name.rpartition("/")[0],safe="")}">Parent folder</a>' if name else ''
        form=f'<form method="post" action="./media/add"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="folder" value="{esc(name)}"><label><input type="checkbox" name="recursive"> Include subfolders</label> <button>Subscribe to this folder</button></form>' if mounted else '<p>Media storage unavailable. Check the Home Assistant media mount.</p>'
        cards=[]
        for key,label in folders().items():
            c=state[key]; ids=available(key)
            last=time.strftime('%d %b %Y, %H:%M UTC', time.gmtime(c['last_scan'])) if c.get('last_scan') else 'Never'
            errors = c.get('errors', [])
            details = ('<details open><summary>Skipped files (first 100)</summary><ul>' + ''.join(f'<li><strong>{esc(e["file"])}</strong>: {esc(e["reason"])}</li>' for e in errors) + '</ul></details>') if errors else ''
            cards.append(f'<section><h3>{esc(label)}</h3><p>{len(ids)} unique images · {esc(c.get("status","Waiting for scan"))} · Last completed scan: {last}</p>{details}<div class="media-actions"><a href="./media?view={key}">View images</a><form method="post" action="./media/{key}/refresh"><input type="hidden" name="csrf" value="{csrf}"><button>Scan now</button></form><form method="post" action="./media/{key}/delete"><input type="hidden" name="csrf" value="{csrf}"><button class="danger-action">Remove subscription</button></form></div></section>')
        if 'view' in request.query:
            key=request.query['view']
            if key not in state: raise web.HTTPNotFound()
            ids=available(key)
            content=f'<section><a href="./media">Back to Media</a><h2>{esc(folders()[key])}</h2><div class="wallpaper-grid">'+''.join(f'<a href="./wallpapers/{i}/p4.jpg"><img loading="lazy" src="./wallpapers/{i}/thumb.jpg" alt="Wallpaper"></a>' for i in ids)+'</div></section>'
        else:
            content=f'<section><h2>Home Assistant Media</h2><p>Subscribe to existing media folders, then select them in Galleries. Originals are never modified or deleted. Scans run approximately every minute; cached originals and processed copies count towards wallpaper storage. Deleting a file from the original folder removes it from subscriptions after a successful scan.</p><h3>{esc("/media/"+name)}</h3>{parent}<ul>{links}</ul>{form}</section><h2>Subscribed folders</h2>'+(''.join(cards) or '<p>No folder subscriptions yet.</p>')
        return web.Response(content_type='text/html',text=f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="./style.css?v={version}"><title>Media · Tactula Companion</title><body><main>{chrome(version,"media")}<article>{content}</article></div></main></body></html>')
    async def edit(request):
        form=await request.post()
        if not secrets.compare_digest(str(form.get('csrf','')),csrf): raise web.HTTPForbidden()
        key=request.match_info.get('id'); action=request.match_info.get('action','add')
        async with lock:
            if action=='add':
                name=str(form.get('folder',''))
                try:
                    if not folder_path(root,name).is_dir() or root.is_symlink(): raise ValueError()
                except (ValueError,OSError): raise web.HTTPBadRequest(text='Invalid or unavailable folder')
                recursive='recursive' in form
                if not any(v['folder']==name and v['recursive']==recursive for v in state.values()):
                    state[secrets.token_hex(16)]={'folder':name,'recursive':recursive,'files':{},'status':'Waiting for scan'}
            elif key not in state: raise web.HTTPNotFound()
            elif action=='delete': del state[key]
            save(); wake.set()
        raise web.HTTPSeeOther(location='../media' if action=='add' else '../../media')
    app.add_routes([web.get('/media',page),web.post('/media/add',edit),web.post(r'/media/{id:[0-9a-f]{32}}/{action:refresh|delete}',edit)])
    app.on_startup.append(startup); app.on_cleanup.append(cleanup)
    return folders,available
