// Compatibility reader for older Runtimes. Load only on an explicit evidence click.
const MAX_ZIP=64*1024*1024, MAX_MEMBER=12*1024*1024;
export async function openRunArchive(id,signal){
  if(!/^[A-Za-z0-9_-]{1,96}$/.test(id))throw Error("Invalid run ID.");
  await import("./jszip.js");
  const response=await fetch("/api/export?"+new URLSearchParams({id}),{cache:"no-store",signal});
  const length=Number(response.headers.get("Content-Length"));
  if(!response.ok || !response.headers.get("Content-Type")?.startsWith("application/zip") || !length || length>MAX_ZIP){
    await response.body?.cancel();throw Error("Download the evidence ZIP to inspect this archive offline.");
  }
  const zip=await window.JSZip.loadAsync(await response.arrayBuffer());
  const member=async(name,type)=>{
    const file=zip.file(id+"/"+name);
    if(!file || file.unsafeOriginalName!==id+"/"+name || !(file._data?.uncompressedSize<=MAX_MEMBER))
      throw Error("This entry is unavailable in the browser. Open the evidence ZIP.");
    return file.async(type);
  };
  return {
    ids:Object.keys(zip.files).filter(k=>k.startsWith(id+"/model-requests/")).map(k=>k.slice((id+"/model-requests/").length)).filter(k=>/^[a-f0-9]{32}\.json$/.test(k)).map(k=>k.slice(0,32)),
    async request(key){
      if(!/^[0-9a-f]{32}$/.test(key))throw Error("Invalid request ID.");
      const v=JSON.parse(await member("model-requests/"+key+".json","string"));
      if(v.request_id!==key)throw Error("Request binding mismatch.");
      return v;
    },
    async image(name){
      if(!/^[A-Za-z0-9_-]+\.jpg$/.test(name))throw Error("Invalid image name.");
      return new Blob([await member(name,"uint8array")],{type:"image/jpeg"});
    }
  };
}
