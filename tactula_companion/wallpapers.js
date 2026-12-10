const form = document.getElementById('wallpaper-upload');
const files = document.getElementById('wallpaper-files');
const status = document.getElementById('upload-status');
const zone = document.getElementById('drop-zone');
const queue = document.getElementById('upload-queue');
const rows = document.getElementById('upload-rows');
const summary = document.getElementById('file-selection');
const progress = document.getElementById('upload-progress');
const button = document.getElementById('upload-submit');
const clear = document.getElementById('clear-selection');
let entries = [], busy = false;
function formatStorageBytes(size){
  for(const [unit,scale,precision] of [['TiB',1024**4,2],['GiB',1024**3,2],['MiB',1024**2,1],['KiB',1024,1]]){
    if(size>=scale)return `${(size/scale).toFixed(precision)} ${unit}`;
  }
  return `${size} B`;
}
function showStorage(s){
  const limit=s.limit_mib*1048576, used=s.used_bytes, remaining=Math.max(0,limit-used), over=Math.max(0,used-limit);
  document.getElementById('storage-used').textContent=formatStorageBytes(used);
  document.getElementById('storage-usage').textContent=`of ${formatStorageBytes(limit)} used`;
  document.getElementById('storage-percent').textContent=`${(used/limit*100).toFixed(1)}%`;
  document.getElementById('storage-meter').max=limit;
  document.getElementById('storage-meter').value=Math.min(used,limit);
  document.getElementById('storage-remaining').textContent=`${formatStorageBytes(remaining)} available${over?' · '+formatStorageBytes(over)+' over limit':''}`;
  document.getElementById('storage-free').textContent=`${formatStorageBytes(s.free_bytes)} free`;
  document.getElementById('storage-disk-warning').hidden=s.free_bytes>=remaining;
  document.getElementById('storage-limit-label').textContent=`${formatStorageBytes(limit)} total storage.`;
}
async function refreshStorage(){try{const r=await fetch('./api/v1/wallpapers/storage',{cache:'no-store'});if(r.ok)showStorage(await r.json())}catch(e){}}

