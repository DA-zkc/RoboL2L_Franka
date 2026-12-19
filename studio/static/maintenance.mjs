// Keep calibration writes on the maintenance origin. Never show an unrecognized or old page.
const origins={global:"http://127.0.0.1:8765",wrist:"http://127.0.0.1:8767"};
export function openCalibration(role,host){
  if(!Object.hasOwn(origins,role)||!host)return;
  const origin=origins[role],frame=document.createElement('iframe'),message=document.createElement('p');
  frame.className='maintenance-frame';frame.title=role+' camera calibration';frame.hidden=true;
  frame.src=origin+'/?studio=calibration';message.textContent='Checking the local '+role+' calibration service…';
  host.replaceChildren(message,frame);
  const end=()=>{window.removeEventListener('message',ready);clearTimeout(timeout);};
  const ready=e=>{
    if(e.origin!==origin||e.source!==frame.contentWindow||e.data?.kind!=='franka-calibration-studio'||e.data.version!==1)return;
    end();frame.hidden=false;message.remove();
  };
  const timeout=setTimeout(()=>{end();frame.remove();message.textContent='Calibration service unavailable or incompatible. Finish the experiment and release the station cameras before starting the installed '+role+' calibration service. Then open this tool again.';},3500);
  window.addEventListener('message',ready);
}
