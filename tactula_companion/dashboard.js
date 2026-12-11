'use strict';
const overviewList = document.getElementById('overview-devices');
if (overviewList) {
  let refreshingOverview = false, overviewSignature = null;
  async function refreshOverview() {
    if (refreshingOverview) return;
    refreshingOverview = true;
    try {
      const response = await fetch('./api/v1/devices', {cache:'no-store'});
      if (!response.ok) throw Error('Unable to retrieve devices');
      const {devices} = await response.json();
      const online = devices.filter(d => d.online).length;
      document.getElementById('registered').textContent = devices.length;
      document.getElementById('online').textContent = online;
      document.getElementById('offline').textContent = devices.length - online;
      const signature = JSON.stringify(devices.map(({name,model,online})=>({name,model,online})));
      if (signature === overviewSignature) return;
      const items = devices.map(d => {
        const item = document.createElement('li'); item.className = 'device-row';
        const info = document.createElement('div'); info.className = 'device-info';
        const name = document.createElement('strong'); name.className = 'device-name'; name.textContent = d.name;
        const model = document.createElement('span'); model.className = 'device-meta'; model.textContent = d.model;
        const status = document.createElement('span'); status.className = 'device-state ' + (d.online ? 'is-online' : 'is-offline'); status.textContent = d.online ? 'Online' : 'Offline';
        info.append(name, model); item.append(info, status); return item;
      });
      if (!items.length) { const item = document.createElement('li'); item.textContent = 'No devices registered.'; items.push(item); }
      overviewList.replaceChildren(...items);
      overviewSignature = signature;
    } catch (error) { console.warn('Overview device refresh failed'); }
    finally { refreshingOverview = false; }
  }
  refreshOverview();
  setInterval(refreshOverview, 5000);
} else {
const form = document.getElementById('pair-form');
const dialog = document.getElementById('pair-dialog');
const token = document.getElementById('pair-token');
const countdown = document.getElementById('pair-countdown');
let expires = 0, baseline = new Set(), busy = false;
async function devices() {
  const response = await fetch('./api/v1/devices', {cache:'no-store'});
  if (!response.ok) throw Error('Unable to retrieve devices');
  return (await response.json()).devices;
}
let lastDeviceSignature = null, lastDiscoverySignature = null, refreshing = false, discovering = false;
function render(list) {
  document.getElementById('registered').textContent = list.length;
  document.getElementById('online').textContent = list.filter(d=>d.online).length;
  const tbody = document.getElementById('device-rows');
  const csrf = document.getElementById('ha-csrf').value;
  const signature = JSON.stringify(list.map(({id,name,model,firmware,width,height,ip,online})=>({id,name,model,firmware,width,height,ip,online})));
  if (signature === lastDeviceSignature) return;
  lastDeviceSignature = signature;
  const rows = list.map(d=>{
    const tr=document.createElement('tr');
    for(const key of ['name','model','firmware','display','ip','online']) {
      const td=tr.insertCell();
      if(key==='online'){
        const status=document.createElement('span');status.className='device-state '+(d.online?'is-online':'is-offline');status.textContent=d.online?'Online':'Offline';td.append(status);
      }else if(key==='display') td.textContent=d.width+' × '+d.height;
      else td.textContent=d[key]||'Not reported';
    }
    const cell=tr.insertCell();const actions=document.createElement('div');actions.className='registered-actions';cell.append(actions);
    if(csrf) {
      const edit=document.createElement('button');edit.type='button';edit.textContent='Edit name';edit.className='secondary-action';edit.onclick=()=>openRename(d);actions.append(edit);
      if(d.online && d.ip) {const copy=document.createElement('button');copy.type='button';copy.textContent='Copy layout';copy.className='secondary-action';copy.onclick=()=>window.openLayoutCopy(d);actions.append(copy);}
      const f=document.createElement('form'); f.method='post';f.action='./unpair';
      for(const [name,value] of [['csrf',csrf],['id',d.id]]) {
        const input=document.createElement('input');input.type='hidden';input.name=name;input.value=value;f.append(input);
      }
      const button=document.createElement('button');button.textContent='Unpair';button.className='danger-action';f.append(button);f.addEventListener('submit',e=>{if(!confirm('Unpair '+d.name+'? It will need to be paired again.'))e.preventDefault();});actions.append(f);
    }
    return tr;
  });
  if(!rows.length){const tr=document.createElement('tr');const td=tr.insertCell();td.colSpan=7;td.textContent='No devices registered.';rows.push(tr);}
  tbody.replaceChildren(...rows);
  if(dialog.open && !busy && list.some(d=>!baseline.has(d.id))) {dialog.close();token.value='';expires=0;}
}
const renameDialog=document.getElementById('rename-dialog');
const renameName=document.getElementById('rename-name');
const renameStatus=document.getElementById('rename-status');
let renameId='';
function openRename(d){renameId=d.id;renameName.value=d.name;renameStatus.textContent='';renameDialog.showModal();renameName.focus();renameName.select();}
document.getElementById('rename-cancel').onclick=()=>renameDialog.close();
document.getElementById('rename-form').onsubmit=async e=>{
  e.preventDefault();const button=e.currentTarget.querySelector('button[type="submit"]');button.disabled=true;
  try{const r=await fetch('./rename-device',{method:'POST',body:new URLSearchParams({id:renameId,name:renameName.value,csrf:document.getElementById('ha-csrf').value})});if(!r.ok)throw Error(await r.text());renameDialog.close();await refresh();}catch(err){renameStatus.textContent=err.message;}finally{button.disabled=false;}
};
async function refresh(){if(refreshing)return;refreshing=true;try{render(await devices());}catch(e){console.warn('Device refresh failed');}finally{refreshing=false;}}
async function generate(){
  if(busy)return;busy=true;
  try {
    baseline=new Set((await devices()).map(d=>d.id));
    const r=await fetch('./pairing',{method:'POST',body:new URLSearchParams(new FormData(form))});
    if(!r.ok)throw Error('Pairing unavailable');
    const data=await r.json();token.value=data.token;expires=Date.now()+data.expires_in*1000;
    if(!dialog.open)dialog.showModal();tick();
  }catch(e){if(!dialog.open)dialog.showModal();countdown.textContent=e.message;}finally{busy=false;}
}
function tick(){if(!dialog.open||!expires)return;const sec=Math.max(0,Math.ceil((expires-Date.now())/1000));countdown.textContent=sec?`Expires in ${Math.floor(sec/60)}:${String(sec%60).padStart(2,'0')}`:'Token expired. Regenerate to continue.';if(!sec)token.value='';}
async function cancel(){if(busy)return;busy=true;try{const r=await fetch('./pairing/cancel',{method:'POST',body:new URLSearchParams(new FormData(form))});if(!r.ok)throw Error('Could not cancel');dialog.close();token.value='';expires=0;}catch(e){countdown.textContent=e.message;}finally{busy=false;}}
if(form){form.addEventListener('submit',e=>{e.preventDefault();generate();});document.getElementById('pair-regenerate').addEventListener('click',generate);document.getElementById('pair-close').addEventListener('click',cancel);dialog.addEventListener('cancel',e=>{e.preventDefault();cancel();});document.getElementById('pair-copy').addEventListener('click',async()=>{token.select();try{if(navigator.clipboard)await navigator.clipboard.writeText(token.value);else if(!document.execCommand('copy'))throw Error();}catch(e){countdown.textContent='Token selected; press Ctrl+C to copy.';}});}
refresh();setInterval(refresh,5000);setInterval(tick,1000);
async function refreshDiscovery() {
  if(discovering)return;discovering=true;
  const status = document.getElementById('discovery-status');
  const list = document.getElementById('discovery-list');
  const mqtt = document.getElementById('mqtt-pairing-status');
  try {
    const r = await fetch('./api/v1/discovered', {cache:'no-store'});
    if (!r.ok) throw Error();
    const d = await r.json();
    const available=d.devices.filter(device=>device.pairing_state!=='paired');
    status.textContent = d.status === 'ok' ? (available.length ? `${available.length} device(s) available to pair or recover.` : 'All discovered Tactula devices are paired.') : d.status === 'unavailable' ? 'Home Assistant Supervisor is not available in this development container.' : 'Unable to read Home Assistant device registry.';
    const ready=d.mqtt_ready === true;
    mqtt.textContent=ready?'MQTT connected — ready to pair.':'MQTT unavailable — configure or reconnect the MQTT integration in Home Assistant. Pairing will become available automatically.';
    mqtt.dataset.state=ready?'ready':'unavailable';
    const signature=JSON.stringify([ready,available]);
    if(signature===lastDiscoverySignature)return;
    lastDiscoverySignature=signature;
    const rows = available.map(device => {
      const li = document.createElement('li'); li.className = 'device-row';
      const info = document.createElement('div'); info.className = 'device-info';
      const name = document.createElement('strong'); name.className = 'device-name'; name.textContent = device.name;
      const meta = document.createElement('span'); meta.className = 'device-meta'; meta.textContent = `${device.model} · ${device.firmware}`;
      info.append(name, meta);
      const actions = document.createElement('div'); actions.className = 'device-actions';
      const b = document.createElement('button'); b.type = 'button'; b.className = 'primary-action';
      b.textContent = device.pairing_state === 'paired' ? 'Paired' : device.pairing_state === 'pending' ? 'Recovery pending' : 'Pair';
      b.disabled = !ready || !!device.pairing_state; b.addEventListener('click', () => sendConfirm(device.id, b, true, device.name)); actions.append(b);
      if (device.pairing_state === 'pending') {
        const f = document.createElement('form'); f.method = 'post'; f.action = './unpair';
        for (const [name, value] of [['csrf', document.getElementById('ha-csrf').value], ['id', device.id]]) {
          const input = document.createElement('input'); input.type = 'hidden'; input.name = name; input.value = value; f.append(input);
        }
        const reset = document.createElement('button'); reset.textContent = 'Clear pending pairing'; reset.className = 'danger-action'; f.append(reset); actions.append(f);
      }
      const t = document.createElement('button'); t.textContent = 'Test confirmation'; t.type = 'button'; t.className = 'secondary-action';
      t.disabled = !ready; t.addEventListener('click', () => sendConfirm(device.id, t, false, device.name)); actions.append(t);
      li.append(info, actions); return li;
    });
    list.replaceChildren(...rows);
  } catch(e) {status.textContent='Discovery request failed. Retrying automatically.'; mqtt.textContent='MQTT connection could not be verified. Retrying automatically.'; mqtt.dataset.state='unavailable'; lastDiscoverySignature=''; list.querySelectorAll('button.primary-action,button.secondary-action').forEach(b=>b.disabled=true);} finally {discovering=false;}
}
refreshDiscovery();setInterval(refreshDiscovery,30000);

async function sendProbe(id, button) {
  const status=document.getElementById('ha-pair-status');
  button.disabled=true;
  try {
    const r=await fetch('./api/v1/assisted-request',{method:'POST',body:new URLSearchParams({id,csrf:document.getElementById('ha-csrf').value})});
    if(!r.ok)throw Error(`Request failed (${r.status})`);
    const d=await r.json();status.textContent=`Published to ${d.topic}. Waiting for compatible firmware; no device has paired.`;
  } catch(e){status.textContent=e.message;} finally{button.disabled=false;}
}

let confirming = false;
const assistedDialog = document.getElementById('assisted-dialog');
const assistedMessage = document.getElementById('assisted-message');
const codePanel = document.getElementById('assisted-code-panel');
const codeText = document.getElementById('assisted-code');
const verify = document.getElementById('verify-code');
const cancelButton = document.getElementById('cancel-assisted');
const closeButton = document.getElementById('assisted-close');
closeButton.onclick = () => assistedDialog.close();
assistedDialog.addEventListener('cancel', e => {
  if (confirming) { e.preventDefault(); if (!cancelButton.hidden && !cancelButton.disabled) cancelButton.click(); }
});
async function sendConfirm(id, button, secure=false, name=id) {
  if(confirming)return;
  confirming=true;button.disabled=true;
  const status=document.getElementById('ha-pair-status');
  const update = text => { assistedMessage.textContent=text; status.textContent=text; };
  verify.hidden=true;verify.onclick=null;cancelButton.hidden=true;cancelButton.onclick=null;
  closeButton.hidden=true;codePanel.hidden=true;codeText.textContent='';
  document.getElementById('assisted-title').textContent=secure?'Pair with Tactula':'Test touchscreen confirmation';
  document.getElementById('assisted-device').textContent=name;
  update('Preparing pairing request…');
  if(!assistedDialog.open)assistedDialog.showModal();
  let cancelled=false;
  try {
    const r=await fetch(secure?'./api/v1/secure-pair':'./api/v1/assisted-confirm',{method:'POST',body:new URLSearchParams({id,csrf:document.getElementById('ha-csrf').value})});
    if(!r.ok)throw Error((await r.text())||`Request failed (${r.status})`);
    const data=await r.json();
    const endpoint='./api/v1/assisted-confirm/'+encodeURIComponent(data.request_id);
    update(secure?'Waiting for verification code from the touchscreen…':'Waiting for confirmation on the touchscreen…');
    cancelButton.hidden=!secure;
    cancelButton.onclick=async()=>{
      cancelButton.disabled=true;
      try{const r=await fetch(endpoint+'/cancel',{method:'POST',body:new URLSearchParams({csrf:document.getElementById('ha-csrf').value})});if(!r.ok)throw Error(await r.text());cancelled=true;update('Request cancelled. Dismiss the touchscreen prompt before retrying.');cancelButton.hidden=true;verify.hidden=true;codePanel.hidden=true;}catch(e){update(e.message);}finally{cancelButton.disabled=false;}
    };
    let verifiedLocally=false;
    for(let i=0;i<76;i++) {
      await new Promise(resolve=>setTimeout(resolve,2000));
      if(cancelled)return;
      const response=await fetch(endpoint,{cache:'no-store'});
      if(cancelled)return;
      if(!response.ok)throw Error('Status unavailable');
      const result=await response.json();
      if(cancelled)return;
      if(result.status==='pending'){if(result.diagnostic)update(result.diagnostic);continue;}
      if(result.status==='compare'){
        codePanel.hidden=false;codeText.textContent=result.code;
        const verified=result.verified||verifiedLocally;
        update(verified?'Code verified. Accept on the touchscreen.':'Compare the codes on both screens.');
        verify.hidden=verified;
        verify.onclick=async()=>{
          verify.disabled=true;
          try{const r=await fetch(endpoint+'/verify',{method:'POST',body:new URLSearchParams({csrf:document.getElementById('ha-csrf').value})});if(!r.ok)throw Error('Verification failed');if(!cancelled){verifiedLocally=true;verify.hidden=true;update('Code verified. Accept on the touchscreen.');}}catch(e){if(!cancelled)update(e.message);}finally{verify.disabled=false;}
        };
        continue;
      }
      verify.hidden=true;codePanel.hidden=true;codeText.textContent='';
      if(result.status==='saving'){cancelButton.hidden=true;update('Saving pairing…');continue;}
      update(({paired:'Device paired successfully.',incomplete:'Pairing incomplete; recovery is required.',accepted:'Accepted on touchscreen. No device access granted yet.',declined:'Declined on touchscreen.',cancelled:'Request cancelled. Dismiss the touchscreen prompt before retrying.',expired:'Request expired.',error:'Home Assistant MQTT subscription or publish failed.'})[result.status]||'Unknown response');
      refresh();refreshDiscovery();return;
    }
    update('Request timed out.');
  } catch(e){update(e.message);} finally{confirming=false;button.disabled=document.getElementById('mqtt-pairing-status').dataset.state!=='ready';verify.hidden=true;verify.onclick=null;cancelButton.hidden=true;cancelButton.onclick=null;codePanel.hidden=true;codeText.textContent='';closeButton.hidden=false;closeButton.focus();}
}

}
