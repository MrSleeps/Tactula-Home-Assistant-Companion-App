async function refreshSourceStatus() {
  try {
    const response = await fetch('./api/v1/sources/status', {cache:'no-store'});
    if (!response.ok) return;
    const status = await response.json();
    for (const card of document.querySelectorAll('[data-source]')) {
      const s = status[card.dataset.source];
      if (!s) continue;
      card.querySelector('.source-status').textContent = `${s.count} cached images · ${s.status} · Last success: ${s.last}`;
      card.querySelector('.source-wait').textContent = s.wait;
      card.querySelector('.source-preview-link').textContent = `View downloaded images (${s.count})`;
      card.querySelector('button[value="refresh"]').disabled = s.blocked;
    }
  } catch (_) { /* next poll retries */ }
}
setInterval(() => { if (!document.hidden) refreshSourceStatus(); }, 5000);
