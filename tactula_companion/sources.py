"""Local remote wallpaper imports, using fixed upstreams from Firmware-Website."""
import asyncio
import datetime as dt
import html
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit, quote
from ui import chrome
import extra_sources
from aiohttp import ClientSession, ClientTimeout, web

LABELS = {'spotlight_gb':'Microsoft Spotlight (UK)', 'spotlight_us':'Microsoft Spotlight (US)', 'bing':'Bing Image of the Day', 'nasa':'NASA Astronomy Picture of the Day', 'nasa_library':'NASA Image and Video Library', 'epic':'NASA EPIC — Earth', 'noaa':'NOAA GOES Satellite', 'sdo':'Solar Dynamics Observatory', 'modis':'NASA MODIS — Earth', 'smithsonian':'Smithsonian Open Access'}

LABELS.update(extra_sources.LABELS)

DEFAULT_FETCH_LIMIT = 8 * 1024 * 1024
NASA_IMAGE_LIMIT = 32 * 1024 * 1024

def image_fetch_limit(source):
    return NASA_IMAGE_LIMIT if source in {"nasa_iotd", "nasa", "earth", "nasa_library"} else DEFAULT_FETCH_LIMIT

class UpstreamError(ValueError):
    def __init__(self, status, retry_after=None):
        super().__init__(f'Upstream HTTP {status}')
        self.status=status
        self.retry_after=retry_after

async def fetch(session, url, hosts, *, params=None, headers=None, limit=DEFAULT_FETCH_LIMIT):
    u=urlsplit(url)
    if u.scheme!='https' or u.netloc not in hosts or u.username or u.password:
        raise ValueError('Untrusted upstream URL')
    async with session.get(url, params=params, headers=headers, allow_redirects=False) as r:
        if r.status!=200:
            raise UpstreamError(r.status, r.headers.get('Retry-After'))
        out=bytearray()
        async for chunk in r.content.iter_chunked(65536):
            out.extend(chunk)
            if len(out)>limit: raise ValueError(f'Upstream response exceeds {limit // (1024*1024)} MiB size limit')
        return bytes(out)

