'use strict';
const copyDialog = document.getElementById('copy-layout-dialog');
if (copyDialog) {
  const form = document.getElementById('copy-layout-form');
  const source = document.getElementById('copy-source');
  const target = document.getElementById('copy-target');
  const status = document.getElementById('copy-status');
  const submit = document.getElementById('copy-submit');
  const cancel = document.getElementById('copy-cancel');
  const confirm = form.querySelector('input[name=confirm]');
  const auth = document.getElementById('copy-auth');
  const progress = document.getElementById('copy-progress');
  const endpoint = './api/v1/copy-layout';
  let busy = false, polling = false;
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  function update() {
    for (const option of target.options) option.disabled = !!option.value && option.value === source.value;
    if (source.value && source.value === target.value) target.value = '';
    submit.disabled = busy || !source.value || !target.value || !confirm.checked;
    source.disabled = target.disabled = confirm.disabled = busy;
    form.querySelectorAll('input[type=password]').forEach(x=>x.disabled=busy);
    cancel.disabled = false;
    cancel.textContent = busy ? 'Close (copy continues)' : 'Close';
  }
  source.onchange = target.onchange = confirm.onchange = update;
  function display(job) {
    if (job.state === 'running') {
      busy = true;
      if ([...source.options].some(o=>o.value===job.source)) source.value=job.source;
      if ([...target.options].some(o=>o.value===job.target)) target.value=job.target;
      status.textContent = job.message;
      progress.hidden=false;
      if (job.total>0) {progress.max=job.total;progress.value=job.current;}
      else progress.removeAttribute('value');
    } else {
      busy = false; progress.hidden=true; confirm.checked=false;
      if (job.state === 'done') {
        const r=job.result;
        status.textContent='Copied '+r.pages+' pages, '+r.tiles+' tiles and '+r.icons+' PNG icons ('+r.uploaded+' uploaded).';
      } else if (job.state === 'failed') {
        status.textContent=job.message;
        if (/password/i.test(job.message)) auth.open=true;
      } else status.textContent='';
    }
    update();
  }
  async function fetchStatus() {
    const response=await fetch(endpoint,{cache:'no-store'});
    if (!response.ok) throw Error('Could not retrieve copy status (HTTP '+response.status+').');
    return response.json();
  }
  async function poll() {
    if(polling)return;
    polling=true;
    try {
      while(busy) {
        try {display(await fetchStatus());}
        catch(e) {status.textContent='Connection interrupted. Checking transfer status again…';}
        if(busy) await delay(1500);
      }
    } finally {polling=false;}
  }
  window.openLayoutCopy = async function(d) {
    if(busy) {if(!copyDialog.open)copyDialog.showModal();return;}
    form.reset(); auth.open=false; progress.hidden=true;
    status.textContent='Loading devices…'; copyDialog.showModal();
    submit.disabled=true;
    try {
      const r=await fetch('./api/v1/devices',{cache:'no-store'});
      if(!r.ok)throw Error('Could not load devices.');
      const {devices}=await r.json();
      for(const select of [source,target]) {
        select.replaceChildren(new Option('Select device',''));
        for(const device of devices.filter(x=>x.online&&x.ip))
          select.add(new Option(device.name+' ('+device.width+' × '+device.height+')',device.id));
      }
      source.value=d.id;
      const job=await fetchStatus();
      if(job.state==='running') {display(job);poll();}
      else if(job.source===d.id && (job.state==='done'||job.state==='failed')) display(job);
      else {status.textContent='';update();}
    } catch(e) {status.textContent=e.message;}
  };
  cancel.onclick=()=>copyDialog.close();
  form.onsubmit=async e=>{
    e.preventDefault();
    if(busy||!source.value||source.value===target.value||!target.value||!confirm.checked)return;
    const data=new URLSearchParams(new FormData(form));
    data.set('csrf',document.getElementById('ha-csrf').value);
    busy=true;update();progress.hidden=false;progress.removeAttribute('value');
    status.textContent='Starting layout copy…';
    try {
      const r=await fetch(endpoint,{method:'POST',body:data});
      if(r.status===202||r.status===409) {display(await r.json());if(busy)poll();}
      else if(r.status>=500) {
        status.textContent='Gateway error (HTTP '+r.status+'). Checking whether the transfer started…';
        poll();
      } else {
        const msg=await r.text();
        throw Error((r.headers.get('content-type')||'').includes('text/plain')?msg:'Could not start transfer (HTTP '+r.status+').');
      }
    } catch(e) {
      if(e instanceof TypeError) {status.textContent='Connection interrupted. Checking whether the transfer started…';poll();}
      else {busy=false;progress.hidden=true;status.textContent=e.message;update();}
    } finally {form.querySelectorAll('input[type=password]').forEach(x=>x.value='');}
  };
}
