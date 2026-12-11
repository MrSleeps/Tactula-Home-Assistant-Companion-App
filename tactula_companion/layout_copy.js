'use strict';
const copyDialog = document.getElementById('copy-layout-dialog');
if (copyDialog) {
  const form = document.getElementById('copy-layout-form');
  const source = document.getElementById('copy-source');
  const target = document.getElementById('copy-target');
  const status = document.getElementById('copy-status');
  const submit = document.getElementById('copy-submit');
  const cancel = document.getElementById('copy-cancel');
  let busy = false;
  function update() { submit.disabled = busy || !source.value || !target.value || source.value === target.value; }
  source.onchange = target.onchange = update;
  window.openLayoutCopy = async function(d) {
    if (busy) return;
    form.reset(); status.textContent = 'Loading devices…'; copyDialog.showModal();
    submit.disabled = true;
    try {
      const r = await fetch('./api/v1/devices', {cache:'no-store'});
      if (!r.ok) throw Error('Could not load devices.');
      const {devices} = await r.json();
      for (const select of [source, target]) {
        select.replaceChildren(new Option('Select device', ''));
        for (const device of devices.filter(x=>x.online && x.ip)) {
          select.add(new Option(device.name+' ('+device.width+' × '+device.height+')', device.id));
        }
      }
      source.value = d.id; status.textContent = ''; update();
    } catch (e) { status.textContent = e.message; }
  };
  cancel.onclick = () => { if (!busy) copyDialog.close(); };
  copyDialog.addEventListener('cancel', e => { if (busy) e.preventDefault(); });
  form.onsubmit = async e => {
    e.preventDefault();
    if (busy || source.value === target.value || !target.value) return;
    busy = true; update(); cancel.disabled = true;
    status.textContent = 'Copying pages and custom PNG icons. Keep both devices online…';
    const data = new URLSearchParams(new FormData(form));
    data.set('csrf', document.getElementById('ha-csrf').value);
    try {
      const r = await fetch('./api/v1/copy-layout', {method:'POST',body:data});
      if (!r.ok) throw Error(await r.text());
      const result = await r.json();
      status.textContent = 'Copied '+result.pages+' pages, '+result.tiles+' tiles and '+result.icons+' PNG icons ('+result.uploaded+' uploaded).';
    } catch (e) { status.textContent = e.message; }
    finally {
      busy = false; cancel.disabled = false;
      form.querySelectorAll('input[type=password]').forEach(x=>x.value='');
      form.querySelector('input[name=confirm]').checked=false;
      update();
    }
  };
}