async def candidates(session, source, smithsonian_key='', github_token=''):
    async def js(url, params=None, headers=None):
        return json.loads(await fetch(session,url,{urlsplit(url).netloc},params=params,headers=headers))
    today=dt.datetime.now(dt.timezone.utc).date()
    yesterday=str(today-dt.timedelta(days=1))
    if source in extra_sources.LABELS:
        async for candidate in extra_sources.candidates(session, source, fetch): yield candidate
    elif source.startswith('spotlight_'):
        region=source[-2:].upper(); locale='en-'+region
        doc=await js('https://fd.api.iris.microsoft.com/v4/api/selection',dict(placement='88000820',bcnt=4,country=region,locale=locale,fmt='json'))
        for item in doc['batchrsp']['items'][:4]:
            ad=json.loads(item['item'])['ad']
            for field in ('landscapeImage','portraitImage'):
                url=ad.get(field,{}).get('asset')
                if url: yield url,url,'Microsoft Spotlight','Microsoft Spotlight / image creator',{'res.public.onecdn.static.microsoft'}
    elif source=='bing':
        doc=await js('https://api.github.com/repos/WaWhatt/fixed-url-daily-image/git/trees/main?recursive=1',headers={'Authorization':'Bearer '+github_token} if github_token else None)
        if doc.get('truncated'): raise ValueError('Incomplete Bing archive listing')
        seen=set()
        for entry in sorted(doc['tree'],key=lambda e:e.get('path',''),reverse=True):
            path=entry.get('path',''); sha=entry.get('sha','')
            if entry.get('type')!='blob' or not re.fullmatch(r'iotd/\d{4}-\d{2}-\d{2}\.jpg',path) or not re.fullmatch('[0-9a-f]{40}',sha) or sha in seen: continue
            seen.add(sha)
            yield sha,'https://raw.githubusercontent.com/WaWhatt/fixed-url-daily-image/main/'+path,'Bing — '+path[5:-4],'Bing / image creator',{'raw.githubusercontent.com'}
            if len(seen)>=20: break
    elif source=='nasa':
        doc=await js('https://science.nasa.gov/wp-json/wp/v2/apod-basic',{'per_page':25})
        for e in ([doc] if isinstance(doc,dict) else doc):
            if e.get('media_type')=='image' and e.get('hdurl') and re.fullmatch(r'\d{4}-\d{2}-\d{2}',e.get('date','')):
                yield e['date'],e['hdurl'],e.get('title','NASA APOD'),e.get('credit') or e.get('copyright') or 'NASA APOD',{'assets.science.nasa.gov','science.nasa.gov'}
    elif source=='nasa_library':
        doc=await js('https://images-api.nasa.gov/search',{'q':'earth from space','media_type':'image','page_size':50})
        for e in doc['collection']['items']:
            d=e['data'][0]; url=next((l['href'] for l in e.get('links',[]) if l.get('render')=='image'),None)
            if url: yield d['nasa_id'],url,d.get('title','NASA Earth image'),'NASA Image and Video Library — check individual usage rights',{'images-assets.nasa.gov'}
    elif source=='epic':
        base='https://epic.gsfc.nasa.gov'; dates=await js(base+'/api/natural/available')
        for day in sorted((x.get('date','') if isinstance(x,dict) else x for x in dates),reverse=True)[:4]:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day): continue
            for e in await js(base+'/api/natural/date/'+day):
                ident=e.get('image','')
                if re.fullmatch('[A-Za-z0-9_-]+',ident): yield ident,base+'/archive/natural/'+day.replace('-','/')+'/thumbs/'+ident+'.jpg','Earth from DSCOVR — '+day,'NASA / DSCOVR EPIC',{'epic.gsfc.nasa.gov'}
    elif source=='noaa':
        yield None,'https://cdn.star.nesdis.noaa.gov/GOES19/ABI/FD/GEOCOLOR/1808x1808.jpg','GOES East GeoColor — '+str(today),'NOAA NESDIS / STAR',{'cdn.star.nesdis.noaa.gov'}
    elif source=='sdo':
        from urllib.parse import urlencode
        url='https://api.helioviewer.org/v2/takeScreenshot/?'+urlencode(dict(date=yesterday+'T12:00:00Z',imageScale='3.2',layers='[SDO,AIA,AIA,171,1,100]',x0=0,y0=0,width=768,height=768,display='true',watermark='true'))
        yield yesterday,url,'Sun in 171Å — '+yesterday,'NASA SDO / AIA via Helioviewer',{'api.helioviewer.org'}
    elif source=='modis':
        from urllib.parse import urlencode
        for n in range(1,5):
            day=str(today-dt.timedelta(days=n)); url='https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi?'+urlencode(dict(SERVICE='WMS',VERSION='1.1.1',REQUEST='GetMap',LAYERS='MODIS_Terra_CorrectedReflectance_TrueColor',FORMAT='image/jpeg',TRANSPARENT='FALSE',SRS='EPSG:4326',BBOX='-180,-90,180,90',WIDTH=960,HEIGHT=480,TIME=day))
            yield day,url,'MODIS Terra True Color — '+day,'NASA EOSDIS / GIBS / MODIS',{'gibs.earthdata.nasa.gov'}
    elif source=='smithsonian':
        if not smithsonian_key: raise ValueError('Set Smithsonian API key in Home Assistant Configuration')
        base='https://api.si.edu/openaccess/api/v1.0/'
        doc=await js(base+'search',dict(api_key=smithsonian_key,q='landscape AND online_media_type:"Images" AND media_usage:"CC0"',start=0,rows=50))
        for e in doc['response']['rows'][:16]:
            ident=e.get('id','')
            if not ident: continue
            media=e.get('content',{}).get('descriptiveNonRepeating',{}).get('online_media',{}).get('media',[])
            if not media:
                e=(await js(base+'content/'+quote(ident,safe=''),dict(api_key=smithsonian_key)))['response']; media=e.get('content',{}).get('descriptiveNonRepeating',{}).get('online_media',{}).get('media',[])
            for a in media:
                url=a.get('thumbnail') or a.get('content') or ''; host=urlsplit(url).netloc
                if a.get('usage',{}).get('access','').upper()=='CC0' and (host=='si.edu' or host.endswith('.si.edu')):
                    yield ident,url,e.get('title','Smithsonian Open Access'),'Smithsonian Institution · CC0',{host}; break


