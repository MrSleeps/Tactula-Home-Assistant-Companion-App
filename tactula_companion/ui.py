from html import escape

PAGES = [('overview','./','Overview'),('devices','./devices','Devices'),('wallpapers','./wallpapers','Wallpapers'),('galleries','./galleries','Galleries'),('diagnostics','./diagnostics','Diagnostics'),('sources','./sources','Sources'),('media','./media','Media'),('immich','./immich','Immich'),('sounds','./sounds','Sounds')]

def chrome(version, active):
    links = ''.join(f'<a href="{url}"'+(' aria-current="page"' if key==active else '')+f'>{name}</a>' for key,url,name in PAGES)
    return f'<header><img class="mark" src="./tactula-mark.svg?v={escape(version)}" alt="" width="52" height="52"><div><h1>Tactula Companion</h1><p>Local touchscreen management</p></div><span class="version">v{escape(version)}</span></header><div class="layout"><nav>{links}</nav>'
