"""Additional adapters based on the Firmware-Website importers."""
import asyncio
import datetime as dt
import json
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
from xml.etree import ElementTree as ET

LABELS = dict(nasa_iotd='NASA Image of the Day', earth='NASA Earth Observatory', commons='Wikimedia Commons Picture of the Day', loc='Library of Congress Photography', met='The Met Open Access Art', vam='Victoria and Albert Museum', artic='Art Institute of Chicago', rijks='Rijksmuseum', esa='ESA Earth Observation')

class Markup(HTMLParser):
    def __init__(self, text):
        super().__init__(); self.links=[]; self.images=[]; self.meta={}; self.feed(text)
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'): self.links.append(a['href'])
        if tag=='img' and a.get('src'): self.images.append(a['src'])
        if tag=='meta' and a.get('content'): self.meta[a.get('property') or a.get('name')]=a['content']
        if tag=='link' and a.get('rel')=='image_src': self.images.append(a.get('href',''))

def trusted(url, hosts=(), suffix=None):
    u=urlsplit(url)
    return u.scheme=='https' and not u.username and not u.password and (u.netloc in hosts or (suffix and (u.netloc==suffix or u.netloc.endswith('.'+suffix))))

async def candidates(session, source, fetch):
    async def raw(url, **kw): return await fetch(session,url,{urlsplit(url).netloc},**kw)
    async def js(url, params=None): return json.loads(await raw(url,params=params))
    async def markup(url): return Markup((await raw(url)).decode('utf-8','replace'))
    def item(key,url,title,credit): return str(key),url,title,credit,{urlsplit(url).netloc}
    today=dt.datetime.now(dt.timezone.utc).date()
    if source in ('nasa_iotd','esa'):
        nasa=source=='nasa_iotd'; base='https://www.nasa.gov/feeds/iotd-feed/' if nasa else 'https://www.esa.int/rss/earth-observation-programmes.rss'
        hosts={'esa.int','www.esa.int','images.esa.int','media.esa.int'}
        for e in ET.fromstring(await raw(base)).findall('./channel/item')[:20]:
            link=e.findtext('link','').strip(); title=e.findtext('title','').strip()
            if not trusted(link,hosts,suffix='nasa.gov' if nasa else None): continue
            urls=[x.get('url','') for x in e.iter() if x.tag.split('}')[-1] in ('enclosure','content','thumbnail')]
            if not nasa:
                urls+=Markup(e.findtext('description','')).images
                if not urls:
                    try:
                        m=await markup(link); urls=[m.meta.get(k,'') for k in ('og:image','twitter:image','twitter:image:src')]+m.images
                    except (ValueError,OSError): continue
            for u in urls:
                u=urljoin(link,u)
                if trusted(u,() if nasa else hosts,suffix='nasa.gov' if nasa else None):
                    yield item(link,u,title,('NASA' if nasa else 'ESA')+' · verify article image credits and reuse rights'); break
    elif source=='earth':
        base='https://science.nasa.gov/earth/earth-observatory/image-of-the-day/'; seen=set()
        for href in (await markup(base)).links:
            url=urljoin(base,href); slug=urlsplit(url).path.rstrip('/').split('/')[-1]
            if not trusted(url,{'science.nasa.gov'}) or not re.fullmatch(r'/earth/earth-observatory/[a-z0-9-]+/?',urlsplit(url).path): continue
            if re.match(r'^(contact|about|subscribe|search|rss|faq|privacy|terms|help|explorer|articles|feature-articles|collections|topics|eo-|mission-biomes|blue-marble|earth-matters|global-maps|natural-events|world-of-change|image-of-the-day|earth-observatory)(?:$|-)',slug): continue
            url='https://science.nasa.gov'+urlsplit(url).path.rstrip('/')+'/'
            if url in seen: continue
            seen.add(url)
            if len(seen)>12: break
            try: m=await markup(url)
            except (ValueError,OSError): continue
            image=m.meta.get('og:image','')
            if trusted(image,suffix='nasa.gov') and not re.search(r'(?:^|[/_-])(logo|placeholder|default|contact|icon)(?:[/_.-]|$)',urlsplit(image).path,re.I): yield item(url,image,m.meta.get('og:title',slug.replace('-',' ').title()),'NASA Earth Observatory · verify article image credits')
    elif source=='commons':
        base='https://commons.wikimedia.org/w/api.php'
        for n in range(12):
            if n: await asyncio.sleep(2)
            day=str(today-dt.timedelta(days=n)); d=await js(base,dict(action='expandtemplates',format='json',formatversion=2,prop='wikitext',text='{{Potd/'+day+'}}'))
            name=d.get('expandtemplates',{}).get('wikitext','').strip(); name=re.sub(r'^\[\[:?(File:[^\]|]+)(?:\|[^\]]*)?\]\]$',r'\1',name,flags=re.I); name=re.sub('^File:','',name,flags=re.I)
            if not re.fullmatch(r'[^{}]{1,290}\.(jpg|jpeg|png|webp)',name,re.I): continue
            await asyncio.sleep(2)
            d=await js(base,dict(action='query',format='json',redirects=1,prop='imageinfo',iiprop='url|extmetadata|mime',iiurlwidth=900,titles='File:'+name))
            pages=d.get('query',{}).get('pages',{}); page=next(iter(pages.values()),{}) if isinstance(pages,dict) else next(iter(pages),{})
            a=next(iter(page.get('imageinfo',[])),{}); meta=a.get('extmetadata',{}); get=lambda k:unescape(re.sub('<[^>]*>','',meta.get(k,{}).get('value',''))).strip()
            licence=get('LicenseShortName'); artist=get('Artist'); link=get('LicenseUrl').replace('http://creativecommons.org/','https://creativecommons.org/')
            # Only public-domain/CC0 imports until full per-image attribution is supported.
            if not re.fullmatch(r'CC0(?:\s*1\.0)?|public domain(?: mark)?|PD[- _].*|PDM',licence,re.I): continue
            if a.get('mime') not in ('image/jpeg','image/png','image/webp'): continue
            for u in (a.get('thumburl',''),a.get('url','')):
                if trusted(u,{'thumb.wikimedia.org','upload.wikimedia.org'}): yield item(day,u,name,'Wikimedia Commons · '+artist+' · '+licence+' '+link); break
    elif source=='met':
        base='https://collectionapi.metmuseum.org/public/collection/'
        d=await js(base+'v1.1/search',dict(q='landscape',hasImages='true',isHighlight='true',limit=100,offset=0))
        for ident in (d.get('objectIDs') or [])[:16]:
            if not isinstance(ident,int) or ident<=0: continue
            try: a=await js(base+'v1/objects/'+str(ident))
            except (ValueError,OSError): continue
            u=a.get('primaryImageSmall','')
            if a.get('isPublicDomain') is True and trusted(u,{'images.metmuseum.org'}): yield item(ident,u,a.get('title','Artwork'),'The Met · '+a.get('artistDisplayName','')+' · CC0')
    elif source=='vam':
        d=await js('https://api.vam.ac.uk/v2/objects/search',dict(q='landscape',images_exist=1,page_size=30,page=1))
        for a in d.get('records',[]):
            ident=a.get('systemNumber',''); image=a.get('_primaryImageId') or ''
            if re.fullmatch(r'O\d+',ident) and re.fullmatch('[A-Za-z0-9]+',image) and not (a.get('_objectContentWarning') or a.get('_imageContentWarning')): yield item(ident,f'https://framemark.vam.ac.uk/collections/{image}/full/!768,768/0/default.jpg',a.get('_primaryTitle') or a.get('objectType','V&A artwork'),'© Victoria and Albert Museum · check image reuse terms')
    elif source=='artic':
        d=await js('https://api.artic.edu/api/v1/artworks/search',{'params':json.dumps(dict(query={'term':{'is_public_domain':True}},fields=['id','title','artist_title','image_id','is_public_domain'],limit=30,page=1))})
        for a in d.get('data',[]):
            image=a.get('image_id') or ''
            if a.get('is_public_domain') is True and isinstance(a.get('id'),int) and re.fullmatch('[a-f0-9-]{20,50}',image): yield item(a['id'],f'https://www.artic.edu/iiif/2/{image}/full/843,/0/default.jpg',a.get('title','Artwork'),'Art Institute of Chicago · Public domain · '+(a.get('artist_title') or ''))
    elif source=='rijks':
        base='https://data.rijksmuseum.nl/'; d=await js(base+'search/collection',dict(type='painting',imageAvailable='true'))
        async def detail(url):
            m=re.fullmatch(r'https://id\.rijksmuseum\.nl/(\d+)',url)
            if not m: raise ValueError('Invalid Rijksmuseum ID')
            return await js(base+m[1],{'_profile':'la-framed'})
        for a in d.get('orderedItems',[])[:8]:
            try:
                ident=a['id']; art=await detail(ident); visual=await detail(art['shows'][0]['id']); digital=await detail(visual['digitally_shown_by'][0]['id']); u=digital['access_point'][0]['id']; m=re.match(r'^https://iiif\.micr\.io/([A-Za-z0-9]+)/',u)
                if m: yield item(ident,f'https://iiif.micr.io/{m[1]}/full/800,/0/default.jpg',art.get('_label','Rijksmuseum painting'),'Rijksmuseum · verify object reuse status')
            except (KeyError,IndexError,ValueError,OSError): continue
    elif source=='loc':
        base='https://data.labs.loc.gov/free-to-use/'; metadata=json.loads(await raw(base+'metadata.json',limit=20*1024*1024)); manifest=json.loads(await raw(base+'manifest.json',limit=20*1024*1024)); files={}
        for row in manifest['rows']:
            a=dict(zip(manifest['cols'],row)); u=a.get('object_key','')
            if u.startswith('data.labs.loc.gov/'): u='https://'+u
            if re.fullmatch(r'https://data\.labs\.loc\.gov/free-to-use/data/[a-zA-Z0-9_.-]+\.jpe?g',u): files.setdefault(a.get('item_id'),u)
        for a in metadata:
            ident=a.get('Id'); title=a.get('Title'); rights=a.get('Rights','')
            if ident in files and title: yield item(ident,files[ident],title,'Library of Congress · Free to Use and Reuse · '+str(rights))
