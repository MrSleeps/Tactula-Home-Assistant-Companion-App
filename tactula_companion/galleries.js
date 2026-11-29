'use strict';
const grid = document.getElementById('gallery-image-grid');
if (grid) {
  const cards = [...grid.querySelectorAll('.gallery-choice')];
  const search = document.getElementById('gallery-search');
  const selected = document.getElementById('gallery-selected');
  const count = document.getElementById('gallery-count');
  const pageLabel = document.getElementById('gallery-page');
  const pager = document.getElementById('gallery-pagination');
  const prev = document.getElementById('gallery-prev');
  const next = document.getElementById('gallery-next');
  const empty = document.getElementById('gallery-empty');
  const pageSize = 48;
  let page = 0;
  const input = card => card.querySelector('input[name="images"]');
  function render(reset = false) {
    if (reset) page = 0;
    const q = search.value.trim().toLocaleLowerCase();
    const matching = cards.filter(card =>
      (!selected.checked || input(card).checked) &&
      card.querySelector('.gallery-filename').textContent.toLocaleLowerCase().includes(q));
    const pages = Math.max(1, Math.ceil(matching.length / pageSize));
    page = Math.min(page, pages - 1);
    const visible = new Set(matching.slice(page * pageSize, (page + 1) * pageSize));
    cards.forEach(card => card.hidden = !visible.has(card));
    count.textContent = cards.filter(card => input(card).checked).length + ' selected · ' + matching.length + ' matching · ' + cards.length + ' total';
    empty.hidden = matching.length !== 0 || cards.length === 0;
    pager.hidden = pages <= 1;
    pageLabel.textContent = 'Page ' + (page + 1) + ' of ' + pages;
    prev.disabled = page === 0;
    next.disabled = page >= pages - 1;
  }
  for (const [id, checked] of [['gallery-all',true],['gallery-none',false]]) {
    document.getElementById(id).addEventListener('click', () => {
      cards.forEach(card => input(card).checked = checked);
      render(true);
    });
  }
  search.addEventListener('input', () => render(true));
  selected.addEventListener('change', () => render(true));
  grid.addEventListener('change', () => render());
  prev.addEventListener('click', () => { page--; render(); grid.scrollIntoView({block:'start'}); });
  next.addEventListener('click', () => { page++; render(); grid.scrollIntoView({block:'start'}); });
  render();
}
document.getElementById('gallery-delete')?.addEventListener('submit',e=>{if(!confirm('Delete this gallery? Your original images will be kept.'))e.preventDefault();});
