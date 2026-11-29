const form = document.getElementById('sound-upload');
const files = document.getElementById('sound-files');
const status = document.getElementById('upload-status');
const zone = document.getElementById('drop-zone');
const queue = document.getElementById('upload-queue');
const rows = document.getElementById('upload-rows');
const summary = document.getElementById('file-selection');
const progress = document.getElementById('upload-progress');
const button = document.getElementById('upload-submit');
const clear = document.getElementById('clear-selection');
let entries = [], busy = false;
function update() {
  const total = entries.length;
  const done = entries.filter(e => e.state === 'done').length;
  const duplicates = entries.filter(e => e.state === 'duplicate').length;
  const failed = entries.filter(e => e.state === 'failed').length;
  const processed = done + duplicates + failed;
  queue.hidden = !total;
  progress.hidden = !busy;
  progress.max = total || 1;
  progress.value = processed;
  summary.textContent = busy ? 'Uploading ' + total + ' sounds · ' + processed + ' of ' + total + ' processed' :
    processed ? done + ' uploaded · ' + duplicates + ' duplicates skipped · ' + failed + ' failed' :
    total + (total === 1 ? ' sound selected' : ' sounds selected');
  button.disabled = busy || !entries.some(e => e.state === 'ready' || e.state === 'failed');
  button.textContent = failed ? 'Retry failed uploads' : 'Upload sounds';
  clear.disabled = busy;
  files.disabled = busy;
  zone.setAttribute('aria-disabled', String(busy));
}
function setState(e, state, label) {
  e.state = state;
  e.cell.textContent = label;
  e.cell.dataset.state = state;
}
function selectFiles(list) {
  if (busy) return;
  entries = [];
  rows.replaceChildren();
  status.textContent = '';
  for (const file of Array.from(list).slice(0, 100)) {
    const row = document.createElement('tr');
    const format = document.createElement('td'), name = document.createElement('td');
    const size = document.createElement('td'), cell = document.createElement('td');
    format.textContent = (file.name.match(/\.(wav|mp3)$/i)?.[1] || '—').toUpperCase();
    name.textContent = file.name;
    name.title = file.name;
    size.textContent = file.size >= 1048576 ? (file.size / 1048576).toFixed(1) + ' MiB' : Math.ceil(file.size / 1024) + ' KiB';
    row.append(format, name, size, cell);
    rows.append(row);
    const entry = {file, cell};
    setState(entry, 'ready', 'Ready');
    entries.push(entry);
  }
  if (list.length > 100) status.textContent = 'Only the first 100 selected files were queued.';
  files.value = '';
  update();
}
zone.onclick = () => { if (!busy) files.click(); };
zone.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); zone.click(); } };
files.onchange = () => selectFiles(files.files);
clear.onclick = () => selectFiles([]);
for (const event of ['dragenter', 'dragover']) zone.addEventListener(event, e => {
  e.preventDefault();
  if (!busy) zone.classList.add('dragging');
});
zone.addEventListener('dragleave', () => zone.classList.remove('dragging'));
zone.addEventListener('drop', e => {
  e.preventDefault();
  zone.classList.remove('dragging');
  selectFiles(e.dataTransfer.files);
});
window.addEventListener('dragover', e => {
  if (Array.from(e.dataTransfer.types).includes('Files')) e.preventDefault();
});
window.addEventListener('drop', e => { if (e.dataTransfer.files.length) e.preventDefault(); });
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  const pending = entries.filter(e => e.state === 'ready' || e.state === 'failed');
  if (!pending.length) return;
  busy = true;
  pending.forEach(e => setState(e, 'ready', 'Queued'));
  update();
  for (const e of pending) {
    setState(e, 'active', 'Uploading…');
    update();
    try {
      if (!/\.(wav|mp3)$/i.test(e.file.name)) throw Error('Choose WAV or MP3');
      if (e.file.size > 10 * 1024 * 1024) throw Error('Sound exceeds 10 MiB');
      const body = new FormData();
      body.append('csrf', form.dataset.csrf);
      body.append('sound', e.file);
      const response = await fetch('./sounds/upload', {method:'POST', headers:{Accept:'application/json'}, body});
      if (!response.ok) throw Error((await response.text()).slice(0, 200));
      const result = await response.json();
      setState(e, result.duplicate ? 'duplicate' : 'done', result.duplicate ? 'Duplicate — skipped' : 'Uploaded');
    } catch (err) {
      setState(e, 'failed', err.message || 'Upload failed');
    }
    update();
  }
  busy = false;
  update();
  status.textContent = entries.some(e => e.state === 'failed') ?
    'Retry failed uploads or refresh to see successful sounds.' : 'All files processed.';
  if (!entries.some(e => e.state === 'failed')) { window.location.href = './sounds?uploaded=1'; return; }
  const refresh = document.createElement('a');
  refresh.href = './sounds';
  refresh.textContent = 'Refresh library';
  status.append(' ', refresh);
});
for (const f of document.querySelectorAll('form[action^="./sounds/delete/"]')) {
  f.addEventListener('submit', e => {
    if (!confirm('Remove this sound? Timers using its URL will no longer play it.')) e.preventDefault();
  });
}
update();

for (const button of document.querySelectorAll('.sound-copy')) {
  button.addEventListener('click', async () => {
    const card = button.closest('.sound-card');
    const field = card.querySelector('input[readonly]');
    const status = document.getElementById('sound-copy-status');
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(button.dataset.url);
      } else {
        card.querySelector('details').open = true;
        field.focus(); field.select();
        if (!document.execCommand('copy')) throw Error('Copy unavailable');
      }
      button.textContent = 'Copied';
      status.textContent = 'Alarm URL copied.';
    } catch (err) {
      card.querySelector('details').open = true;
      field.focus(); field.select();
      status.textContent = 'URL selected. Press Ctrl+C to copy.';
    }
  });
}
