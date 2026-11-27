async function toggle(tab) {
  if (!tab || !Number.isInteger(tab.id)) return;
  try {
    await browser.scripting.insertCSS({target:{tabId:tab.id},files:['player.css'],origin:'USER'});
    await browser.scripting.executeScript({target:{tabId:tab.id},files:['player.js']});
    const results=await browser.scripting.executeScript({target:{tabId:tab.id},
      func:()=>window.__fillBrowserController.toggle()});
    const state=results[0]?.result;
    if(!state||state.error)throw new Error(state?.error||'No player response.');
    await browser.action.setBadgeText({tabId:tab.id,text:''});
    await browser.action.setTitle({tabId:tab.id,title:'Fill browser video (Alt+Shift+V)'});
  } catch(error) {
    await browser.action.setBadgeText({tabId:tab.id,text:'!'});
    await browser.action.setTitle({tabId:tab.id,title:'Fill browser: '+error.message});
  }
}
// The browser does not switch on sites that an update adds, and without that
// the fullscreen button, F key and Pause key do nothing there. Ask on a click
// of the toolbar button (or Alt+Shift+V); nothing is shown once all are allowed.
browser.action.onClicked.addListener(tab=>{
  let asked;
  try{asked=browser.permissions.request({origins:browser.runtime.getManifest().host_permissions});}
  catch(error){asked=Promise.resolve(false);}
  asked.catch(()=>false).then(()=>toggle(tab));
});

// Pause-key helper link. Frames that have played a video (mediakeys.js) keep a
// port open here; while any exist, wait on the local helper for key presses.
const HELPER='http://127.0.0.1:8797';
const frames=new Map();
let polling=false;
const helper=(path,body)=>fetch(HELPER+path,{method:'POST',body:JSON.stringify(body||{})}).then(r=>r.json());
function press(){
  const all=[...frames.entries()];
  const playing=all.filter(([,s])=>s.playing);
  // Something is playing: pause it. Otherwise resume the video paused most
  // recently, but only one in a tab that is on screen; a tab left paused in the
  // background is not woken, and the helper falls back to the media key.
  if(playing.length){for(const [port] of playing)port.postMessage({command:'pause'});return true;}
  const paused=all.filter(([,s])=>s.visible).sort((a,b)=>b[1].changed-a[1].changed)[0];
  if(!paused)return false;
  paused[0].postMessage({command:'play'});return true;
}
async function poll(){
  if(polling)return;
  polling=true;
  try{
    while(frames.size){
      try{
        const next=await helper('/next');
        if(next.id)await helper('/result',{id:next.id,handled:press()});
      }catch(error){await new Promise(resolve=>setTimeout(resolve,5000));} // Helper not running.
    }
  }finally{polling=false;}
}
browser.runtime.onConnect.addListener(port=>{
  if(port.name!=='fill-browser-media')return;
  frames.set(port,{playing:false,visible:false,changed:0});
  port.onMessage.addListener(message=>{
    if(message.type==='state')frames.set(port,{playing:!!message.playing,visible:!!message.visible,changed:+message.changed||0});
    if(message.type==='log')helper('/log',{text:message.text}).catch(()=>{});
  });
  port.onDisconnect.addListener(()=>frames.delete(port));
  poll();
});
browser.runtime.onMessage.addListener((message,sender)=>{
  if(message.type!=='fill-browser-command'||!sender.tab||!['toggle','exit'].includes(message.command))return;
  return browser.tabs.sendMessage(sender.tab.id,{type:'fill-browser-command',
    command:message.command},{frameId:0}).catch(()=>{});
});
