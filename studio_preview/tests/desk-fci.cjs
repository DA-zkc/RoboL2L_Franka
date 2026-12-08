// Exercise the separate Enable FCI button on the disposable Mock Runtime.
const assert=require("node:assert/strict");
module.exports=async function checkEnableFci(page){
  const desk="**/api/hardware/desk-operation", runtime="**/api/hardware/state";
  let inactive=true, busy=false, commandCount=0, checks=0, clicked=false;
  const deskRoute=async route=>{
    const action=route.request().postDataJSON().action;
    if(action==="enable_fci"){commandCount++;inactive=false;return route.continue();}
    if(action!=="status" || !inactive)return route.continue();
    const response=await route.fetch(), data=await response.json();
    data.state.fci="Inactive";
    // Reproduce a status poll observing the lease held by this very Desk read.
    if(clicked)await page.evaluate(()=>{state.capabilities.busy=true;});
    return route.fulfill({response,json:data});
  };
  const stateRoute=async route=>{
    if(!clicked || route.request().headers()["x-status-poll"])return route.continue();
    const response=await route.fetch(), data=await response.json();
    data.capabilities.busy=busy;checks++;
    return route.fulfill({response,json:data});
  };
  await page.route(desk,deskRoute);await page.route(runtime,stateRoute);
  const button=page.locator("#exp-desk-execution");
  try{
    await page.waitForFunction(()=>document.querySelector("#exp-desk-execution")?.textContent==="Enable FCI");
    for(const occupied of [true,false]){
      busy=occupied;
      page.once("dialog",async dialog=>{clicked=true;await dialog.accept();});
      await button.click();
      if(occupied){
        await page.waitForFunction(()=>document.querySelector("#exp-unlock-result")?.textContent.includes("Runtime is in use"));
        assert.equal(commandCount,0);
      }else{
        await page.waitForFunction(()=>document.querySelector("#exp-desk-execution")?.textContent.includes("active"));
        assert.equal(commandCount,1);
      }
      clicked=false;
    }
    assert.ok(checks>=2);
  }finally{await page.unroute(desk,deskRoute);await page.unroute(runtime,stateRoute);}
};
