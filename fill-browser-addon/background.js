// ---- window fill: the video takes over the browser window ----
async function fill(tab, forced) {
  if (!tab || !Number.isInteger(tab.id)) return;
  try {
    await browser.scripting.insertCSS({target:{tabId:tab.id},files:['player.css'],origin:'USER'});
    await browser.scripting.executeScript({target:{tabId:tab.id},files:['player.js']});
    const results=await browser.scripting.executeScript({target:{tabId:tab.id},
      func:()=>window.__fillBrowserController.toggle()});
    const state=results[0]?.result;
    if(!state||state.error)throw new Error(state?.error||'No player response.');
    if(!forced)await flag(tab,'');
  } catch(error) {
    await flag(tab,error.message);
  }
}
// A "!" on the toolbar button, with the reason as its tooltip; '' clears it.
async function flag(tab,reason){
  try{
    await browser.action.setBadgeText({tabId:tab.id,text:reason?'!':''});
    await browser.action.setTitle({tabId:tab.id,title:reason?'Fill browser: '+reason:'Fill browser video (Alt+Shift+V)'});
  }catch(error){}
}

// ---- which way a fullscreen press goes ----
// "viewer": the video is handed to the Video Viewer helper (bin\video_viewer.exe)
// and paused in the page. "fill": it fills the browser window. Left on "auto",
// Firefox uses the viewer and LibreWolf fills its window, as it always has.
let chosenMode=null;
async function mode(){
  if(chosenMode)return chosenMode;
  let saved='auto';
  try{saved=(await browser.storage.local.get('mode')).mode||'auto';}catch(error){}
  if(saved==='auto'){
    try{saved=(await browser.runtime.getBrowserInfo()).name==='Firefox'?'viewer':'fill';}catch(error){saved='fill';}
  }
  return chosenMode=saved;
}
browser.storage?.onChanged.addListener(()=>{chosenMode=null;});

