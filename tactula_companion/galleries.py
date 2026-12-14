"""Gallery membership and device assignments; originals remain in wallpaper library."""
import html
import json
import os
import re
import secrets
from pathlib import Path
from ui import chrome
from aiohttp import web
from sources import LABELS

USAGES = {1: "Dashboard wallpaper only", 2: "Photo frame only", 3: "Both (shared gallery)"}


def install(app, data, csrf, version, devices, available_sources=lambda s: [], media_folders=lambda: {}, media_images=lambda s: [], asset_alias=lambda d: d):
    path = data / 'galleries.json'
    state = json.loads(path.read_text()) if path.exists() else {'galleries': {}}
    root = data / 'wallpapers'
    esc = lambda v: html.escape(str(v), quote=True)

    def library():
        result = {}
        for p in root.iterdir():
            if re.fullmatch(r'[0-9a-f]{32}', p.name) and (p/'meta.json').is_file():
                result[p.name] = json.loads((p/'meta.json').read_text())
        return result

    def save():
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state))
        os.replace(tmp, path)

    def membership(g, lib):
        manual = list(dict.fromkeys(i for i in g['images'] if i in lib))
        remote = {}
        for source in g.get('sources', []):
            for i in available_sources(source):
                if i in lib:
                    remote.setdefault(i, []).append(LABELS.get(source, source))
        for folder in g.get("media_folders", []):
            label = media_folders().get(folder)
            if label:
                for i in media_images(folder):
                    if i in lib: remote.setdefault(i, []).append(label)
        return manual, remote

    def has_device(gallery, device_id):
        return device_id in gallery['devices'] or asset_alias(device_id) in gallery['devices']

    def assigned(device_id):
        if not any(d['id'] == device_id for d in devices()):
            return {}
        lib = library()
        result = {}
        for g in state['galleries'].values():
            if g['all_devices'] or has_device(g, device_id):
                manual, remote = membership(g, lib)
                usage = g.get("usage", 3)
                for ident in manual + list(remote):
                    result[ident] = result.get(ident, 0) | usage
        return result

    async def page(request):
        lib = library(); devs = devices(); gid = request.query.get('gallery', '')
        g = state['galleries'].get(gid)
        summaries = []
        for key, v in state['galleries'].items():
            manual, remote = membership(v, lib)
            uploaded = sum(not lib[i].get('source') for i in manual)
            media_ids = {i for folder in v.get('media_folders',[]) for i in media_images(folder) if i in lib}
            remote_ids = {i for source in v.get('sources',[]) for i in available_sources(source) if i in lib}
            media_ids.update(i for i in manual if lib[i].get('source') == 'media')
            remote_ids.update(i for i in manual if lib[i].get('source') and lib[i].get('source') != 'media')
            remote_count = len(remote_ids)
            count = len(set(manual) | set(remote))
            devices_count = sum(v['all_devices'] or has_device(v, d['id']) for d in devs)
            sources_count = len(set(v.get('sources', [])))
            media_count = len(set(v.get("media_folders", [])) & media_folders().keys())
            summaries.append(f'<a class="gallery-summary" href="./galleries?gallery={key}"><strong>{esc(v["name"])} · {esc(USAGES.get(v.get("usage", 3), USAGES[3]))}</strong><span>{count} unique images · {uploaded} uploaded · {remote_count} remote · {sources_count} sources · {len(media_ids)} media images · {media_count} media subscriptions · {devices_count} assigned {"device" if devices_count == 1 else "devices"}{" (all)" if v["all_devices"] else ""}</span></a>')
        links = ''.join(summaries)
        editor = ''
        if g is not None:
            checks = ''.join(f'<label class="gallery-device"><input type="checkbox" name="devices" value="{esc(d["id"])}" {"checked" if has_device(g, d["id"]) else ""}> {esc(d["name"])} · {esc(d["model"])} · {esc(d["id"])} · {d["width"]} × {d["height"]}</label>' for d in devs)
            manual, remote = membership(g, lib)
            previews = ''.join(f'<div class="gallery-choice remote-preview"><a href="./wallpapers/{i}/p4.jpg"><img loading="lazy" src="./wallpapers/{i}/thumb.jpg" alt="{esc(lib[i]["name"])}"></a><strong>{esc(lib[i]["name"])}</strong><small>{esc(" · ".join(dict.fromkeys(labels)))}</small></div>' for i,labels in remote.items())
            images = ''.join(f'<label class="gallery-choice"><img loading="lazy" src="./wallpapers/{i}/thumb.jpg" alt=""><span><input type="checkbox" name="images" value="{i}" {"checked" if i in g["images"] else ""}><span class="gallery-filename" title="{esc(m["name"])}">{esc(m["name"])}</span></span></label>' for i,m in sorted(lib.items(), key=lambda pair:pair[1]['name'].casefold()))
            source_checks = ''.join(f'<label class="gallery-device"><input type="checkbox" name="sources" value="{key}" {"checked" if key in g.get("sources",[]) else ""}> {esc(label)} · {len(set(available_sources(key)) & lib.keys())} cached</label>' for key,label in LABELS.items())
            media_checks = ''.join(f'<label class="gallery-device"><input type="checkbox" name="media_folders" value="{key}" {"checked" if key in g.get("media_folders",[]) else ""}> {esc(label)} · {len(set(media_images(key)) & lib.keys())} cached</label>' for key,label in media_folders().items()) or '<p>No media sources subscribed. <a href="./media">Browse Home Assistant Media</a> or <a href="./sources#immich">Immich</a>.</p>'
            usage_options = ''.join(f'<option value="{key}" {"selected" if key == g.get("usage", 3) else ""}>{esc(label)}</option>' for key,label in USAGES.items())
            editor = f'''<section class="gallery-editor"><form method="post" action="./galleries/{gid}/save"><div class="gallery-editor-bar"><div><h2>Edit gallery</h2><p>{esc(g["name"])}</p></div><button type="submit">Save gallery</button></div><div class="gallery-workspace"><aside class="gallery-settings"><h3>Gallery settings</h3><input type="hidden" name="csrf" value="{csrf}"><label class="gallery-name-field">Name <input type="text" name="name" maxlength="100" required value="{esc(g['name'])}"></label><label>Gallery usage <select name="usage">{usage_options}</select></label><p>Separate usage requires updated firmware and microSD storage. Select Both for older firmware or internal storage.</p><details open><summary>Devices</summary><label class="gallery-device"><input type="checkbox" name="all_devices" {"checked" if g['all_devices'] else ""}> All current and future paired devices</label><p>Or select specific devices below. No selection means private/unassigned.</p>{checks or '<p>No paired devices.</p>'}</details><details><summary>Remote sources</summary>{source_checks}</details><details><summary>Home Assistant media sources</summary>{media_checks}</details></aside><div class="gallery-image-pane"><h3>Manually selected images</h3><p>Remote and media subscriptions are included automatically; no need to select their images individually.</p><div class="gallery-picker-tools"><label>Search images <input type="search" id="gallery-search" placeholder="Search by filename"></label><label class="gallery-filter"><input type="checkbox" id="gallery-selected"> Selected only</label><div class="actions"><button type="button" id="gallery-all">Select all</button><button type="button" id="gallery-none" class="secondary-action">Clear selection</button></div><p id="gallery-count" role="status" aria-live="polite"></p></div><div class="gallery-choices" id="gallery-image-grid">{images or '<p>Upload wallpapers first.</p>'}</div><div class="gallery-pagination" id="gallery-pagination" hidden><button type="button" id="gallery-prev" class="secondary-action">Previous</button><span id="gallery-page" aria-live="polite"></span><button type="button" id="gallery-next" class="secondary-action">Next</button></div><p id="gallery-empty" hidden>No matching images.</p></div></div></form><details class="gallery-subscriptions"><summary>Subscribed source and media images ({len(remote)})</summary><p>Preview of saved source and media subscriptions. Save changes to update this collection.</p><div class="gallery-choices">{previews or '<p>No cached images in subscribed sources or media folders yet.</p>'}</div></details><form method="post" action="./galleries/{gid}/delete" id="gallery-delete"><input type="hidden" name="csrf" value="{csrf}"><button class="danger-action">Delete gallery</button></form><p>Deleting a gallery does not delete its images.</p></section>'''
        body = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Galleries · Tactula Companion</title><link rel="stylesheet" href="./style.css?v={version}"><body><main>{chrome(version, 'galleries')}<article><section class="gallery-directory"><h2>Wallpaper galleries</h2><p>Reuse library images across galleries without duplicating files. Devices can use multiple galleries.</p><form class="gallery-create" method="post" action="./galleries/create"><input type="hidden" name="csrf" value="{csrf}"><label class="gallery-name-field">New gallery <input type="text" name="name" required maxlength="100" placeholder="Bedroom"></label> <button>Create gallery</button></form><div class="gallery-summary-list">{links or '<p>No galleries yet.</p>'}</div></section>{editor}</article></div></main><script src="./galleries.js?v={version}" defer></script></body></html>'''
        return web.Response(text=body, content_type='text/html')

    async def edit(request):
        # This form may contain many image IDs; bounded separately from other routes.
        request._client_max_size = 1024*1024
        form = await request.post()
        if not secrets.compare_digest(str(form.get('csrf','')),csrf):
            raise web.HTTPForbidden()
        action = request.match_info.get('action','create')
        gid = request.match_info.get('id')
        if action == 'delete':
            if gid not in state['galleries']: raise web.HTTPNotFound()
            del state['galleries'][gid]; save()
            raise web.HTTPSeeOther(location='../../galleries')
        name = str(form.get('name','')).strip()
        if not 1 <= len(name) <= 100: raise web.HTTPBadRequest(text='Invalid gallery name')
        if action == 'create':
            gid = secrets.token_hex(16)
            state['galleries'][gid] = dict(name=name, images=[], devices=[], all_devices=False, usage=3)
        elif action == 'save':
            if gid not in state['galleries']: raise web.HTTPNotFound()
            try: usage = int(form.get('usage', '3'))
            except ValueError: raise web.HTTPBadRequest(text='Invalid gallery usage')
            if usage not in USAGES: raise web.HTTPBadRequest(text='Invalid gallery usage')
            lib = library(); registered = {d['id'] for d in devices()}
            # Accept an already-open editor submitted during identity migration.
            aliases = {asset_alias(d): d for d in registered}
            state['galleries'][gid] = dict(name=name, usage=usage, images=list(dict.fromkeys(i for i in form.getall('images',[]) if i in lib)), devices=list(dict.fromkeys(aliases.get(i, i) for i in form.getall('devices',[]) if i in registered or i in aliases)), all_devices='all_devices' in form, sources=[s for s in form.getall('sources',[]) if s in LABELS], media_folders=[s for s in form.getall("media_folders",[]) if s in media_folders()])
        else: raise web.HTTPNotFound()
        save()
        raise web.HTTPSeeOther(location=('../galleries' if action=='create' else '../../galleries')+'?gallery='+gid)

    async def script(request):
        return web.Response(text=Path(__file__).with_name('galleries.js').read_text(), content_type='application/javascript')

    async def manifest(request):
        # Ingress-only preview of provider membership, not a device delivery endpoint.
        device_id = request.match_info['id']
        if not any(d['id']==device_id for d in devices()): raise web.HTTPNotFound()
        return web.json_response({'device_id':device_id,'images':list(assigned(device_id)), 'usage':assigned(device_id)})

    app.add_routes([web.get('/galleries',page),web.get('/galleries.js',script),web.post('/galleries/create',edit),web.post(r'/galleries/{id:[0-9a-f]{32}}/{action:save|delete}',edit),web.get('/api/v1/galleries/devices/{id}',manifest)])

    return assigned
