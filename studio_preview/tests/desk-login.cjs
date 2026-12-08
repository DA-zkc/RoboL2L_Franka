// Use the fixture's operator HTML. All Desk, session and hardware responses below are synthetic.
const assert = require("node:assert/strict");
module.exports = async function checkDeskLogin(browser, op) {
  const ctx = await browser.newContext({serviceWorkers:"block"});
  await ctx.addInitScript(()=>{
    const send=window.fetch.bind(window);
    window.fetch=(url,init)=>{
      if(String(url)==="/api/hardware/page/live"){
        const stream=new AbortController();
        window.cutTestStream=()=>stream.abort();
        return send(url,{...init,signal:AbortSignal.any([init.signal,stream.signal])});
      }
      return send(url,init);
    };
  });
  const owner = (await ctx.request.get(op+"/api/hardware/session")).headers()["x-runtime-id"];
  const {job_generation:generation} = await (await ctx.request.get(op+"/api/hardware/state")).json();
  let signedIn = false, owned = false, grant = false, missBootstrap = false, holdAttach = true;
  const lost=new Map(), retried=new Set(); // Drop one committed reply of each kind.
  let mode="Execution", fci="Active";
  const writes = [], pages = new Set();
  await ctx.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url()), path = url.pathname;
    if (url.origin !== op) return route.abort();
    if (!path.startsWith("/api/")) return req.method()==="GET" ? route.continue() : route.abort();
    const headers = {"X-Runtime-Id":owner};
    const body = req.method()==="POST" ? req.postDataJSON() : {};
    let json = {};
    if (path === "/api/hardware/session") {
      if(missBootstrap){missBootstrap=false;return route.abort();}
      json={monitor_control_page:true,page_handoff:true,page_registration_retry:true};
    }
    else if (path === "/api/status") json={owner,sampled:Date.now()/1000, generation, capabilities:{synthetic:false}, experiment:{status:"idle"}};
    else if (path.startsWith("/api/hardware/page/")) {
      // Keepalive requests during unload are not reliably intercepted by Playwright.
      // Use real page leases and the disconnect watcher on this disposable mock server.
      if (path.endsWith("/attach") || path.endsWith("/resume")) {
        if(holdAttach) return route.fulfill({headers,status:409,json:{error:"panel_release_pending"}});
        const response = await route.fetch();
        const result=await response.json();
        assert.equal(response.status(),200,JSON.stringify(result));
        pages.add(result.page);
        if (!lost.has(path)) {
          lost.set(path,{request:body.request_id,page:result.page});
          return route.abort(); // Server has committed, browser has not received the key.
        }
        if(!retried.has(path)){
          assert.equal(body.request_id,lost.get(path).request);
          assert.equal(result.page,lost.get(path).page);
          retried.add(path);
        }
        return route.fulfill({response});
      }
      return route.continue();
    }
    else if (path === "/api/hardware/desk-credentials") {
      assert.ok(pages.has(req.headers()["x-control-page"]));
      signedIn = body.password==="fixture-only";
      writes.push("sign-in"); json={configured:true};
    } else if (path === "/api/hardware/desk-operation" && body.action==="status") {
      assert.equal(req.headers()["x-control-page"],undefined);
      json = signedIn ? {ok:true,state:{operating_mode:mode,has_control:owned,brake_state:"Unlocked",fci,recovery:null,control_status:owned?"this_session":"unowned"}} :
        {ok:false,error:writes.length?"desk_authentication_failed":"desk_credentials_missing"};
    } else if (path === "/api/hardware/desk-operation" && body.action==="acquire") {
      assert.ok(pages.has(req.headers()["x-control-page"]));
      assert.equal(body.confirmed,true); writes.push("acquire");
      owned = grant; json={ok:grant};
    } else if (req.method()==="GET" && path.startsWith("/api/hardware/"))return route.continue();
    else if (req.method()!=="GET") {writes.push("unexpected "+path);return route.abort();}
    return route.fulfill({headers,json});
  });
  const submit = async (p,password) => {
    await p.locator('#desk-sign-in input[name=username]').fill("fixture-user");
    await p.locator('#desk-sign-in input[name=password]').fill(password);
    await p.getByRole("button",{name:"Sign in",exact:true}).click();
  };
  try {
    const p = await ctx.newPage();await p.goto(op+"/studio#manual");
    const entry=p.getByRole("button",{name:"Sign in to Desk",exact:true});
    await entry.waitFor();
    await p.waitForFunction(()=>!document.querySelector("[data-desk-login]").disabled);
    for(const width of [1440,390,320]){
      await p.setViewportSize({width,height:850});
      const bounds=await entry.boundingBox(), next=await p.locator(".manual-tools a").boundingBox();
      assert.ok(bounds.height>=41 && bounds.y+bounds.height<850 && bounds.x>=0 && bounds.x+bounds.width<=width);
      assert.ok(next.x>=bounds.x+bounds.width || next.y>=bounds.y+bounds.height);
      assert.ok(await entry.evaluate(b=>{
        const style=getComputedStyle(b), probe=document.createElement("span");
        probe.style.color="var(--forest)";b.append(probe);
        const forest=getComputedStyle(probe).color;probe.remove();
        return style.backgroundColor===forest && style.color==="rgb(255, 255, 255)";
      }));
      if(process.env.STUDIO_SCREENSHOTS){
        require("fs").mkdirSync(process.env.STUDIO_SCREENSHOTS,{recursive:true});
        await p.screenshot({path:process.env.STUDIO_SCREENSHOTS+"/desk-sign-in-"+width+".png"});
      }
    }
    await p.setViewportSize({width:1280,height:850});
    assert.equal(await p.locator("#desk-sign-in").count(),0);
    assert.equal(await p.evaluate(()=>window.studioLeaseReady()),false);
    const status=p.waitForResponse(r=>r.url()===op+"/api/hardware/desk-operation" && r.request().postDataJSON()?.action==="status");
    await p.locator("#exp-desk-status").click();
    assert.equal((await status).status(),200);
    await p.locator("#exp-desk-title").filter({hasText:"Desk sign-in required"}).waitFor();
    assert.ok(await p.locator("#exp-desk-acquire").isDisabled());
    await entry.focus();await p.keyboard.press("Enter");
    await p.locator("#desk-sign-in").waitFor();assert.deepEqual(writes,[]);
    await submit(p,"fixture-only");
    await p.locator("#desk-login-result").filter({hasText:"No credentials sent"}).waitFor();
    assert.deepEqual(writes,[]);
    holdAttach=false;
    await submit(p,"invalid-fixture");
    await p.getByText(/Desk rejected the sign-in/).first().waitFor();
    assert.deepEqual(writes,["sign-in"]);
    await submit(p,"fixture-only");
    await p.getByRole("heading",{name:"Signed in to Desk"}).waitFor();
    assert.deepEqual(writes,["sign-in","sign-in"]);
    await p.keyboard.press("Escape");
    await p.locator("#exp-desk-acquire").click();
    await p.locator("#exp-desk-grant-close").click();
    assert.deepEqual(writes,["sign-in","sign-in","acquire"]);
    grant = true;
    await p.locator("#exp-desk-acquire").click();
    await p.waitForFunction(()=>document.querySelector("#exp-desk-title")?.textContent==="Studio holds control");
    const second = await ctx.newPage();await second.goto(op+"/studio#hardware");
    await second.getByRole("navigation").getByRole("link",{name:"Manual control"}).click();
    await second.getByRole("button",{name:"Switch Desk account",exact:true}).click();
    await second.locator("#desk-sign-in").waitFor();
    await submit(second,"fixture-only");
    await second.getByRole("heading",{name:"Signed in to Desk"}).waitFor();
    assert.deepEqual(writes,["sign-in","sign-in","acquire","acquire","sign-in"]);
    const [firstKey,secondKey]=[...pages];
    assert.equal(pages.size,2);
    const pulse=async key => (await ctx.request.post(op+"/api/hardware/page/pulse",{
      headers:{"X-Console-Request":"1","X-Runtime-Id":owner},data:{page:key}
    })).status();
    async function checkClosed(key){
      for(let i=0;i<40;i++){
        if(await pulse(key)===409)return;
        await new Promise(resolve=>setTimeout(resolve,100));
      }
      assert.fail("Closed tab still holds a live page lease");
    }
    await second.close();await checkClosed(secondKey);
    assert.equal(await pulse(firstKey),200);
    const resume=p.waitForResponse(r=>r.url()===op+"/api/hardware/page/resume");
    missBootstrap=true;
    await p.reload();
    const replacement=await resume;
    assert.equal(replacement.status(),200);
    const refreshed=(await replacement.json()).page;
    assert.notEqual(refreshed,firstKey);
    await checkClosed(firstKey);
    assert.equal(await pulse(refreshed),200);
    assert.deepEqual(writes,["sign-in","sign-in","acquire","acquire","sign-in"]);
    await p.waitForFunction(()=>typeof window.cutTestStream==="function");
    const afterDrop=p.waitForResponse(r=>r.url()===op+"/api/hardware/page/resume");
    await p.evaluate(()=>window.cutTestStream());
    const repaired=await afterDrop;
    assert.equal(repaired.status(),200);
    const repairedKey=(await repaired.json()).page;
    assert.notEqual(repairedKey,refreshed);
    await checkClosed(refreshed);
    assert.equal(await pulse(repairedKey),200);
    assert.equal(retried.size,2);
    await p.locator("#exp-desk-status").click();
    await p.getByRole("button",{name:"In Execution · FCI active"}).waitFor();
    // External Desk transitions must update the current controls without Studio
    // attempting to restore FCI, mode or ownership.
    for (const [externalMode,externalFci,label,disabled] of [
      ["Execution","Inactive","Enable FCI",false],
      ["Programming","Inactive","Execution & enable FCI",false],
      ["Execution","Active","In Execution · FCI active",true],
    ]) {
      mode=externalMode;fci=externalFci;
      await p.waitForFunction(([label,disabled])=>{
        const b=document.querySelector("#exp-desk-execution");
        return b?.textContent===label && b.disabled===disabled;
      },[label,disabled]);
    }
    assert.deepEqual(writes,["sign-in","sign-in","acquire","acquire","sign-in"]);
    await p.close();await checkClosed(repairedKey);
  } finally {await ctx.close();}
};
