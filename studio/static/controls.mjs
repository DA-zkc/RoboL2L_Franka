// Every operator route stays in this Studio document and shares its page lease.
export const destinations = Object.freeze({
  'experiment-panel':'desk', 'history-panel':'history/records', 'recovery-panel':'safety',
  'gripper-control':'manual', 'observe-panel':'manual/position', 'setup-panel':'hardware/poses',
  'exp-fixed-initial':'hardware/poses','exp-settings':'library/profiles','exp-skills-card':'library/references',
  'cap-panel':'tools/cap','motion-panel':'tools/planning','perception-panel':'tools/perception',
  'api-panel':'tools/api','evidence-panel':'tools/diagnostics'
});
const routes = {
  'desk/evidence':['run-evidence','Run evidence & summary'], safety:['recovery-panel','Device recovery'],
  manual:['recovery-panel','Manual control'],
  'manual/position':['observe-panel','Position & measure'], 'history/records':['history-panel','Manage saved records'],
  'hardware/poses':['exp-fixed-initial','Starting poses'], 'library/profiles':['exp-settings','Model profiles'],
  'library/references':['exp-skills-card','Reference libraries'], 'library/presets':['preset-editor','Task presets'],
  'tools/cap':['cap-panel','CaP tasks'], 'tools/planning':['motion-panel','Pose & planning'],
  'tools/perception':['perception-panel','Perception'], 'tools/api':['api-panel','API explorer'],
  'tools/diagnostics':['evidence-panel','Diagnostics']
};
export const toolTitle = path => routes[path]?.[1];
const script = src => new Promise((resolve,reject)=>{
  const tag=document.createElement('script');tag.src=src;tag.onload=resolve;
  tag.onerror=()=>reject(Error('Station controls could not load. Open the page again to retry.'));document.body.append(tag);
});
let loading, revision=0;
const loadedScripts=new Set();
export async function mountControls(path){
  const root=document.getElementById('station-widgets'); if(!root)return;
  const ticket=++revision, target=routes[path]?.[0];
  root.hidden=true;root.dataset.route="";
  root.querySelectorAll('.page-panel').forEach(p=>p.hidden=true);
  if(!target) {document.dispatchEvent(new Event('station-visibility'));return;}
  if(!loading) loading=(async()=>{
    const evidence=document.getElementById('run-evidence');
    for(const id of ['exp-summary-card','exp-prompt-card','exp-initial-card','exp-trail-card'])
      evidence.append(document.getElementById(id));
    const fixed=document.querySelector('#exp-fixed-initial .exp-fold-body');
    for(const id of ['exp-next-position-save','exp-next-position'])fixed.append(document.getElementById(id));

    for(const src of ['/cap-chat.js','/hardware.js','/experiment.js']) if(!loadedScripts.has(src)){await script(src);loadedScripts.add(src);}
  })();
  try {await loading;}catch(e){
    loading=null;
    if(ticket===revision){root.hidden=false;document.getElementById('station-load-error').textContent=e.message;}return;
  }
  if(ticket!==revision)return;
  document.getElementById('station-load-error').textContent='';
  root.hidden=false;root.dataset.route=path;
  const el=document.getElementById(target), panel=el.closest('.page-panel');
  if(panel)panel.hidden=false;
  const setup=document.getElementById('setup-panel');
  for(const child of setup.children) if(child.tagName==='DETAILS'){
    child.hidden=panel===setup && child!==el;
    if(child===el)child.open=true;
  }
  if(target==='history-panel')document.getElementById('exp-records-card').open=true;
  document.dispatchEvent(new CustomEvent('studio-panel',{detail:panel?.id||'manual'}));
  document.dispatchEvent(new Event('station-visibility'));
}
