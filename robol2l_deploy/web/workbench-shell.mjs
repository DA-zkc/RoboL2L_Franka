// Standalone workbench navigation. The server still owns the control lease.
import {openLease, controlHeaders} from '/native.mjs';
window.studioControlHeaders = controlHeaders;
const links = Array.from(document.querySelectorAll('#navigation [data-panel]'));
function displayPanel() {
  const active = links.find(link => link.hash === location.hash) || links[0];
  const id = active.dataset.panel;
  for (const link of links) {
    const selected = link === active;
    link.classList.toggle('active', selected);
    if (selected) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
    document.getElementById(link.dataset.panel).hidden = !selected;
  }
  if (id === 'history-panel') document.getElementById('exp-records-card').open = true;
  document.body.classList.remove('menu-open');
  document.dispatchEvent(new CustomEvent('studio-panel',{detail:id}));
  document.dispatchEvent(new Event('station-visibility'));
}
window.studioOpenTool = id => {
  if (links.some(link => link.dataset.panel === id)) location.hash = id;
};
document.getElementById('studio-menu').onclick = () => document.body.classList.toggle('menu-open');
window.addEventListener('hashchange',displayPanel);
displayPanel();
await openLease();