// ---- the streams each tab has asked for ----
// A player's video element only shows a "blob:" address; the real one is the
// playlist the page fetched. Those are noted per tab as they go by, with the
// headers the site's servers expect, so the viewer can ask for the same thing.
const PLAYLIST=/\.(m3u8|mpd)(?:$|[?#&])/i, SUBTITLE=/\.(vtt|srt|ass|ssa)(?:$|[?#&])/i;
const NOT_SUBTITLE=/thumb|sprite|preview|storyboard|chapter/i;
const STREAM_SITE=/(^|\.)(youtube\.com|youtube-nocookie\.com|youtu\.be|twitch\.tv)$/;
const VIEWER='http://127.0.0.1:8798', HELPER='http://127.0.0.1:8797';
const post=(base,path,body)=>fetch(base+path,{method:'POST',body:JSON.stringify(body||{})}).then(r=>r.json());
const helper=(path,body)=>post(HELPER,path,body);
const viewer=(path,body)=>post(VIEWER,path,body);
let seen=new Map();        // tab id -> {lists:[{url,frameId,at,headers}], subs:[{url,frameId,at}]}
const asked=new Map();     // request id -> headers, until the answer shows what it was
// What the viewer is showing: {id,tabId,frameId,page,version,paused, over: it needs nothing more from the page,
// detached: the tab has gone on to another page, ended, follow: it ended with its page still there}.
let session=null;
let busy=false, watching=false, saving=0;
// How long the viewer took to have a picture ready the last two times, in seconds
// (YouTube and Twitch are worked out by yt-dlp first, which takes longer, unless
// the viewer did that while the video played in the page: "ready"). The quicker
// of the two is what the next hand-over allows for.
const leads={site:[2.9,2.9],list:[2,2],ready:[1.6,1.6]};
browser.storage?.local.get('leads').then(kept=>{
  for(const kind of Object.keys(leads))if(Array.isArray(kept.leads?.[kind])&&kept.leads[kind].length===2)leads[kind]=kept.leads[kind];
}).catch(()=>{});
const lastToggle=new Map();
// The background script is unloaded when idle; what it knew is kept for its return.
const store=browser.storage?.session;
const ready=(async()=>{
  try{
    const kept=await store.get(['seen','session']);
    if(kept.seen)seen=new Map(kept.seen);
    if(kept.session){session=kept.session;watch();}
  }catch(error){}
})();
function save(){
  if(!store)return;
  clearTimeout(saving);
  saving=setTimeout(()=>{store.set({seen:[...seen.entries()],session}).catch(()=>{});},400);
}
function tabRecord(tabId){
  if(!seen.has(tabId))seen.set(tabId,{lists:[],subs:[]});
  return seen.get(tabId);
}
function note(kind,details,headers){
  const list=tabRecord(details.tabId)[kind];
  const old=list.findIndex(entry=>entry.url===details.url);
  const first=old>=0?list.splice(old,1)[0].at:Date.now();
  list.push({url:details.url,frameId:details.frameId,at:first,headers});
  if(list.length>40)list.shift();
  save();
}
function wanted(requestHeaders){
  const headers={};
  for(const header of requestHeaders||[]){
    const name=header.name.toLowerCase();
    if(name==='referer')headers.Referer=header.value;
    if(name==='origin')headers.Origin=header.value;
    if(name==='user-agent')headers['User-Agent']=header.value;
  }
  return headers;
}
// What makes an address another page: not the moment or the playlist YouTube puts in it. (The same in viewer.js.)
function place(address){
  try{
    const u=new URL(address),kept=[...u.searchParams].filter(([name])=>!/^(t|time|start|list|index|pp|si|start_radio|ab_channel|feature|utm_\w+)$/i.test(name));
    return u.origin+u.pathname+'|'+kept.sort().join('&')+(/^#[!/]/.test(u.hash)?u.hash:'');
  }
  catch(error){return address||'';}
}
// The tab goes on to another page (within the page, as YouTube does, when `to` is given). The viewer plays on by
// itself: the page is let go of at once, and nothing on the next one is touched.
function leave(tabId,to){
  const from=page=>to===undefined||place(to)!==place(page);
  let gone=false;
  if(taking&&taking.tabId===tabId&&!taking.left&&from(taking.page)){gone=taking.left=true;taking.wish=mirrored===tabId&&wish===true;}
  if(session&&session.tabId===tabId&&!session.detached&&from(session.page)){
    gone=session.detached=true;
    if(!session.over){
      // Still held at its first picture, for the page to reach that moment: not any more.
      session.over=true;
      viewer('/pause',{paused:mirrored===tabId&&wish===true}).catch(()=>{});
    }
  }
  if(mirrored===tabId&&from(mirroredPage)){
    gone=true;mirrored=null;
    viewer('/unmirror').catch(()=>{});
  }
  if(!gone)return;
  uncover(tabId);
  inFrames(tabId,null,'drop');
  save();
}
function sameSite(a,b){try{return new URL(a).hostname===new URL(b).hostname;}catch(error){return false;}}
function left(tabId){
  seen.delete(tabId);
  leave(tabId);
  save();
}
browser.tabs?.onUpdated?.addListener((tabId,change)=>{if(change.url)ready.then(()=>leave(tabId,change.url));});
const requests={urls:['<all_urls>'],types:['main_frame','sub_frame','xmlhttprequest','media','other']};
browser.webRequest?.onSendHeaders.addListener(details=>{
  if(details.tabId<0)return;
  ready.then(()=>{
    if(details.type==='main_frame'){
      // Not from the page itself (an address typed, a bookmark, Back): not its next episode.
      if(session&&session.tabId===details.tabId&&!sameSite(details.originUrl,session.page))session.follow=false;
      left(details.tabId);return;
    }
    if(details.type==='sub_frame'){
      // A frame loading a new page (an embed moving to the next episode).
      const record=seen.get(details.tabId);
      if(record)for(const kind of ['lists','subs'])record[kind]=record[kind].filter(entry=>entry.frameId!==details.frameId);
      const from=[taking,session].find(it=>it&&it.tabId===details.tabId&&it.frameId===details.frameId&&!(it.left||it.detached));
      if(from)leave(details.tabId);
      return;
    }
    const headers=wanted(details.requestHeaders);
    noteSignIn(details);
    if(PLAYLIST.test(details.url))note('lists',details,headers);
    else if(SUBTITLE.test(details.url)){if(!NOT_SUBTITLE.test(details.url))note('subs',details,headers);}
    else if(details.type==='xmlhttprequest'){
      asked.set(details.requestId,headers);
      if(asked.size>300)asked.delete(asked.keys().next().value);
    }
  });
},requests,['requestHeaders']);
// Playlists whose address does not say what they are, known by their type.
browser.webRequest?.onHeadersReceived.addListener(details=>{
  const headers=asked.get(details.requestId);
  if(!headers||details.tabId<0)return;
  asked.delete(details.requestId);
  const type=(details.responseHeaders||[]).find(header=>header.name.toLowerCase()==='content-type')?.value||'';
  if(/mpegurl|dash\+xml/i.test(type))ready.then(()=>note('lists',details,headers));
},{urls:['<all_urls>'],types:['xmlhttprequest']},['responseHeaders']);
browser.tabs?.onRemoved.addListener(tabId=>{
  ready.then(()=>{
    seen.delete(tabId);lastToggle.delete(tabId);
    if(mirrored===tabId)unmirror(); // nor may the black over it stay for the tab that comes in front
    // Gone on to another page already, the viewer's video has nothing to do with the tab any more.
    if(session&&session.tabId===tabId&&!session.detached){session=null;viewer('/stop').catch(()=>{});}
    save();
  });
});

// A YouTube or Twitch video's own address, the same however the page was reached
// (only the video, not the playlist or the moment the link carried). '' for pages
// that are not one video (the home page, a channel's list of videos).
function streamAddress(address){
  let u;
  try{u=new URL(address);}catch(error){return '';}
  if(!STREAM_SITE.test(u.hostname))return '';
  if(/(^|\.)youtu\.be$/.test(u.hostname))return u.pathname.length>1?'https://www.youtube.com/watch?v='+encodeURIComponent(u.pathname.slice(1)):'';
  if(/twitch\.tv$/.test(u.hostname)){
    // A channel's live stream, a past broadcast or a clip.
    const path=u.pathname.replace(/\/+$/,'');
    const one=/^\/videos\/\d+$|^\/\w+\/clip\/[\w-]+$/.test(path)||(u.hostname.startsWith('clips.')&&/^\/[\w-]+$/.test(path))||
      (/^\/\w+$/.test(path)&&!/^\/(directory|search|settings|downloads|subscriptions|inventory|drops|wallet|turbo|friends|messages|videos|p)$/.test(path));
    return one?u.origin+path:'';
  }
  const video=u.searchParams.get('v');
  if(u.pathname==='/watch'&&video)return 'https://www.youtube.com/watch?v='+encodeURIComponent(video);
  if(/^\/(shorts|embed|live)\/[\w-]+/.test(u.pathname))return u.origin+u.pathname;
  return '';
}
// The viewer works a YouTube or Twitch video out with yt-dlp while it plays in the
// page (five seconds or more), so a fullscreen press only has the stream to open.
// Only once it has played for a moment: Shorts start a video at every scroll.
const preparing=new Map();  // tab id -> timer
function prepareSoon(tab,frameUrl,frameId){
  const url=streamAddress(frameUrl);
  if(!url)return;
  clearTimeout(preparing.get(tab.id));
  preparing.set(tab.id,setTimeout(async()=>{
    preparing.delete(tab.id);
    if(await mode()!=='viewer')return;
    // Scrolled or clicked on to another video meanwhile: that one asks for itself.
    if(frameId===0){
      const now=await browser.tabs.get(tab.id).catch(()=>null);
      if(!now||streamAddress(now.url)!==url)return;
    }
    viewer('/prepare',{url}).catch(()=>{});
  },1500));
}
browser.tabs?.onRemoved.addListener(tabId=>{clearTimeout(preparing.get(tabId));preparing.delete(tabId);});

// ---- handing a tab's video to the viewer ----
// Run one of viewer.js's functions in a frame (or in every frame when frameId is null).
async function inFrames(tabId,frameId,name,argument){
  const target=frameId===null?{tabId,allFrames:true}:{tabId,frameIds:[frameId]};
  try{
    return await browser.scripting.executeScript({target,
      func:(name,argument)=>window.__fillBrowserMedia?window.__fillBrowserMedia[name](argument):null,
      args:[name,argument===undefined?null:argument]});
  }catch(error){return [];}
}
// What to ask the viewer for, given the frame holding the video.
async function request(tab,frame){
  const info=frame.result;
  const title=(tab.title||'').replace(/^\[Window Video\] /,'');
  const common={title,page:info.url,volume:info.volume,muted:info.muted,rate:info.rate,
    time:info.live?0:info.time};
  let host='';
  try{host=new URL(info.url).hostname;}catch(error){}
  // YouTube and Twitch: the viewer works the stream out from the page's address.
  if(STREAM_SITE.test(host)){
    const url=streamAddress(info.url)||info.url;
    // Already worked out while it played (prepareSoon), or started now; /play waits for it.
    // "wait": YouTube serves a worked-out stream only a few seconds after yt-dlp has it.
    const answer=await viewer('/prepare',{url,finish:true}).catch(()=>({}));
    return {...common,url,prepared:answer.prepared||'',wait:+answer.wait||0};
  }
  const record=seen.get(tab.id)||{lists:[],subs:[]};
  const pageHeaders={Referer:info.url,'User-Agent':info.agent};
  let chosen=null, since=0;
  if(/^https?:/.test(info.src)){
    chosen={url:info.src,headers:pageHeaders};
  }else{
    // Newest first; this frame's own requests before the rest of the tab's.
    const own=record.lists.filter(entry=>entry.frameId===frame.frameId).reverse();
    const lists=own.length?own:[...record.lists].reverse();
    if(!lists.length)return {error:'No stream has been seen on this page yet. Reload the page and try again.'};
    const probed=(await inFrames(tab.id,frame.frameId,'probe',lists.map(entry=>entry.url)))[0]?.result;
    chosen=lists.find(entry=>entry.url===probed?.url)||lists[0];
    since=chosen.at-15000;
    // One quality out of the list of them, asked for the same way.
    if(probed?.variant&&/^https?:/.test(probed.variant))chosen={...chosen,url:probed.variant};
  }
  // Subtitles: the page's own tracks, or else the subtitle files it fetched for this video.
  let subs=info.subs;
  if(subs.length){
    if(!subs.some(sub=>sub.selected)){
      const pick=subs.find(sub=>sub.preferred)||subs.find(sub=>/^en|english/i.test(sub.lang+' '+sub.label));
      if(pick)pick.selected=true;
    }
  }else{
    subs=record.subs.filter(entry=>entry.at>=since).map(entry=>{
      let label='';
      try{label=decodeURIComponent(new URL(entry.url).pathname.split('/').pop());}catch(error){}
      return {url:entry.url,label,lang:''};
    });
    // The page fetches the language it is showing last.
    if(subs.length)subs[subs.length-1].selected=true;
  }
  const cookie=await signIn(chosen.url,info.url,tab);
  return {...common,url:chosen.url,headers:{...pageHeaders,...chosen.headers,...(cookie?{Cookie:cookie}:{})},subs};
}
// Sites that serve their videos only to a signed-in browser (anime.spherein.space)
// answer the viewer with their login page. The viewer is given the browser's cookies
// for the video's address, but only when the video comes from the page's own site:
// a stream on another host never gets the page's sign-in.
// The cookies are the ones the tab itself sent when it asked for its video or
// playlists (noted below, kept in memory only and never saved), so no cookie
// permission is needed and nothing is read that the page did not already send.
const within=(host,base)=>host===base||host.endsWith('.'+base);
const signIns=new Map();   // tab id -> Map(host -> Cookie header the tab last sent there)
function noteSignIn(details){
  if(!['media','xmlhttprequest','other'].includes(details.type))return;
  const cookie=(details.requestHeaders||[]).find(header=>header.name.toLowerCase()==='cookie')?.value;
  if(!cookie)return;
  try{
    if(!signIns.has(details.tabId))signIns.set(details.tabId,new Map());
    const hosts=signIns.get(details.tabId);
    hosts.delete(new URL(details.url).hostname);
    hosts.set(new URL(details.url).hostname,cookie);
    if(hosts.size>20)hosts.delete(hosts.keys().next().value);
  }catch(error){}
}
browser.tabs?.onRemoved.addListener(tabId=>signIns.delete(tabId));
async function signIn(url,page,tab){
  try{
    const video=new URL(url).hostname,from=new URL(page).hostname;
    if(!(within(video,from)||within(from,video)))return '';
    return signIns.get(tab.id)?.get(video)||'';
  }catch(error){return '';}
}
// The page's own picture in the viewer's place, from the press until the viewer has the stream (spot.js says
// where on the screen it is; the viewer draws that part of the browser window, live).
// The page's copy goes black at the same moment, under a window of the viewer's (covered in the page, its picture in
// the viewer would be black too). That stays until the page has its own cover: "/uncover".
let mirrored=null;         // the tab whose picture is up
let mirroredPage='',mirrors=0; // the page it is of, and how many there have been
let covered=null;          // {tabId, press}: whose copy that window lies over, press being the viewer's number for it
function uncover(tabId){
  if(!covered||covered.tabId!==tabId)return;
  const {press}=covered;covered=null;
  press.then(number=>number&&viewer('/uncover',{press:number})).catch(()=>{});
}
// Another tab in front: the page tells of it too, but that comes later or, from a page being left, not at all.
browser.tabs?.onActivated?.addListener(({previousTabId})=>{
  if(previousTabId===undefined)return;
  if(mirrored===previousTabId)viewer('/unmirror').catch(()=>{});
  uncover(previousTabId);
});
let wish=null;             // whether the bar over it was last asked for a pause (true) or for playing (false)
function mirror(tab,spot,frameId){
  if(!spot)return;
  mirrored=tab.id;mirroredPage=tab.url;mirrors++;wish=null;
  const page={...spot.page,title:(tab.title||'').replace(/^\[Window Video\] /,'')};
  const up=viewer('/mirror',{...spot,page});
  covered={tabId:tab.id,press:up.then(answer=>answer.press||0,()=>0)};
  up.then(answer=>{if(answer&&answer.mirrored)heed(tab.id,frameId,answer.asked);}).catch(()=>{});
}
// The viewer's bar over the page's picture works the page's video: do what is clicked there, until the viewer
// has the video itself.
async function heed(tabId,frameId,seen){
  while(mirrored===tabId){
    let told;
    try{told=await viewer('/asked',{seen});}catch(error){return;}
    if(!told||!Array.isArray(told.asks))return;
    seen=told.seen;
    for(const what of told.asks){
      if(what.close){
        // As a second press: the page has its video back.
        const tab=await browser.tabs.get(tabId).catch(()=>null);
        if(tab)await viewerToggle(tab);
        return;
      }
      if('paused' in what)wish=what.paused;
      const done=(await browser.scripting.executeScript({target:{tabId,frameIds:[frameId]},args:[what],
        func:what=>window.__fillBrowserMedia&&window.__fillBrowserMedia.holding()?'held':
          !!(window.__fillBrowserSpot&&window.__fillBrowserSpot.control(what))}).catch(()=>[]))[0]?.result;
      if(done!=='held')continue;
      // Stopped in the page already, for the viewer: it is the viewer's to do.
      if('paused' in what||'volume' in what||'muted' in what)await viewer('/pause',{paused:!!wish,...what}).catch(()=>{});
      else if(what.time>=0)await viewer('/seek',{time:what.time}).catch(()=>{});
    }
    if(!told.up)return;
  }
}
function unmirror(tabId){
  mirrored=null;
  viewer('/unmirror').catch(()=>{});
  // The controls over the page's picture come back.
  if(tabId!==undefined)inFrames(tabId,null,'settle');
}
// A press while the last one is still being worked on takes it back.
let taking=null;
async function popOut(tab,automatic){
  if(busy)return {error:'Busy.'};
  busy=true;
  const take=taking={tabId:tab.id,page:tab.url,off:false,left:false};
  // Taken back, nothing still being waited for holds up the next press.
  const off=new Promise(resolve=>{take.cancel=()=>{take.off=true;resolve({off:true});};});
  try{
    try{await browser.scripting.executeScript({target:{tabId:tab.id,allFrames:true},files:['spot.js','viewer.js']});}catch(error){}
    const frames=(await inFrames(tab.id,null,'info')).filter(frame=>frame.result);
    frames.sort((a,b)=>(b.result.playing-a.result.playing)||(b.result.area-a.result.area));
    const frame=frames[0], read=Date.now();
    if(take.left)return {off:true}; // what was found may be the next page's
    if(!frame)return {error:'No video found on this page.',none:true};
    // Pressed somewhere that does not know where the video is (the toolbar button, the page around a frame).
    take.frameId=frame.frameId;
    for(const other of frames.slice(1))inFrames(tab.id,other.frameId,'unasked');
    if(!automatic&&mirrored!==tab.id){
      const spot=(await inFrames(tab.id,frame.frameId,'spot'))[0]?.result;
      if(!take.left&&!take.off)mirror(tab,spot,frame.frameId);
      else if(take.left)inFrames(tab.id,null,'drop');
    }
    const ask=await Promise.race([request(tab,frame),off]);
    if(take.off)return {off:true};
    if(ask.error)return ask;
    // With `take.left` the page is gone already: nothing to stay in step with, the viewer just plays it.
    // A video that is playing keeps playing in the page while the viewer gets it
    // ready a little further on; the page stops when it reaches that moment and the
    // viewer carries on from it, so there is no gap. (handOver, below.)
    const info=frame.result, kind=ask.headers?'list':ask.prepared==='ready'?'ready':'site', started=Date.now();
    const wait=Math.min(ask.wait||0,15);
    delete ask.prepared;delete ask.wait;
    let from=info.time+(started-read)/1000*(info.rate||1);
    if(info.loop&&info.duration)from%=info.duration;
    const target=aim(from,(wait+Math.min(...leads[kind])+0.3)*(info.rate||1),info);
    const smooth=!take.left&&info.playing&&!info.live&&info.time>0&&target>0;
    if(smooth){ask.time=target;ask.hold=true;}
    // A live stream plays on in the page until the viewer has it.
    if(info.loop)ask.loop=true;
    const live=!take.left&&info.playing&&info.live;
    if(live){ask.live=true;ask.hold=true;}
    const before=session;
    let answer;
    const playing=viewer('/play',ask);
    try{answer=await Promise.race([playing,off]);}
    catch(error){return {error:'The Video Viewer is not running (bin\\video_viewer.exe).',absent:!take.left};}
    if(take.off){playing.then(late=>late.session&&viewer('/stop',{session:late.session})).catch(()=>{});return {off:true};}
    if(answer.error)return {error:answer.error};
    // Whatever the viewer showed before goes back to its page as it was.
    if(before&&before===session&&!before.detached&&(before.tabId!==tab.id||before.frameId!==frame.frameId))inFrames(before.tabId,before.frameId,'release',{});
    const held=!smooth&&!live&&!take.left&&(await inFrames(tab.id,frame.frameId,'hold',{later:true}))[0]?.result;
    if(take.off){
      viewer('/stop',{session:answer.session}).catch(()=>{});
      if(held)inFrames(tab.id,frame.frameId,'release',{play:!held.paused});
      return {off:true};
    }
    session={id:answer.session,paused:!!(held&&held.paused),tabId:tab.id,frameId:frame.frameId,page:take.page,version:answer.version,
      detached:take.left,over:take.left};
    save();watch();poll();
    if(take.left){
      if(ask.hold||take.wish)viewer('/pause',{paused:!!take.wish}).catch(()=>{});
      if(held)inFrames(tab.id,null,'drop');
      return {active:true};
    }
    // Paused on the bar before the page's video was looked at.
    if(!smooth&&!live&&wish===true&&mirrored===tab.id)viewer('/pause',{paused:true}).catch(()=>{});
    // Not waited for: a new video in the tab meanwhile takes over from it.
    // Its clock starts after YouTube's wait, so that is not learnt as the time a picture takes.
    const over=covered,picture=mirrors;
    handOver(tab.id,frame.frameId,answer,smooth?target:null,from,kind,started+wait*1000,live).catch(()=>{}).finally(()=>{
      if(mirrored===tab.id&&mirrors===picture)mirrored=null;
      if(covered===over)uncover(tab.id);
    });
    if(!automatic)await flag(tab,'');
    return {active:true};
  }finally{busy=false;if(taking===take)taking=null;}
}
// The moment `ahead` seconds on from `time` to hand over at: past the end of a video that loops (Shorts), in its
// next round. 0 when the video is nearly over: it is stopped at once instead.
function aim(time,ahead,info){
  const target=time+ahead;
  if(!info.duration||info.duration-target>(info.loop?2:5))return target;
  return info.loop&&info.duration>4?Math.max(0.5,target-info.duration):0;
}
// The longest the viewer may take to a picture. It holds a video for 30 seconds itself.
const PATIENCE=28000;
// The viewer cannot play it: the page does, where it is (one that was paused at the press stays so). The window is
// not filled: this comes long after the press, when the owner may be doing something else in the page.
async function failed(current,reason){
  if(!current.detached)await inFrames(current.tabId,current.frameId,'release',{play:!current.paused});
  const tab=await browser.tabs.get(current.tabId).catch(()=>null);
  if(tab){await flag(tab,'The viewer could not play this video ('+reason+').');}
}
// The viewer is loading a video the page is still playing: wait for its picture,
// then stop the page at the moment the viewer is waiting at and let the viewer go.
async function handOver(tabId,frameId,answer,target,from,kind,started,live){
  // Also not when the page has been left: the viewer plays on without it (see leave).
  const mine=()=>session&&session.id===answer.session&&!session.detached;
  const over=()=>{if(mine()){session.over=true;save();}};
  // Nothing of a newer press on this tab is ended with this one.
  const settle=()=>{if(!(taking&&taking.tabId===tabId)&&!(session&&session.tabId===tabId))page('settle');};
  const page=(name,argument)=>inFrames(tabId,frameId,name,argument).then(results=>results[0]?.result);
  let state=answer;
  const waiting=()=>state.status==='loading'||(state.status==='playing'&&!state.ready);
  const late=new Promise(resolve=>setTimeout(()=>resolve(null),Math.max(0,started+PATIENCE-Date.now())));
  while(mine()&&waiting()){
    let next;
    try{next=await Promise.race([viewer('/wait',{version:state.version}),late]);}catch(error){return;}
    if(!next)break;
    state=next;
  }
  if(mine()&&waiting()){
    // Nothing to show after all this time: the page, black meanwhile, has its video back.
    const current=session;
    session=null;save();
    viewer('/stop',{session:answer.session}).catch(()=>{});
    await failed(current,'no picture after '+PATIENCE/1000+' seconds');
    return;
  }
  // Closed or failed meanwhile: the page was never stopped, and watch() does the rest.
  if(!mine()||state.session!==answer.session||!['loading','playing'].includes(state.status)){settle();return;}
  if(target===null){
    // Not playing in the page (stopped there already), or live: the viewer goes on from here.
    if(live&&mine()){const was=await page('hold',{later:true});if(!mine())return;await viewer('/pause',{paused:!!(was&&was.paused)}).catch(()=>{});}
    over();
    if(mine())await page('cover');
    return;
  }
  if(state.ready){
    leads[kind]=[leads[kind][1],Math.min(6,Math.max(0.5,(Date.now()-started)/1000))];
    browser.storage?.local.set({leads}).catch(()=>{});
  }
  let at=await page('sync',{target,from});
  if(at&&at.late){
    // It took longer than last time and the page is already past that moment: aim again.
    from=at.time;
    target=aim(from,2*(at.rate||1),at)||at.time+2*(at.rate||1);
    await viewer('/seek',{time:target}).catch(()=>{});
    if(mine())at=await page('sync',{target,from});
    if(mine()&&at&&at.late)at=await page('sync',{now:true});
  }
  if(session&&session.id===answer.session&&session.detached){if(!taking)page('drop');return;}
  if(!mine()){
    // Closed in the last moment: the page carries on as it was.
    if(at&&!at.paused&&!at.changed)await page('release',{play:true});
    return;
  }
  // The page stopped somewhere else (paused or moved by hand): the viewer goes there.
  // (A page that moved on to another video is left alone, with that one.)
  if(at&&!at.changed&&Math.abs(at.time-target)>0.25)await viewer('/seek',{time:at.time}).catch(()=>{});
  await viewer('/pause',{paused:!!(at&&at.paused),...(at&&'volume' in at?{volume:at.volume,muted:at.muted}:{})}).catch(()=>{});
  if(!mine())return;
  if(mirrored===tabId)mirrored=null;
  over();
  if(at&&at.changed){session.detached=true;save();page('drop');return;}
  await page('cover');
}
// Follow the viewer while it shows a tab's video.
async function watch(){
  if(watching)return;
  watching=true;
  try{
    while(session){
      const current=session;
      let state;
      try{state=await viewer('/wait',{version:current.version});}
      catch(error){
        // The viewer has gone away: the page takes the video back.
        if(session===current){session=null;save();if(!current.detached)inFrames(current.tabId,current.frameId,'release',{play:true});}
        break;
      }
      if(session!==current)continue;
      current.version=state.version;
      const page=(name,argument)=>current.detached?Promise.resolve([]):inFrames(current.tabId,current.frameId,name,argument);
      if(state.session!==current.id){
        session=null;page('release',{});
      }else if(state.status==='closed'){
        session=null;page('release',{time:state.time});
      }else if(state.status==='error'){
        session=null;await failed(current,state.error);
      }else if(state.status==='ended'&&!current.ended){
        current.ended=true;current.follow=!current.detached;
        await page('finish');
        // If nothing follows (no next episode), the viewer is put away.
        setTimeout(()=>{if(session===current)viewer('/stop').catch(()=>{});},30000);
      }
      save();
    }
  }finally{watching=false;}
}
async function viewerToggle(tab){
  await ready;
  // Leave window fill first if the tab is in it (from before the viewer was used).
  if(taking&&taking.tabId===tab.id&&!taking.left){taking.cancel();unmirror(tab.id);return;}
  const filled=await browser.scripting.executeScript({target:{tabId:tab.id},
    func:()=>!!(window.__fillBrowserController&&window.__fillBrowserController.active)}).catch(()=>[]);
  if(filled[0]?.result){unmirror(tab.id);return fill(tab);}
  // Pressed on a page the tab has gone on to: that page's video is picked, in place of the one playing.
  const loose=session&&session.tabId===tab.id&&session.detached?session:null;
  if(session&&session.tabId===tab.id&&!loose){
    // Pressed again: the page takes its video back and carries on from there.
    const current=session;
    session=null;save();
    const state=await viewer('/stop').catch(()=>({}));
    await inFrames(current.tabId,current.frameId,'release',{time:state.time,play:true});
    return;
  }
  if(busy&&taking){
    // The one pressed before, in another tab or on the page before this, is still being worked on: this one takes
    // its place.
    const before=taking;
    before.cancel();if(before.tabId!==tab.id)inFrames(before.tabId,null,'settle');
    for(let i=0;i<80&&busy;i++)await new Promise(resolve=>setTimeout(resolve,25));
  }
  const result=await popOut(tab,false).catch(error=>({error:error.message}));
  if(result.off)return;
  if(result.error){
    unmirror(tab.id);
    if(loose&&loose===session&&result.none){session=null;save();viewer('/stop').catch(()=>{});return;}
    // No viewer to hand it to: the video fills the browser window instead.
    if(result.absent)await fill(tab,true);
    await flag(tab,result.error);
  }
}
const act=async tab=>(await mode())==='viewer'?viewerToggle(tab):fill(tab);
// The browser does not switch on sites that an update adds, and without that
// the fullscreen button, F key and Pause key do nothing there. Ask on a click
// of the toolbar button (or Alt+Shift+V); nothing is shown once all are allowed.
browser.action.onClicked.addListener(tab=>{
  let asking;
  try{asking=browser.permissions.request({origins:browser.runtime.getManifest().host_permissions});}
  catch(error){asking=Promise.resolve(false);}
  asking.catch(()=>false).then(()=>act(tab));
});

// ---- Pause-key helper link ----
// Frames that have played a video (mediakeys.js) keep a port open here; while
// any exist, wait on the local helper for key presses.
const frames=new Map();
let polling=false;
async function press(){
  // A video in the viewer comes first: the key plays and pauses that.
  try{
    const state=await viewer('/state');
    if(['loading','playing','ended'].includes(state.status)){await viewer('/pause');return true;}
  }catch(error){}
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
    while(frames.size||session){
      try{
        const next=await helper('/next');
        if(next.id)await helper('/result',{id:next.id,handled:await press()});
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
  if(!sender.tab)return;
  const tab=sender.tab;
  if(message.type==='fill-browser-mode')return mode();
  if(message.type==='fill-browser-awake')return;
  if(message.type==='fill-browser-spot'){
    // The page's picture has moved; out of sight, there is none to show.
    if(mirrored!==tab.id)return;
    if(message.spot)viewer('/mirror',{...message.spot,follow:true}).catch(()=>{});
    else viewer('/unmirror').catch(()=>{});
    return;
  }
  if(message.type==='fill-browser-viewer'){
    if(message.event==='playing'||message.event==='present')prepareSoon(tab,sender.url||tab.url,sender.frameId);
    if(message.event==='present')return;
    return ready.then(async()=>{
      const last=session;
      if(!last||last.tabId!==tab.id)return;
      if(message.event==='leaving'||message.byHand)last.follow=false;
      if(message.event!=='playing')return;
      // Another video where the one handed over was, or one that starts by itself: the page's own business.
      if(message.moved&&!last.ended)leave(tab.id);
      if(!last.follow)return;
      // The last one ended and the site has started the next episode by itself: send it on.
      // Its playlist may not have been asked for yet, so allow it a moment.
      for(const pause of [900,2500]){
        await new Promise(resolve=>setTimeout(resolve,pause));
        const now=await browser.tabs.get(tab.id).catch(()=>null);
        const touched=(await inFrames(tab.id,null,'touched')).some(frame=>frame.result);
        if(!now||touched||session!==last||!last.follow)return;
        if(!(await popOut(now,true)).error)return;
      }
    });
  }
  if(message.type!=='fill-browser-command'||!['toggle','exit'].includes(message.command))return;
  const forward=()=>browser.tabs.sendMessage(tab.id,{type:'fill-browser-command',
    command:message.command},{frameId:0}).catch(()=>{});
  if(message.command==='exit')return forward();
  return mode().then(chosen=>{
    if(chosen!=='viewer')return forward();
    // One press can arrive twice (from the player's frame and from the page
    // around it); act on the first.
    const now=Date.now();
    if(now-(lastToggle.get(tab.id)||0)<700)return;
    lastToggle.set(tab.id,now);
    // First of all, before anything is asked of the page: its picture goes up.
    if(message.spot&&(!taking||taking.left||taking.tabId!==tab.id)&&!(session&&session.tabId===tab.id&&!session.detached))mirror(tab,message.spot,sender.frameId);
    return viewerToggle(tab);
  });
});