function update(){
  const total=entries.length, done=entries.filter(e=>e.state==='done').length, failed=entries.filter(e=>e.state==='failed').length, skipped=entries.filter(e=>e.state==='duplicate').length;
  queue.hidden=!total; progress.hidden=!busy;
  progress.max=total||1;progress.value=done+failed+skipped;
  summary.textContent=busy?`Uploading ${total} files · ${done+failed+skipped} of ${total} processed`:
    done+failed+skipped?`${done} uploaded · ${skipped} duplicates skipped · ${failed} failed`:`${total} ${total===1?'image':'images'} selected`;
  button.disabled=busy||!entries.some(e=>e.state==='ready'||e.state==='failed');
  button.textContent=failed?'Retry failed uploads':'Upload images';clear.disabled=busy;
  files.disabled=busy;zone.setAttribute('aria-disabled',String(busy));
}
function setState(e,state,label){e.state=state;e.cell.textContent=label;e.cell.dataset.state=state;}
function selectFiles(list){
  if(busy)return;
  for(const e of entries)if(e.url)URL.revokeObjectURL(e.url);
  entries=[];rows.replaceChildren();status.textContent='';
  for(const file of list){
    const row=document.createElement('tr'), preview=document.createElement('td'), name=document.createElement('td'), size=document.createElement('td'), cell=document.createElement('td');
    const img=document.createElement('img');img.alt='';img.loading='lazy';img.decoding='async';
    const url=URL.createObjectURL(file);img.src=url;img.onerror=()=>{img.hidden=true;preview.textContent='—'};
    preview.append(img);name.textContent=file.name;name.title=file.name;size.textContent=file.size>=1048576?`${(file.size/1048576).toFixed(1)} MiB`:`${Math.ceil(file.size/1024)} KiB`;
    row.append(preview,name,size,cell);rows.append(row);
    const entry={file,url,cell,state:'ready'};setState(entry,'ready','Ready');entries.push(entry);
  }
  files.value='';update();
}
zone.onclick=()=>{if(!busy)files.click()};
zone.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();zone.click()}};
files.onchange=()=>selectFiles(files.files);
clear.onclick=()=>selectFiles([]);
for(const event of ['dragenter','dragover'])zone.addEventListener(event,e=>{e.preventDefault();if(!busy)zone.classList.add('dragging')});
zone.addEventListener('dragleave',()=>zone.classList.remove('dragging'));
zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('dragging');selectFiles(e.dataTransfer.files)});
window.addEventListener('dragover',e=>{if(Array.from(e.dataTransfer.types).includes('Files'))e.preventDefault()});
window.addEventListener('drop',e=>{if(e.dataTransfer.files.length)e.preventDefault()});
form.addEventListener('submit',async event=>{
  event.preventDefault();if(busy)return;
  const pending=entries.filter(e=>e.state==='ready'||e.state==='failed');if(!pending.length)return;
  busy=true;for(const e of pending)setState(e,'ready','Queued');update();
  for(const e of pending){
    setState(e,'active','Uploading…');update();
    try{
      if(e.file.size>20*1024*1024)throw Error('Image exceeds 20 MiB');
      const r=await fetch('./api/v1/wallpapers?name='+encodeURIComponent(e.file.name),{method:'POST',headers:{'Content-Type':'application/octet-stream','X-CSRF-Token':form.dataset.csrf},body:e.file});
      if(!r.ok)throw Error((await r.text()).slice(0,200));const result=await r.json();
      if(result.duplicate)setState(e,'duplicate','Duplicate — skipped');else setState(e,'done','Uploaded');
    }catch(err){setState(e,'failed',err.message||'Upload failed')}
    update();
  }
  busy=false;update();await refreshStorage();
  if(entries.every(e=>e.state==='done'||e.state==='duplicate')){status.textContent='All files processed. Refresh to see the updated library.'}
  else status.textContent='Retry failed uploads or refresh to see successful images.';
  const refresh=document.createElement('a');refresh.href='./wallpapers';refresh.textContent='Refresh library';status.append(' ',refresh);
});
update();
for(const f of document.querySelectorAll('.wallpaper-card form'))f.addEventListener('submit',e=>{if(!confirm('Delete this wallpaper and its original?'))e.preventDefault()});
const dialog=document.getElementById('crop-dialog'), frame=document.getElementById('crop-frame'), image=document.getElementById('crop-image'), target=document.getElementById('crop-target'), zoom=document.getElementById('crop-zoom'), x=document.getElementById('crop-x'), y=document.getElementById('crop-y'), message=document.getElementById('crop-status'), save=document.getElementById('crop-save');
let id='', crops={}, targets={}, drag=null, saving=false, ready=false;
const mode=document.getElementById('crop-mode'), note=document.getElementById('crop-target-note');
function populate(){const previous=target.value;target.replaceChildren();for(const [key,spec] of Object.entries(targets)){if((mode.value==='device')!==Boolean(spec.fallback))continue;const o=document.createElement('option');o.value=key;o.textContent=spec.label;target.append(o)}if(!target.options.length&&mode.value==='device'){mode.value='format';populate();return}if(Array.from(target.options).some(o=>o.value===previous))target.value=previous;reset()}
mode.onchange=populate;
function layout(){if(!image.naturalWidth)return;const w=frame.clientWidth,h=frame.clientHeight,scale=Math.max(w/image.naturalWidth,h/image.naturalHeight)*Number(zoom.value),iw=image.naturalWidth*scale,ih=image.naturalHeight*scale;image.style.width=iw+'px';image.style.height=ih+'px';image.style.left=-(iw-w)*Number(x.value)+'px';image.style.top=-(ih-h)*Number(y.value)+'px';return [Math.max(0,iw-w),Math.max(0,ih-h)]}
function reset(){const spec=targets[target.value];if(!spec)return;const c=crops[target.value]||crops[spec.fallback]||(spec.legacy||[]).map(k=>crops[k]).find(Boolean)||(targets[spec.fallback]?.legacy||[]).map(k=>crops[k]).find(Boolean)||{zoom:1,x:.5,y:.5};zoom.value=c.zoom;x.value=c.x;y.value=c.y;frame.style.aspectRatio=`${spec.width} / ${spec.height}`;frame.style.width=`min(100%, ${Math.round( Math.min(680, 320*spec.width/spec.height))}px)`;frame.classList.toggle('portrait',spec.height>spec.width);note.textContent=spec.fallback?(spec.reported?'Orientation reported by the paired device. Device crops override the shared orientation.':'Choose the orientation configured on this device. Firmware has not reported its orientation. Device crops override the shared orientation.'):'Shared crop for all devices in this orientation. Companion generates all supported screen sizes.';layout()}
function remember(){crops[target.value]={zoom:Number(zoom.value),x:Number(x.value),y:Number(y.value)}}
for(const el of [zoom,x,y])el.oninput=()=>{layout();remember()};
target.onchange=reset;
image.onload=()=>{layout();ready=true;save.disabled=false};
image.onerror=()=>{message.textContent='Could not load image';ready=false;save.disabled=true};
new ResizeObserver(layout).observe(frame);
for(const btn of document.querySelectorAll('.crop-open'))btn.onclick=async()=>{id=btn.dataset.id;ready=false;save.disabled=true;message.textContent='Loading…';dialog.showModal();try{const [r,t]=await Promise.all([fetch(`./api/v1/wallpapers/${id}/crop`),fetch('./api/v1/wallpapers/targets')]);if(!r.ok||!t.ok)throw Error('Could not load crop targets');crops=await r.json();targets=await t.json();mode.value='format';populate();image.src=`./wallpapers/${id}/preview?t=${Date.now()}`;message.textContent=''}catch(e){message.textContent=e.message}};
frame.onpointerdown=e=>{if(!ready||saving)return;const [dx,dy]=layout();drag={px:e.clientX,py:e.clientY,x:Number(x.value),y:Number(y.value),dx,dy};frame.setPointerCapture(e.pointerId)};
frame.onpointermove=e=>{if(!drag)return;const clamp=v=>Math.max(0,Math.min(1,v));if(drag.dx)x.value=clamp(drag.x-(e.clientX-drag.px)/drag.dx);if(drag.dy)y.value=clamp(drag.y-(e.clientY-drag.py)/drag.dy);layout();remember()};
frame.onpointerup=frame.onpointercancel=()=>drag=null;
frame.addEventListener('wheel',e=>{e.preventDefault();zoom.value=Math.max(1,Math.min(4,Number(zoom.value)-e.deltaY*.002));layout();remember()},{passive:false});
document.getElementById('crop-reset').onclick=()=>{zoom.value=1;x.value=y.value=.5;layout();remember()};
document.getElementById('crop-cancel').onclick=()=>{if(!saving)dialog.close()};
dialog.addEventListener('cancel',e=>{if(saving)e.preventDefault()});
save.onclick=async()=>{if(!ready||saving)return;saving=true;save.disabled=true;message.textContent='Saving crop…';remember();try{const r=await fetch(`./api/v1/wallpapers/${id}/crop`,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':form.dataset.csrf},body:JSON.stringify({target:target.value,...crops[target.value]})});if(!r.ok)throw Error(await r.text());message.textContent='Crop saved.';saving=false;save.disabled=false;dialog.close();location.reload()}catch(e){message.textContent=e.message;saving=false;save.disabled=false}};
