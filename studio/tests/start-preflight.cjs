// Advertise physical Desk fields on the disposable Mock Runtime. No physical endpoint is contacted.
const assert=require("node:assert/strict");
module.exports=async (p,op)=>{
  let inactive=false,starts=0;
  const status="**/api/status", desk="**/api/hardware/desk-operation", start="**/api/hardware/experiment/start";
  await p.route(status,async route=>{
    const response=await route.fetch(), data=await response.json();
    data.capabilities.synthetic=false;
    await route.fulfill({response,json:data});
  });
  await p.route(desk,async route=>{
    if(route.request().postDataJSON().action!=="status")return route.abort();
    const response=await route.fetch(),data=await response.json();
    Object.assign(data.state,{fci:inactive?"Inactive":"Active", start_blocker:inactive?"desk_fci_inactive":null});
    await route.fulfill({response,json:data});
  });
  await p.route(start,r=>{starts++;return r.abort();});
  try{
    await p.waitForFunction(()=>document.querySelector("#connection")?.textContent==="Operator console" &&
      document.querySelector('[data-run-action="start"]')?.disabled===false);
    p.once("dialog",async d=>{inactive=true;await d.accept();});
    await p.locator('[data-run-action="start"]').click();
    await p.locator("#details").getByRole("link",{name:/Manual control/}).waitFor();
    assert.match(await p.locator("#details").innerText(),/Enable FCI/);
    assert.equal(starts,0);
    await p.keyboard.press("Escape");
  }finally{await p.unroute(start);await p.unroute(desk);await p.unroute(status);}
  await p.waitForFunction(()=>document.querySelector("#connection")?.textContent==="Software fixture" &&
    document.querySelector('[data-run-action="start"]')?.disabled===false);
};