def install(app,data,csrf,version,import_image,smithsonian_key='',github_token=''):
    path=data/'sources.json'; state=json.loads(path.read_text()) if path.exists() else {}
    active=set(); task=None; running=set()
    def save():
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(state)); os.replace(tmp,path)
    def cfg(s): return state.setdefault(s,dict(enabled=False,hours=24,images={},last_attempt=0,last_success=0,status='Not refreshed'))
    def available(source):
        return list(dict.fromkeys(i for i in cfg(source)['images'].values() if re.fullmatch(r'[0-9a-f]{32}',i) and (data/'wallpapers'/i/'meta.json').is_file()))
    def next_allowed(source):
        now=time.time(); c=cfg(source)
        deadline=c['last_attempt']+(21600 if source.startswith('spotlight') else 3600)
        if source.startswith('spotlight'):
            history=sorted(t for t in state.get('_spotlight_history',[]) if t>now-86400)
            if history: deadline=max(deadline,history[-1]+3600)
            if len(history)>=8: deadline=max(deadline,history[-8]+86400)
        return max(deadline,c.get("retry_until",0))
    def allowed(source): return time.time() >= next_allowed(source)
    def busy(source):
        return source in running or (source.startswith('spotlight') and any(x.startswith('spotlight') for x in running))
    def retry_label(source):
        import math
        minutes=max(1,math.ceil((next_allowed(source)-time.time())/60))
        hours,mins=divmod(minutes,60)
        return (f'{hours}h ' if hours else '')+f'{mins}m'
    def backoff(source, exc):
        if not isinstance(exc, UpstreamError) or exc.status not in (429,503,403): return False
        if exc.status==403 and source!='artic': return False
        delay=86400 if source=='artic' else 3600
        if exc.retry_after:
            try: delay=max(delay,int(exc.retry_after))
            except ValueError:
                from email.utils import parsedate_to_datetime
                try: delay=max(delay,parsedate_to_datetime(exc.retry_after).timestamp()-time.time())
                except (ValueError,TypeError,OverflowError): pass
        cfg(source)['retry_until']=time.time()+delay
        return True
    async def refresh(source):
        c=cfg(source); running.add(source)
        if source.startswith('spotlight'):
            state['_spotlight_history']=[t for t in state.get('_spotlight_history',[]) if t>time.time()-86400]+[time.time()]
        c['last_attempt']=time.time(); c['status']='Refreshing'; save()
        count=0; failures=0; attempts=0
        try:
            async with ClientSession(timeout=ClientTimeout(total=20),headers={'User-Agent':f'Tactula-Companion/{version} (https://github.com/MrSleeps/tactula)'}) as session:
                async for key,url,title,credit,hosts in candidates(session,source,smithsonian_key,github_token):
                    if key and key in c['images'] and (data/'wallpapers'/c['images'][key]/'meta.json').is_file(): continue
                    attempts+=1
                    try:
                        raw=await fetch(session,url,hosts,limit=image_fetch_limit(source))
                        import hashlib
                        key=key or hashlib.sha256(raw).hexdigest()
                        meta,duplicate=await import_image(raw,str(title)[:200],source,str(credit)[:500],url)
                        c['images'][key]=meta['id']; count+=not duplicate; save()
                    except (ValueError,OSError,asyncio.TimeoutError) as exc:
                        failures+=1; c['status']=str(exc)[:150]
                        if backoff(source,exc): break
                    except Exception:
                        failures+=1; c['status']='Image download failed'
                    if source=='artic':
                        await asyncio.sleep(1)
                        if failures and ('HTTP 403' in c['status'] or 'HTTP 429' in c['status']):
                            c['last_attempt']=time.time()+23*3600; break
                    if attempts>=8: break
            if available(source) and failures<attempts or available(source) and not attempts:
                c['last_success']=time.time()
            c['status']=f'{count} new, {failures} failed' + (f' — {c["status"]}' if failures else '')
        except ValueError as exc:
            backoff(source,exc); c['status']=str(exc)[:180]
        except Exception: c['status']='Source request or response failed (check upstream availability)'
        finally:
            for name in LABELS:
                c2=cfg(name); c2['images']={k:i for k,i in c2['images'].items() if (data/'wallpapers'/i/'meta.json').is_file()}
            running.discard(source); save()
    async def scheduler():
        while True:
            for s in LABELS:
                c=cfg(s)
                if c['enabled'] and s not in running and not (s.startswith('spotlight') and any(x.startswith('spotlight') for x in running)) and allowed(s) and time.time()-c['last_attempt']>=c['hours']*3600:
                    await refresh(s)
            await asyncio.sleep(30)
    async def startup(app):
        nonlocal task
        task=asyncio.create_task(scheduler())
    async def cleanup(app):
        if task: task.cancel()
        for t in active: t.cancel()
        await asyncio.gather(*([task] if task else []),*active,return_exceptions=True)
    async def preview(request):
        source=request.query.get('view','')
        if source not in LABELS: raise web.HTTPNotFound()
        esc=lambda x:html.escape(str(x),quote=True)
        ids=available(source); cards=[]
        for ident in reversed(ids):
            try: meta=json.loads((data/'wallpapers'/ident/'meta.json').read_text())
            except (OSError,ValueError): continue
            name=esc(meta.get('name','Wallpaper')); credit=esc(meta.get('credit',''))
            cards.append(f'<div class="wallpaper-card"><a href="./wallpapers/{ident}/p4.jpg" target="_blank" rel="noopener"><img loading="lazy" src="./wallpapers/{ident}/thumb.jpg" alt="{name}"></a><div class="wallpaper-info"><strong>{name}</strong><p>{credit}</p></div></div>')
        return web.Response(content_type='text/html',text=f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="./style.css?v={version}"><title>{esc(LABELS[source])} · Tactula Companion</title><body><main>{chrome(version,"sources")}<article><section><a href="./sources#{source}">Back to sources</a><h2>{esc(LABELS[source])}</h2><p>{len(cards)} cached images. Click an image to view the optimised wallpaper.</p><div class="wallpaper-grid">{"".join(cards) or "<p>No images downloaded yet.</p>"}</div></section></article></div></main></body></html>')
    async def page(request):
        if 'view' in request.query: return await preview(request)
        esc=lambda x:html.escape(str(x),quote=True)
        cards=['<section class="source-card" id="immich"><h3>Immich</h3><p>Use photos from albums, people, tags and favourites through your Home Assistant Immich integration.</p><div class="actions"><a class="source-preview-link" href="./immich">Manage Immich subscriptions</a></div></section>']
        for s,label in LABELS.items():
            c=cfg(s); status=c['status']; last=dt.datetime.fromtimestamp(c['last_success'],dt.timezone.utc).strftime('%d %b %Y, %H:%M UTC') if c['last_success'] else 'Never'
            blocked=busy(s) or not allowed(s)
            wait='Refresh in progress' if busy(s) else ('Next manual refresh in '+retry_label(s) if not allowed(s) else 'Ready to refresh')
            cards.append(f'<section class="source-card" id="{s}" data-source="{s}"><h3>{esc(label)}</h3><p class="source-status">{len(available(s))} cached images · {esc(status)} · Last success: {esc(last)}</p><form method="post" action="./sources/{s}"><input type="hidden" name="csrf" value="{csrf}"><div class="source-fields"><label><input type="checkbox" name="enabled" {"checked" if c["enabled"] else ""}> Automatic refresh</label><label>Refresh interval (hours) <input type="number" name="hours" min="{6 if s.startswith("spotlight") else 1}" max="168" value="{c["hours"]}"></label></div><div class="actions"><button name="action" value="save">Save</button><button name="action" value="refresh" {"disabled" if blocked else ""}>Refresh now</button></div><p class="hint source-wait">{esc(wait)}</p></form><a class="source-preview-link" href="./sources?view={s}">View downloaded images ({len(available(s))})</a></section>')
        notice_source=request.query.get('limited','')
        notice=''
        if notice_source in LABELS:
            message='Refresh already in progress' if busy(notice_source) else ('Next manual refresh in '+retry_label(notice_source) if not allowed(notice_source) else 'Ready to refresh again')
            notice=f'<section role="status"><strong>{esc(LABELS[notice_source])}</strong><p>{esc(message)}. Your cached pictures are unchanged.</p></section>'
        return web.Response(content_type='text/html',text=f'<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="./style.css?v={version}"><title>Sources · Tactula Companion</title><body><main>{chrome(version, "sources")}<article><h2>Wallpaper sources</h2><p>Imports appear in the wallpaper library. Subscribe to sources in Galleries or select individual images. Refresh status updates automatically. API keys are configured in Home Assistant.</p>{notice}{"".join(cards)}</article></div></main><script src="./sources.js?v={version}" defer></script></body></html>')
    async def status(request):
        return web.json_response({s:dict(count=len(available(s)), status=cfg(s)['status'], last=dt.datetime.fromtimestamp(cfg(s)['last_success'],dt.timezone.utc).strftime('%d %b %Y, %H:%M UTC') if cfg(s)['last_success'] else 'Never', blocked=busy(s) or not allowed(s), wait='Refresh in progress' if busy(s) else ('Next manual refresh in '+retry_label(s) if not allowed(s) else 'Ready to refresh')) for s in LABELS})
    async def script(request):
        from pathlib import Path
        return web.FileResponse(Path(__file__).with_name('sources.js'))
    async def edit(request):
        s=request.match_info['source']; form=await request.post()
        if not secrets.compare_digest(str(form.get('csrf','')),csrf): raise web.HTTPForbidden()
        if s not in LABELS: raise web.HTTPNotFound()
        try: hours=int(form.get('hours','24'))
        except ValueError: raise web.HTTPBadRequest()
        if not (6 if s.startswith('spotlight') else 1)<=hours<=168: raise web.HTTPBadRequest()
        c=cfg(s); c.update(enabled='enabled' in form,hours=hours); save()
        if form.get('action')=='refresh':
            if busy(s) or not allowed(s): raise web.HTTPSeeOther(location='../sources?limited='+s)
            running.add(s); t=asyncio.create_task(refresh(s)); active.add(t); t.add_done_callback(active.discard)
        raise web.HTTPSeeOther(location='../sources')
    app.add_routes([web.get('/sources',page),web.get('/sources.js',script),web.get('/api/v1/sources/status',status),web.post('/sources/{source}',edit)])
    app.on_startup.append(startup); app.on_cleanup.insert(0,cleanup)
    return available
