'use strict';
for (const [id, checked] of [['gallery-all',true],['gallery-none',false]]) {
  document.getElementById(id)?.addEventListener('click',()=>document.querySelectorAll('input[name="images"]').forEach(input=>input.checked=checked));
}
document.getElementById('gallery-delete')?.addEventListener('submit',e=>{if(!confirm('Delete this gallery? Your original images will be kept.'))e.preventDefault();});
