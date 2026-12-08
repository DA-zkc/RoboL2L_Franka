const { chromium } = require("playwright"),
  assert = require("node:assert/strict"),
  { spawn } = require("node:child_process"),
  readline = require("node:readline"),
  fs = require("node:fs");
const root = require("node:path").resolve(__dirname, "../.."),
  child = spawn(
    process.env.STUDIO_PYTHON || "python3",
    ["-B", "studio_preview/tests/fixture.py"],
    {
      cwd: root,
      env: { ...process.env, PYTHONPATH: "." },
      stdio: ["pipe", "pipe", "inherit"],
    },
  );
(async () => {
  let browser;
  try {
    const [native, preview] = await new Promise((ok, no) => {
      readline
        .createInterface({ input: child.stdout })
        .once("line", (l) => ok(JSON.parse(l)));
      child.once("exit", (c) => no(Error("fixture exited " + c)));
    });
    const base = "http://127.0.0.1:" + preview,
      op = "http://127.0.0.1:" + native;
    for (const meth of ["POST", "PUT", "PATCH", "DELETE"])
      for (const endpoint of [
        "/api/hardware/experiment/start",
        "/api/hardware/page/open",
        "/api/status",
      ])
        assert.equal(
          (await fetch(base + endpoint, { method: meth })).status,
          405,
        );
    assert.equal(
      (await fetch(base + "/api/hardware/device-reading")).status,
      404,
    );
    browser = await chromium.launch({ headless: true });
    await require("./end-without-desk.cjs")(browser,op);
    if(process.argv.includes("--end-only")){
      await require("./active-desk.cjs")(browser,base);
      console.log("PASS · End with disconnected Desk control and read-only preview.");
      return;
    }
    await require("./desk-login.cjs")(browser, op);
    if(process.argv.includes("--desk-only")){
      console.log("PASS · Desk login, grant, multiple tabs, lost registration replies, reload and FCI continuity.");
      return;
    }
    if(process.env.STUDIO_SCREENSHOTS)fs.mkdirSync(process.env.STUDIO_SCREENSHOTS,{recursive:true});
    await require("./active-desk.cjs")(browser,base);
    const p = await browser.newPage(),
      errors = [],
      writes = [];
    p.on("pageerror", (e) => {errors.push(e.message);console.error("Browser error",e.message);});
    p.on("request", (r) => {
      if (r.method() !== "GET") writes.push(new URL(r.url()).pathname);
    });
    await p.route("**/*", (r) => {
      const u = new URL(r.request().url());
      return [op, base].includes(u.origin) || u.protocol === "blob:"
        ? r.continue()
        : r.abort();
    });
    const cameraIds = ["frame-global", "frame-wrist"];
    const waitForBothViews = () => p.waitForFunction(ids => ids.every(id => {
      const img = document.getElementById(id);
      return img && !img.hidden && img.complete && img.naturalWidth > 0;
    }), cameraIds);
    // A running older server may still have the prior asset list.
    for (const file of ["controls.mjs", "maintenance.mjs"])
      await p.route("**/" + file, r => r.fulfill({status: 404, body: ""}));
    await p.goto(base + "/#calibration");
    await p.locator('#nav a[href="#calibration"][aria-current="page"]').waitFor();
    await waitForBothViews();
    for (const file of ["controls.mjs", "maintenance.mjs"]) await p.unroute("**/" + file);
    for (const w of [1440, 820, 390, 320]) {
      await p.setViewportSize({ width: w, height: w < 500 ? 844 : 940 });
      await p.goto(base);
      await p.waitForFunction(
        () =>
          document.querySelector("#connection")?.textContent ===
          "Software fixture",
      );
      for (const room of [
        "desk",
        "manual",
        "history",
        "hardware",
        "desk-connection",
        "calibration",
        "safety",
        "library",
        "tools",
        "guide",
      ]) {
        await p.evaluate((h) => (location.hash = h), room);
        await p.waitForFunction(() =>
          document.title.endsWith(" · Franka Studio"),
        );
        if (room === "calibration") {
          await waitForBothViews();
          const [global, wrist] = await Promise.all(cameraIds.map(id =>
            p.locator("#" + id).boundingBox()));
          if (w === 1440) assert.equal(global.y, wrist.y);
          if (w <= 390) assert.ok(global.y + global.height <= wrist.y);
        }
        assert.ok(await p.locator("h1").isVisible());
        assert.ok(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
          "overflow at " + w + "/" + room,
        );
        assert.ok(
          !/[\u4e00-\u9fff]/.test(await p.locator("body").innerText()),
          "untranslated fixture copy " + room,
        );
      }
      await p.evaluate(() => (location.hash = "desk"));
      const cmdShape = await p.locator(".draft-actions > *").evaluateAll(els=>els.map(el=>{
        const c=getComputedStyle(el),r=el.getBoundingClientRect();
        return [c.borderTopWidth,c.borderRadius,c.fontSize,c.fontWeight,c.paddingBlockStart,c.paddingInlineStart,r.width,r.height,r.top,r.left];
      }));
      assert.equal(cmdShape.length,6);
      for(const shape of cmdShape){
        assert.deepEqual(shape.slice(0,6),["1px","8px","14px","650","8px","12px"]);
        assert.ok(shape[7]>=41 && Math.abs(shape[6]-cmdShape[0][6])<=1);
      }
      const notes=await p.locator(".draft-notes small").evaluateAll(els=>els.filter(e=>e.textContent).map(e=>{const r=e.getBoundingClientRect();return [r.top,r.bottom]}));
      assert.ok(notes.length>=2 && notes.every(([top,bottom],i)=>bottom>top && (!i || top>notes[i-1][1])));
      await p.locator("[data-draft=goal]").fill("Inspect the cube.");
      await p
        .locator("[data-draft=criteria]")
        .fill("Record its observed state.");
      await p.locator('[data-camera="wrist"]').click();
      await p.locator("#channel").selectOption("depth");
      await p.locator("#frame").waitFor({state:"visible"});
      const workcellLayout = () => p.evaluate(() =>
        [".deskline > .camera", ".camtools", ".deskline .screen", "#frame", ".camfoot"].map(sel => {
          const r = document.querySelector(sel).getBoundingClientRect();
          return [r.x + scrollX, r.y + scrollY, r.width, r.height];
        }));
      const initialLayout = await workcellLayout();
      await p.locator("[data-meta=with]").click();
      await p.locator("[data-draft=lib]").selectOption("Example reference");
      assert.deepEqual(await workcellLayout(), initialLayout, "With Meta moved or resized the workcell at " + w);
      await p.locator("[data-draft=speed]").fill("0.08");
      await p.locator("[data-meta=without]").click();
      assert.equal(await p.locator("[data-draft=speed]").inputValue(), "0.08");
      assert.equal(await p.locator("[data-draft=lib]").count(), 0);
      assert.deepEqual(await workcellLayout(), initialLayout, "Without Meta moved or resized the workcell at " + w);
      assert.equal(await p.locator('[data-camera="wrist"]').getAttribute("aria-pressed"), "true");
      assert.equal(await p.locator("#channel").inputValue(), "depth");
      await p.locator('[data-camera="global"]').click();
      await p.locator("#channel").selectOption("rgb");
      await p.locator("[data-review]").click();
      assert.ok(
        await p
          .locator("[data-run-action=start]")
          .isDisabled(),
      );
      await p.locator("[data-close]").first().click();
      if (process.env.STUDIO_SCREENSHOTS && [390, 1440].includes(w)) {
        fs.mkdirSync(process.env.STUDIO_SCREENSHOTS, { recursive: true });
        await p.locator("#frame").waitFor({ state: "visible" });
        await p.evaluate(() => window.scrollTo(0, 0));
        await p.locator(".draft-actions").screenshot({path:process.env.STUDIO_SCREENSHOTS+"/actions-"+w+".png"});
        await p.evaluate(()=>window.scrollTo(0,0));
        await p.screenshot({
          path: process.env.STUDIO_SCREENSHOTS + "/desk-" + w + ".png",
        });
      }
    }
    await p.getByRole("button",{name:"View all cameras"}).click();
    await p.locator("#grid-global").waitFor({state:"visible"});
    await p.locator("#grid-wrist").waitFor({state:"visible"});
    await p.locator("[data-close]").first().click();
    await p.evaluate(() => (location.hash = "calibration"));
    await waitForBothViews();
    const wristRgb = "**/api/frame?camera=wrist&channel=rgb";
    await p.route(wristRgb, r => r.fulfill({status: 503, body: ""}));
    await p.waitForFunction(() => document.querySelector("#frame-wrist").hidden &&
      document.querySelector("#frame-wrist-note").innerText.includes("Retrying"));
    const lastGlobal = await p.locator("#frame-global").getAttribute("src");
    await p.waitForFunction(old => {
      const img = document.querySelector("#frame-global");
      return !img.hidden && img.src !== old && img.naturalWidth > 0;
    }, lastGlobal);
    await p.unroute(wristRgb);
    await waitForBothViews();
    await p.evaluate(() => (location.hash = "history"));
    await p.locator("[data-run]").first().click();
    await p.getByRole("button",{name:"Timeline",exact:true}).click();
    await p.getByRole("heading",{name:"Stage history"}).waitFor();
    await p.getByRole("button",{name:"Initial scene",exact:true}).click();
    await p.getByText("Frozen reset target",{exact:true}).waitFor();
    await p.getByRole("button",{name:"Agent input",exact:true}).click();
    assert.ok(await p.evaluate(async()=>{
      const {openRunArchive}=await import("/archived-input.mjs"),zip=await openRunArchive("demo-001");
      return (await zip.request(zip.ids[0])).messages[0].content.includes("fixture prompt");
    }),"Earlier Runtime archive reader");
    await p.getByRole("button",{name:"Browse recorded requests"}).click();
    await p.locator("[data-request]").first().click();
    await p.waitForFunction(()=>document.querySelector("#modal-body pre")?.innerText.includes("fixture prompt"));
    await p.locator("[data-close]").first().click();
    await p.getByRole("button",{name:"Outcome & export"}).click();
    await p.getByText("Independent physical success",{exact:true}).waitFor();
    await p.getByRole("button",{name:"Versions & code"}).click();
    await p.getByRole("button",{name:"Play recording",exact:true}).click();
    await p.waitForFunction(()=>document.querySelector("#log video")?.currentTime>0);
    await p.locator("#log video").evaluate(v=>{v.pause();v.currentTime=1.5;});
    await p.waitForFunction(()=>{const v=document.querySelector("#log video");return v && !v.seeking && v.currentTime>=1.49;});
    const url=await p.locator("#log video").getAttribute("src");
    assert.equal((await fetch(base+url,{headers:{Range:"bytes=0-31"}})).status,206);
    await p.getByRole("button",{name:"View execution trace"}).click();
    await p.locator("[data-call]").click();
    await p.waitForFunction(() =>
      document
        .querySelector("#modal-body pre")
        ?.innerText.includes("demo-call"),
    );
    await p.locator("[data-close]").first().click();
    const zip = await fetch(base + "/api/export?id=demo-001");
    assert.equal(zip.headers.get("content-type"), "application/zip");
    assert.equal(
      Buffer.from(await zip.arrayBuffer())
        .subarray(0, 2)
        .toString(),
      "PK",
    );
    await p.route("**/api/status", (r) =>
      r.fulfill({ status: 409, json: { error: "busy" } }),
    );
    await p.evaluate(() => (location.hash = "safety"));
    await p.waitForFunction(() =>
      document.querySelector("#body")?.innerText.includes("Station busy"),
    );
    assert.ok(
      !(await p.locator("#body").innerText()).includes("Controller fault"),
    );
    await p.unroute("**/api/status");
    assert.deepEqual(writes, []);
    await p.setViewportSize({ width: 1440, height: 940 });
    await p.goto(op + "/studio#calibration");
    // The preceding context exercised an abrupt close. If Playwright dropped
    // its pagehide request, a different context must wait out the original
    // 75-second heartbeat deadline, without taking over the old ticket.
    await p.waitForFunction(()=>window.studioLeaseReady?.(),null,{timeout:85000});
    await waitForBothViews();
    await p.evaluate(() => (location.hash = "desk"));

    await p.waitForFunction(
      () =>
        document.querySelector("#connection")?.textContent ===
        "Software fixture",
    );
    await p.waitForFunction(
      () =>
        document
          .querySelector("[data-meta=without]")
          ?.getAttribute("aria-pressed") === "true",
    );
    await p.locator("#task-hand-status").filter({hasText:"Pilot-Mode"}).waitFor();
    assert.ok(await p.getByRole("button",{name:"Open gripper",exact:true}).isDisabled());
    await p.getByRole("navigation").getByRole("link",{name:"Safety & recovery"}).click();
    await p.locator("#exp-desk-controller").waitFor({state:"visible"});
    for(const id of ["exp-desk-acquire","exp-desk-programming","exp-desk-execution"])assert.ok(await p.locator("#"+id).isHidden());
    await p.getByRole("navigation").getByRole("link",{name:"Manual control"}).click();
    await p.locator("#exp-desk-acquire").waitFor({state:"visible"});
    for(const id of ["exp-desk-controller","exp-unlock","exp-desk-recovery"])assert.ok(await p.locator("#"+id).isHidden());
    await p.waitForFunction(()=>document.querySelector("#exp-desk-programming")?.title.includes("Already in Programming"));
    assert.equal(await p.getByRole("navigation").getByRole("link",{name:"Desk connection"}).count(),0);
    assert.equal(await p.getByRole("button",{name:"Programming",exact:true}).count(),1);
    assert.equal(await p.locator("#switch-programming").count(),0);
    const manualShapes=await p.locator("#exp-desk-acquire,#exp-desk-programming,#studio-width-form button").evaluateAll(els=>els.map(el=>{
      const c=getComputedStyle(el);return [c.borderRadius,c.minHeight,c.padding,c.fontSize,c.fontWeight];
    }));
    assert.ok(manualShapes.length>=5 && manualShapes.every(s=>JSON.stringify(s)===JSON.stringify(["8px","41px","8px 12px","14px","650"])));

    assert.equal(await p.locator("#gripper-control").count(),0);
    assert.ok(await p.locator("#studio-width-form button[type=submit]").isDisabled());
    const documentMark=await p.evaluate(()=>window.mergeDocumentMarker=crypto.randomUUID());
    await p.evaluate(()=>location.hash="desk-connection");
    await p.waitForFunction(()=>location.hash==="#manual" && document.querySelector("#station-widgets")?.dataset.route==="manual");
    assert.equal(await p.evaluate(()=>window.mergeDocumentMarker),documentMark);
    await p.waitForFunction(()=>document.querySelector("#exp-desk-title")?.textContent==="No control holder");
    assert.ok(await p.locator("#exp-desk-controller").isDisabled());
    assert.ok(await p.locator("#exp-unlock").isDisabled());
    if(process.env.STUDIO_SCREENSHOTS){
      fs.mkdirSync(process.env.STUDIO_SCREENSHOTS,{recursive:true});await p.screenshot({path:process.env.STUDIO_SCREENSHOTS+"/studio-safety.png"});
    }
    const leaseCount=writes.filter(x=>/\/page\/(open|attach)$/.test(x)).length;
    // Mock-only Desk transition exercises the actual command, state refresh and shared lease.
    p.once("dialog",d=>d.accept());
    const execReceipt=p.waitForResponse(r=>r.url().endsWith("/desk-operation")&&r.request().postDataJSON()?.action==="execution");
    await p.locator("#exp-desk-execution").click();
    assert.equal((await execReceipt).status(),200);
    await p.waitForFunction(()=>document.querySelector("#exp-desk-execution")?.disabled && document.querySelector("#exp-desk-execution").textContent.includes("active"));
    await require("./desk-fci.cjs")(p);
    await p.getByRole("navigation").getByRole("link",{name:"Manual control"}).click();
    await p.waitForFunction(()=>document.querySelector("#studio-width-form button[type=submit]")?.disabled===false);
    assert.ok(!writes.some(x=>x.endsWith("/manual/action")));
    await p.locator("#studio-width").fill("3.2");
    const hand = p.waitForRequest(r=>r.url().endsWith("/manual/action"));
    await p.locator("#studio-width-form button[type=submit]").click();
    assert.equal((await hand).postDataJSON().arguments.position, 0.4);
    await p.waitForFunction(()=>document.querySelector("#manual-receipt")?.textContent.includes("command completed"));
    p.once("dialog",d=>d.accept());
    await p.locator("#exp-desk-programming").click();
    await p.waitForFunction(()=>document.querySelector("#manual-hand-hint")?.textContent.includes("Pilot"));
    assert.ok(await p.locator("#studio-width-form button[type=submit]").isDisabled());
    assert.match(await p.locator("#manual-hand-hint").innerText(),/Pilot/);
    assert.equal(await p.locator("#exp-desk-title").textContent(),"Studio holds control");
    assert.equal(writes.filter(x=>x.endsWith("/manual/action")).length,1);
    await p.getByRole("navigation").getByRole("link",{name:"Manual control"}).click();
    p.once("dialog",d=>d.accept());
    await p.locator("#exp-desk-execution").click();
    await p.waitForFunction(()=>document.querySelector("#exp-desk-execution")?.textContent.includes("active"));
    assert.equal(writes.filter(x=>/\/page\/(open|attach)$/.test(x)).length,leaseCount);
    await p.getByRole("navigation").getByRole("link",{name:"Experiment desk"}).click();
    assert.ok(!writes.some((x) => x.includes("experiment/start")));
    // With an empty draft, a paused station and inactive FCI, Reset stays clickable.
    // The click must read the current condition and never submit a blocked return.
    let paused=true;
    await p.route("**/api/status",async r=>{
      const response=await r.fetch(),data=await response.json();
      Object.assign(data.capabilities,{synthetic:false,paused});
      await r.fulfill({response,json:data});
    });
    await p.route("**/api/hardware/desk-operation",async r=>{
      assert.equal(r.request().postDataJSON().action,"status");
      const response=await r.fetch(),data=await response.json();
      Object.assign(data.state,{has_control:true,start_blocker:"desk_fci_inactive"});
      await r.fulfill({response,json:data});
    });
    try {
      await p.waitForFunction(()=>document.querySelector("#start-hint")?.textContent.includes("Enable FCI"));
      assert.ok(await p.locator('[data-run-action="start"]').isDisabled());
      for(const [message,destination] of [["Inspect Safety & recovery","safety"],["Enable FCI","manual"]]){
        await p.locator("[data-idle-reset]").click();
        await p.locator('#details a[href="#'+destination+'"]').waitFor();
        assert.ok((await p.locator("#details").innerText()).includes(message));
        await p.locator("[data-close]").first().click();
        paused=false;
      }
      assert.ok(!writes.some(x=>x.endsWith("/experiment/idle-reset")));
    } finally {
      await p.unroute("**/api/status");
      await p.unroute("**/api/hardware/desk-operation");
    }
    await p.waitForFunction(()=>document.querySelector('[data-idle-reset]')?.disabled===false);
    p.once("dialog",d=>d.accept());
    const standalone=p.waitForResponse(r=>r.url().endsWith("/experiment/idle-reset"));
    await p.locator("[data-idle-reset]").click();
    assert.equal((await standalone).status(),202);
    await p.getByRole("heading",{name:"Reset complete"}).waitFor();
    await p.locator("[data-close]").first().click();
    await p.locator("[data-draft=goal]").fill("Read fixture state");
    await p.locator("[data-draft=criteria]").fill("A state receipt exists");
    await p.locator("[data-review]").click();
    await p.getByText('Record camera video',{exact:true}).click();
    await p.locator('[data-check=recordGlobalDepth]').check();
    await p.getByRole("button",{name:"Done",exact:true}).click();
    await p.evaluate(()=>window.cameraBeforeStart=document.querySelector("#frame"));
    const start = p.getByRole("button", {
      name: "Start experiment",
      exact: true,
    });
    assert.ok(await start.isEnabled());
    assert.ok(await start.evaluate(b=>{
      const probe=document.createElement("span");probe.style.color="var(--forest)";b.append(probe);
      const matches=getComputedStyle(b).backgroundColor===getComputedStyle(probe).color;probe.remove();return matches;
    }));
    if(process.env.STUDIO_SCREENSHOTS) await p.locator(".draft-actions").screenshot({path:process.env.STUDIO_SCREENSHOTS+"/actions-operator.png"});
    await require("./start-preflight.cjs")(p,op);
    p.on("dialog", (d) =>
      d.type() === "prompt"
        ? d.accept("Scene restored in software")
        : d.accept(),
    );
    const response = p.waitForResponse(
      (r) => r.url() === op + "/api/hardware/experiment/start",
    );
    await start.click();
    const receipt = await response;
    assert.equal(receipt.status(), 202, await receipt.text());
    assert.deepEqual(receipt.request().postDataJSON().record_cameras,["global:depth"]);
    await p.getByRole("heading",{name:"Reviewing",exact:true}).waitFor();
    const reviewButton=p.locator("[data-run-action=return]");
    const reviewJobs=[];
    p.on("request",r=>{if(r.url().endsWith("/experiment/review-action"))reviewJobs.push(r.postDataJSON());});
    assert.equal(await p.locator("[data-run-action=confirm-reset]").count(),0);
    await p.getByRole("button",{name:"Open gripper",exact:true}).click();
    await p.locator("#task-hand-status").filter({hasText:"Gripper command completed"}).waitFor();
    assert.ok(await p.evaluate(()=>window.cameraBeforeStart===document.querySelector("#frame")));
    await p.getByRole("button",{name:"Correct the scene"}).click();
    await p.locator('[data-hand-cm="0"]').click();
    await p.locator("#manual-receipt").filter({hasText:"Gripper command completed"}).waitFor();
    await p.locator("#studio-width").fill("2.4");
    await p.locator("#studio-width-form button[type=submit]").click();
    await p.locator("#manual-receipt").filter({hasText:"Gripper command completed"}).waitFor();
    await p.getByRole("link",{name:"Move robot"}).click();
    await p.locator("#move-x").fill("2");
    const moveAccepted=p.waitForResponse(r=>r.url().endsWith("/experiment/review-action") && r.request().postDataJSON().action==="move");
    await p.locator("#move-offset").click();
    const moveResponse=await moveAccepted;
    assert.equal(moveResponse.status(),202,await moveResponse.text());
    await p.locator("#action-result").filter({hasText:"Move completed"}).waitFor();
    await p.evaluate(()=>location.hash="desk");
    await reviewButton.click();
    await p.getByRole("heading",{name:"Reset complete"}).waitFor();
    await p.locator("[data-close]").first().click();
    assert.deepEqual(reviewJobs.map(job=>job.action),["open-gripper","gripper","gripper","move","reset"]);
    assert.ok(reviewJobs.every(job=>job.review_token===reviewJobs[0].review_token && job.review_token));
    assert.deepEqual(reviewJobs.slice(1,3).map(job=>job.arguments.position),[0,.3]);
    assert.ok(await p.getByRole("heading",{name:"Reviewing",exact:true}).isVisible());
    child.stdin.write("finish-review\n");
    await p.waitForFunction(
      () =>
        document.querySelector("[data-run-action=confirm-reset]") &&
        !document.querySelector("[data-run-action=confirm-reset]").disabled,
    );
    // Release a held object from the post-execution desk, without starting a return or dispatch.
    const beforeOpen=writes.length;
    const handRequest=p.waitForResponse(r=>r.url()===op+"/api/hardware/manual/action");
    // Hold the mock request until both reset controls and a second open are locked.
    let release;
    const hold=new Promise(resolve=>{release=resolve;});
    await p.route("**/api/hardware/manual/action",async route=>{await hold;await route.continue();},{times:1});
    const sent=p.waitForRequest(r=>r.url()===op+"/api/hardware/manual/action");
    await p.getByRole("button",{name:"Open gripper",exact:true}).click();
    try{
      await sent;
      for(const selector of ["[data-task-open]","[data-run-action=return]","[data-run-action=confirm-reset]"])
        assert.ok(await p.locator(selector).isDisabled());
    }finally{release();}
    const handResponse=await handRequest;
    assert.equal(handResponse.status(),202);
    assert.deepEqual(handResponse.request().postDataJSON().arguments,{position:1});
    await p.locator("#task-hand-status").filter({hasText:"Gripper command completed"}).waitFor();
    const afterOpen=writes.slice(beforeOpen);
    assert.equal(afterOpen.filter(x=>x.endsWith("/manual/action")).length,1);
    assert.ok(!afterOpen.some(x=>x.includes("/experiment/")));
    const reset = p.waitForResponse(
      (r) => r.url() === op + "/api/hardware/experiment/confirm-reset",
    );
    await p.locator("[data-run-action=confirm-reset]").click();
    assert.equal((await reset).status(), 202);
    await p.getByRole("heading",{name:"Generating",exact:true}).waitFor();
    const end=p.waitForResponse(r=>r.url().endsWith("/experiment/end"));
    await p.locator("[data-run-action=end]").click();
    assert.equal((await end).status(),200);
    await p.getByRole("heading",{name:"New experiment",exact:true}).waitFor();
    await p.goto(op+'/hardware?lang=en#gripper-control');
    await p.locator('#studio-width-form').waitFor({state:'visible'});
    assert.equal(new URL(p.url()).pathname,'/studio');
    assert.equal(await p.locator('#studio-width-form button[type=submit]').innerText(),'Set');
    assert.equal(await p.locator('[data-hand-cm="0"]').innerText(),'Close');
    const shell=await p.evaluate(()=>{window.documentMarker=Math.random();return window.documentMarker;});
    for(const width of [1440,390,320]){
      await p.setViewportSize({width,height:900});
      for(const route of ['desk/evidence','safety','manual','manual/position','hardware/poses','library/profiles','library/references','library/presets','tools/cap','tools/planning','tools/perception','tools/api','tools/diagnostics','history/records']){
        await p.evaluate(route=>location.hash=route,route);
        await p.waitForFunction(()=>document.querySelector('#station-widgets')?.dataset.route===location.hash.slice(1)&&!document.querySelector('#station-widgets').hidden);
        const text=await p.locator('body').innerText();
        assert.ok(!/[\u3400-\u9fff]/u.test(text),'Untranslated operator controls: '+route+' '+text.match(/.{0,50}[\u3400-\u9fff].{0,40}/u)?.[0]);
        assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Overflow '+width+' '+route);
        assert.equal(await p.evaluate(()=>window.documentMarker),shell);
      }
    }
    await p.goto(op+'/hardware?lang=en#recovery-panel');
    await p.locator('#exp-desk-controller').waitFor({state:'visible'});
    assert.equal(new URL(p.url()).hash,'#safety');
    assert.deepEqual(errors, []);
    console.log(
      "PASS · four widths, merged Manual control, legacy bookmarks, English fixture, draft, trace, export, busy, server write denial, native Mock start and explicit reset.",
    );
  } catch(error){
    const current=browser?.contexts().flatMap(c=>c.pages()).at(-1);
    if(current)console.error('Fixture page at failure',current.url(),(await current.locator('body').innerText()).slice(0,3500));
    throw error;
  } finally {
    if (browser) await browser.close();
    child.stdin.end();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
