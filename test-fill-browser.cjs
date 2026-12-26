const fs=require('fs'),path=require('path'),assert=require('assert');
const {JSDOM}=require('jsdom');
const p=path.join(process.cwd(),'fill-browser-addon');
function fixture(markup,url='https://0neko.cc/#/watch/1'){
 const dom=new JSDOM('<html><head><title>Video page</title></head><body><header>Site header</header><main>'+markup+'</main><footer>Footer</footer></body></html>',{url,runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window;w.scrollTo=()=>{};w.setTimeout=fn=>{fn();return 0;};
 const media=w.document.querySelector('video,iframe');
 if(media.tagName==='VIDEO')media.play=()=>Promise.resolve();
 media.getBoundingClientRect=()=>({width:1000,height:600,left:0,top:0});
 let paused=true,messages=[],listener;
 if(media.tagName==='VIDEO')Object.defineProperty(media,'paused',{get:()=>paused});
 w.browser={runtime:{sendMessage:m=>{messages.push(m);return Promise.resolve();},onMessage:{addListener:f=>listener=f}}};
 w.eval(fs.readFileSync(path.join(p,'player.js'),'utf8'));
 w.eval(fs.readFileSync(path.join(p,'auto.js'),'utf8'));
 return {dom,w,media,api:w.__fillBrowserController,messages,
  state(playing){return w.__fillBrowserController.playback(playing);},
  command(command){return listener({type:'fill-browser-command',command});},
  play(){paused=false;media.dispatchEvent(new w.Event('play'));},
  pause(){paused=true;media.dispatchEvent(new w.Event('pause'));}
 };
}
for(const [name,markup,selector,url] of [
 ['0neko beta','<div id="root"><div class="player" role="region"><video></video><button id="native-control">Settings</button><button aria-label="Enter fullscreen"><span>Expand</span></button></div></div>','.player','https://beta.0neko.cc/watch/1/2'],
 ['Plyr','<div class="plyr"><div class="plyr__video-wrapper"><video></video></div><button id="native-control">Settings</button></div>','.plyr','https://0neko.cc/#/watch/1'],
 ['YouTube','<div class="html5-video-player"><div class="html5-video-container"><video></video></div><div class="ytp-chrome-bottom"><button id="native-control">Pause</button></div></div>','.html5-video-player','https://www.youtube.com/watch?v=test'],
 ['Twitch','<div class="video-player"><div data-a-target="video-player"><video></video></div><div><button id="native-control">Volume</button></div></div>','.video-player','https://www.twitch.tv/example'],
 ['anilast','<div class="relative overflow-hidden select-none w-full has-controls-visible aspect-video rounded-xl bg-black"><video></video><div><button id="native-control" aria-label="Keyboard Shortcuts (?)">?</button><button aria-label="Fullscreen"><svg></svg></button></div></div>','.aspect-video','https://anilast.xyz/watch/60948/7'],
 ['1anime','<div class="watch-player-shell relative h-full w-full"><canvas class="v4-ambient"></canvas><div class="art-shell relative h-full w-full overflow-hidden rounded-xl bg-black"><div class="art-video-player"><video class="art-video"></video><div class="art-bottom"><div class="art-controls"><div id="native-control" class="art-control art-control-v4-settings">Settings</div><div class="art-control art-control-fullscreenWeb"><i></i></div><div class="art-control art-control-fullscreen"><i></i></div></div></div></div></div></div>','.watch-player-shell','https://1anime.app/watch/21?ep=3'],
 ['Embedded player','<iframe id="eplayer"></iframe>','iframe','https://0neko.cc/#/watch/1']
]){
 const f=fixture(markup,url),target=f.w.document.querySelector(selector),originalParent=target.parentElement;
 // Simulate the fixed-position offset seen on the real page, including correction.
 target.getBoundingClientRect=()=>({width:1440,height:710,
  left:137+parseFloat(target.style.getPropertyValue('--fb-left')||0),
  top:60+parseFloat(target.style.getPropertyValue('--fb-top')||0)});
 if(name==='anilast'){
  let native=false;const b=f.w.document.querySelector('[aria-label="Fullscreen"]');b.onclick=()=>native=true;
  b.firstElementChild.dispatchEvent(new f.w.MouseEvent('click',{bubbles:true,cancelable:true}));
  assert(!native,'anilast fullscreen must fill the window, not the screen');assert.strictEqual(f.messages.at(-1).command,'toggle');
 }
 if(name==='1anime'){
  // ArtPlayer listens on the buttons and on the video themselves.
  for(const cls of ['art-control-fullscreen','art-control-fullscreenWeb']){
   let native=false;const b=f.w.document.querySelector('.'+cls),sent=f.messages.length;b.addEventListener('click',()=>native=true);
   b.firstElementChild.dispatchEvent(new f.w.MouseEvent('click',{bubbles:true,cancelable:true}));
   assert(!native,'1anime '+cls+' must fill the window, not the screen');assert.strictEqual(f.messages.length,sent+1);assert.strictEqual(f.messages.at(-1).command,'toggle');
  }
  let clicks=0;const sent=f.messages.length,click=type=>f.media.dispatchEvent(new f.w.MouseEvent(type,{bubbles:true,cancelable:true}));
  f.media.addEventListener('click',()=>clicks++);
  click('click');click('click');click('dblclick');
  assert.strictEqual(clicks,1,'1anime: the second quick click must not reach ArtPlayer (it would go fullscreen)');
  assert.strictEqual(f.messages.length,sent+1,'1anime double click toggles once');assert.strictEqual(f.messages.at(-1).command,'toggle');
 }
 if(name==='0neko beta'){
  let native=false;const b=f.w.document.querySelector('[aria-label="Enter fullscreen"]');b.onclick=()=>native=true;
  b.firstElementChild.click();assert(!native,'Beta fullscreen must stay in monitor panel');assert.strictEqual(f.messages.at(-1).command,'toggle');
 }
 f.play();assert(!f.api.active,'Playback must not expand: '+name);f.command('toggle');assert(f.api.active,name);
 assert(target.classList.contains('pepsi-window-player-target'),name+' selects full control container');
 if(name==='0neko beta'){
  target.className='player'; // React replaces className when controls lose hover/focus.
  assert(target.hasAttribute('data-pepsi-window-player'),'Window sizing survives React control updates');
 }
 if(name==='1anime'){
  assert.strictEqual(target.parentElement,originalParent,'1anime player stays where React and ArtPlayer expect it');
  assert(originalParent.classList.contains('pepsi-window-player-iframe-path'),'1anime ancestors must not clip the player');
 }
 if(name==='Embedded player')assert(originalParent.classList.contains('pepsi-window-player-iframe-path'),'Remove stale iframe ancestor paint offsets without reloading');
 assert.strictEqual(target.style.getPropertyValue('--fb-left'),'-137px');
 assert.strictEqual(target.style.getPropertyValue('--fb-top'),'-60px');
 assert(f.w.document.querySelector('header').classList.contains('pepsi-window-player-hidden'));
 const control=f.w.document.querySelector('#native-control');
 if(control){assert(!control.closest('.pepsi-window-player-hidden'));let clicked=false;control.onclick=()=>clicked=true;control.click();assert(clicked);}
 assert.strictEqual(f.w.document.querySelector('video,iframe'),f.media,'Keep live media node intact');
 f.state(false,4);assert(f.api.active,'Pause/seek must retain mode: '+name);
 f.state(true,4);assert(f.api.active);
 f.api.toggle();assert(!f.api.active);f.state(true,4);assert(!f.api.active,'Manual exit stays exited');
 f.state(false,4);f.state(true,4);assert(!f.api.active,'Resume must not expand');f.command('toggle');assert(f.api.active);
 f.w.document.dispatchEvent(new f.w.KeyboardEvent('keydown',{key:'Escape'}));assert(!f.api.active);
 assert.strictEqual(f.w.document.title,'Video page');
 assert.strictEqual(target.style.getPropertyValue('--fb-left'),'');
 assert(!f.w.document.querySelector('.pepsi-window-player-hidden'));
 assert(!f.w.document.querySelector('.pepsi-window-player-media-path'));
 assert(!f.w.document.querySelector('.pepsi-window-player-iframe-path'),'Restore iframe ancestor layout on exit');
 assert.strictEqual(target.parentElement,originalParent,'Restore player to original parent');
 assert(!target.hasAttribute('data-pepsi-window-player'),'Remove persistent sizing marker on exit');
 f.dom.window.close();
}
const yt=fixture('<div class="html5-video-player"><video></video></div>','https://www.youtube.com/watch?v=test');
yt.play();assert(!yt.api.active,'YouTube playback keeps normal layout');
yt.command('toggle');yt.w.document.dispatchEvent(new yt.w.Event('yt-navigate-start'));assert(!yt.api.active);
yt.command('toggle');assert(yt.api.active,'Next YouTube video can toggle mode');yt.dom.window.close();
const buttons=fixture('<div class="plyr"><video></video><button data-plyr="fullscreen">Fullscreen</button></div>');
let nativeFullscreen=false;buttons.w.document.querySelector('button').onclick=()=>nativeFullscreen=true;
buttons.w.document.querySelector('button').click();assert(!nativeFullscreen,'Prevent native fullscreen handler');assert.strictEqual(buttons.messages.at(-1).command,'toggle');
buttons.w.document.dispatchEvent(new buttons.w.KeyboardEvent('keydown',{key:'f',bubbles:true,cancelable:true}));assert.strictEqual(buttons.messages.at(-1).command,'toggle');
buttons.dom.window.close();
// ArtPlayer empties its container when it rebuilds; a bare ArtPlayer that vanishes must not leave the page hidden.
(()=>{
 const art=fixture('<div id="holder"><div class="art-video-player"><video class="art-video"></video></div></div>','https://example.org/watch');
 let tick;art.w.setInterval=fn=>{tick=fn;return 1;};art.w.clearInterval=()=>{tick=null;};
 const player=art.w.document.querySelector('.art-video-player'),holder=player.parentElement;
 art.command('toggle');assert(art.api.active);assert(player.hasAttribute('data-pepsi-window-player'),'Bare ArtPlayer is the target');
 assert.strictEqual(player.parentElement,holder,'ArtPlayer is not moved out of its container');
 holder.innerHTML='';tick();assert(!art.api.active,'Leave window mode when the player is destroyed');
 assert(!art.w.document.querySelector('.pepsi-window-player-hidden'));assert.strictEqual(tick,null);art.dom.window.close();
})();
// 1anime embed from a host the add-on cannot run in: the frame's own fullscreen is undone and the window filled instead.
(()=>{
 const embed=fixture('<div class="relative aspect-video"><iframe src="about:blank"></iframe></div>','https://1anime.app/watch/21?ep=3');
 const doc=embed.w.document;let full=embed.media,exits=0;
 Object.defineProperty(doc,'fullscreenElement',{get:()=>full,configurable:true});
 doc.exitFullscreen=()=>{exits++;full=null;return Promise.resolve();};
 doc.dispatchEvent(new embed.w.Event('fullscreenchange'));
 assert.strictEqual(exits,1,'Leave real fullscreen');assert(embed.api.active,'Embed fills the window instead');
 assert(embed.media.hasAttribute('data-pepsi-window-player'));
 doc.dispatchEvent(new embed.w.Event('fullscreenchange'));assert(embed.api.active,'Leaving fullscreen itself changes nothing');
 full=embed.media;doc.dispatchEvent(new embed.w.Event('fullscreenchange'));assert(!embed.api.active,'The same button leaves window mode');
 embed.dom.window.close();
})();
const css=fs.readFileSync(path.join(p,'player.css'),'utf8');
// miruro: the player frame is in a shadow root; its host element fills the window, and real fullscreen is undone.
(()=>{
 const f=fixture('<div class="watch-player"><div class="player-wrap"><strmcx-embed></strmcx-embed></div></div><iframe id="comments"></iframe>','https://miruro.cx/watch/abc/show?ep=1');
 const doc=f.w.document,host=doc.querySelector('strmcx-embed');
 host.attachShadow({mode:'open'}).innerHTML='<iframe></iframe>';
 f.media.getBoundingClientRect=()=>({width:777,height:2400,left:0,top:0});
 host.getBoundingClientRect=()=>({width:809,height:455,left:0,top:0});
 f.command('toggle');assert(f.api.active,'miruro player is found inside its shadow root');assert(!f.media.hasAttribute('data-pepsi-window-player'),'The taller comment frame is not the player');
 assert(host.hasAttribute('data-pepsi-window-player'));assert.strictEqual(host.parentElement.className.includes('player-wrap'),true,'Frame host is not moved');
 assert(host.parentElement.classList.contains('pepsi-window-player-iframe-path'));
 f.command('toggle');assert(!f.api.active);f.command('toggle');assert(f.api.active);
 let full=host,exits=0;Object.defineProperty(doc,'fullscreenElement',{get:()=>full,configurable:true});
 doc.exitFullscreen=()=>{exits++;full=null;return Promise.resolve();};
 doc.dispatchEvent(new f.w.Event('fullscreenchange'));
 assert.strictEqual(exits,1,'Leave real fullscreen on miruro');assert(f.api.active,'A press that also reached real fullscreen still fills the window once');
 f.dom.window.close();
 const g=fixture('<strmcx-embed></strmcx-embed><iframe id="comments"></iframe>','https://miruro.cx/watch/abc/show?ep=1');
 const gHost=g.w.document.querySelector('strmcx-embed');gHost.getBoundingClientRect=()=>({width:809,height:455,left:0,top:0});
 Object.defineProperty(g.w.document,'fullscreenElement',{get:()=>gHost,configurable:true});g.w.document.exitFullscreen=()=>Promise.resolve();
 g.w.document.dispatchEvent(new g.w.Event('fullscreenchange'));assert(g.api.active);
 g.command('toggle');assert(g.api.active,'The same press arriving second as a command is ignored');g.dom.window.close();
 const frame=fixture('<media-player><video></video><media-fullscreen-button class="vds-fullscreen-button"><svg></svg></media-fullscreen-button></media-player>','https://strm.cx/?embed=1');
 let native=false;const b=frame.w.document.querySelector('media-fullscreen-button');b.addEventListener('click',()=>native=true);
 b.firstElementChild.dispatchEvent(new frame.w.MouseEvent('click',{bubbles:true,cancelable:true}));
 assert(!native,'Vidstack fullscreen button must fill the window');
 let released=false;b.addEventListener('pointerup',()=>released=true);b.dispatchEvent(new frame.w.Event('pointerup',{bubbles:true}));
 assert(!released,'Vidstack must not see the release that sends it to real fullscreen');assert.strictEqual(frame.messages.at(-1).command,'toggle');
 frame.dom.window.close();
})();
const popup=fixture('<div class="video-player"><video></video></div><div role="menu" aria-label="Video Player Settings"><button>Quality</button></div>','https://www.twitch.tv/example');
const nativeMenu=popup.w.document.querySelector('[role="menu"]'),menuHome=nativeMenu.parentNode;
popup.command('toggle');assert(nativeMenu.classList.contains('pepsi-window-player-popup'),'Twitch external settings portal stays above player');assert.strictEqual(nativeMenu.parentNode,menuHome,'Preserve React portal ancestry and delegated events');
popup.api.exit();assert.strictEqual(nativeMenu.parentNode,menuHome,'Restore native settings portal');popup.dom.window.close();
assert(!css.includes('body * { visibility:hidden'),'Do not blanket-hide player controls');
assert(!/target\s+\*\s*\{\s*visibility/.test(css),'Native auto-hide must control player descendants');
// Pause-key helper link: a key press from the helper reaches the page's video
// through background.js and mediakeys.js, pausing when playing and resuming when paused.
(async()=>{
 const vm=require('vm');
 const dom=new JSDOM('<html><body><video id="ghost"></video><video id="main"></video></body></html>',{url:'https://beta.0neko.cc/watch/1/2',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,v=w.document.querySelector('#main'),ghost=w.document.querySelector('#ghost');
 w.setInterval=()=>0;
 v.getBoundingClientRect=()=>({width:1000,height:600,left:0,top:0});
 ghost.getBoundingClientRect=()=>({width:0,height:0,left:0,top:0});
 // A hidden player that always claims to be playing must not attract the key.
 Object.defineProperty(ghost,'paused',{get:()=>false});let ghostPaused=false;ghost.pause=()=>ghostPaused=true;
 let paused=true;Object.defineProperty(v,'paused',{get:()=>paused});
 const fire=type=>v.dispatchEvent(new w.Event(type));
 v.play=()=>{paused=false;fire('play');return Promise.resolve();};v.pause=()=>{paused=true;fire('pause');};
 // Background script with a stand-in helper: next() resolves on a "key press".
 let connectListener,waiting=[],results=[],logs=[];
 const key=()=>new Promise(resolve=>{results.push(resolve);waiting.shift()({id:1,command:'toggle'});});
 const sandbox={setTimeout,console,browser:{action:{onClicked:{addListener(){}}},
  runtime:{onMessage:{addListener(){}},onConnect:{addListener:f=>connectListener=f}}},
  fetch:(url,init)=>{const body=JSON.parse(init.body);
   if(url.endsWith('/next'))return new Promise(resolve=>waiting.push(value=>resolve({json:async()=>value})));
   if(url.endsWith('/result'))results.shift()(body.handled);
   if(url.endsWith('/log'))logs.push(body.text);
   return Promise.resolve({json:async()=>({})});}};
 vm.runInNewContext(fs.readFileSync(path.join(p,'background.js'),'utf8'),sandbox);
 const settle=()=>new Promise(resolve=>setTimeout(resolve,5));
 w.browser={runtime:{connect:()=>{
  const pageListeners=[],backListeners=[];
  connectListener({name:'fill-browser-media',postMessage:m=>pageListeners.forEach(f=>f(m)),
   onMessage:{addListener:f=>backListeners.push(f)},onDisconnect:{addListener(){}}});
  return {postMessage:m=>backListeners.forEach(f=>f(m)),onMessage:{addListener:f=>pageListeners.push(f)},onDisconnect:{addListener(){}}};
 }}};
 w.eval(fs.readFileSync(path.join(p,'mediakeys.js'),'utf8'));
 assert.strictEqual(waiting.length,0,'No helper link before a video has played');
 v.play();await settle();assert.strictEqual(waiting.length,1,'Playing video opens the helper link');
 assert.strictEqual(await key(),true);assert(paused,'Key pauses the playing video');
 await settle();assert.strictEqual(await key(),true);assert(!paused,'Key resumes the paused video');
 await settle();assert.strictEqual(await key(),true);assert(paused,'Key pauses again');
 assert(!ghostPaused,'Hidden player is left alone');assert(logs.length,'Add-on reports what it did to the helper log');
 Object.defineProperty(w.document,'visibilityState',{get:()=>'hidden'});w.document.dispatchEvent(new w.Event('visibilitychange'));
 await settle();assert.strictEqual(await key(),false,'A paused video in a background tab is left to the media key');assert(paused);
 dom.window.close();
})().then(()=>{
console.log('PASS: player types incl. 1anime/ArtPlayer; control containers and click handlers; offset correction; pause/seek retention; manual exit; Escape; cleanup; fullscreen button interception, F shortcut, no expansion on playback, and YouTube navigation.');
}).catch(error=>{console.error(error);process.exit(1);});
// Video Viewer hand-over (viewer.js): which playlist is passed on, and the page's video while the viewer has it.
(async()=>{
 const dom=new JSDOM('<html><body><video id="main"><track kind="subtitles" src="https://cdn.example/en.vtt" srclang="en" label="English"><track kind="metadata" src="https://cdn.example/thumbs.vtt"><track kind="subtitles" src="" label="Arabic"><track kind="subtitles" label="Bangla"></video></body></html>',{url:'https://beta.0neko.cc/watch/1/2',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,v=w.document.querySelector('#main'),sent=[];
 v.getBoundingClientRect=()=>({width:1000,height:600,left:0,top:0});
 let paused=false,time=120,active=false;
 Object.defineProperty(v,'paused',{get:()=>paused});Object.defineProperty(v,'duration',{get:()=>1400});
 Object.defineProperty(v,'currentTime',{get:()=>time,set:value=>{time=value;}});
 Object.defineProperty(v,'currentSrc',{get:()=>'blob:https://beta.0neko.cc/1'});
 Object.defineProperty(w.navigator,'userActivation',{get:()=>({isActive:active})});
 v.pause=()=>{paused=true;};v.play=()=>{paused=false;v.dispatchEvent(new w.Event('playing'));return Promise.resolve();};
 w.browser={runtime:{sendMessage:m=>{sent.push(m);return Promise.resolve();}}};
 const files={'https://cdn.example/ep2/master.m3u8':'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n1080/index.m3u8\n#EXT-X-MEDIA:TYPE=AUDIO,URI="audio/index.m3u8"',
  'https://cdn.example/ep2/1080/index.m3u8':'#EXTM3U\n#EXTINF:4,\nseg1.ts','https://cdn.example/ep2/audio/index.m3u8':'#EXTM3U\n#EXTINF:4,\na1.ts',
  'https://cdn.example/ep1/master.m3u8':'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n1080/index.m3u8','https://cdn.example/solo.m3u8':'#EXTM3U\n#EXTINF:4,\nseg1.ts'};
 w.fetch=url=>Promise.resolve(files[url]?{ok:true,text:async()=>files[url]}:{ok:false});
 w.eval(fs.readFileSync(path.join(p,'viewer.js'),'utf8'));
 assert.deepStrictEqual(sent.map(m=>m.event),['present'],'A video already playing when the script arrives is reported (so YouTube can be worked out ahead)');sent.length=0;
 const media=w.__fillBrowserMedia,info=media.info();
 assert.strictEqual(info.time,120);assert.strictEqual(info.subs.map(s=>s.url).join(),'https://cdn.example/en.vtt','Only real subtitle tracks are passed on (not ones with no file of their own, which read as the page)');
 const pick=async urls=>(await media.probe(urls)).url;
 assert.strictEqual(await pick(['https://cdn.example/ep2/1080/index.m3u8','https://cdn.example/ep2/master.m3u8','https://cdn.example/ep1/master.m3u8']),'https://cdn.example/ep2/master.m3u8','The quality list that names the newest playlist is chosen');
 assert.strictEqual(await pick(['https://cdn.example/ep2/audio/index.m3u8','https://cdn.example/ep1/master.m3u8','https://cdn.example/ep2/master.m3u8']),'https://cdn.example/ep2/master.m3u8','A separate audio playlist leads to its quality list too');
 assert.strictEqual(await pick(['https://cdn.example/solo.m3u8','https://cdn.example/ep1/master.m3u8']),'https://cdn.example/solo.m3u8','An older episode\'s list is not used for a newer single playlist');
 assert.strictEqual(await pick(['https://cdn.example/gone.m3u8']),'https://cdn.example/gone.m3u8','An unreadable playlist is still passed on');
 const glow=w.document.createElement('canvas');glow.getBoundingClientRect=()=>({width:1400,height:800,left:-200,top:-100});w.document.body.appendChild(glow);
 assert(media.hold());assert(glow.style.visibility==='hidden','An ambient glow canvas over the video is hidden with it');assert(paused,'The page\'s copy is paused while the viewer shows it');
 const cover=()=>w.document.querySelector('[data-fill-browser-cover]');
 assert(cover()&&cover().style.display==='flex'&&cover().style.width==='1000px','The page copy is covered while the viewer shows it');
 let reached=false;v.addEventListener('click',()=>{reached=true;});cover().dispatchEvent(new w.MouseEvent('click',{bubbles:true}));assert(!reached,'A click on the cover does not reach the page');
 v.play();assert(paused,'The site starting it again by itself is kept quiet');assert(!sent.length);
 active=true;v.play();assert(paused,'A click or key that plays the page copy does not take the video back');assert(!sent.length);active=false;
 media.release({time:300});assert.strictEqual(time,300,'The page continues from where the viewer got to');assert(paused);assert(!cover(),'The cover goes when the page takes the video back');assert.strictEqual(glow.style.visibility,'','The glow comes back with it');
 media.info();media.hold();media.finish();assert(time>1399&&!paused,'At the end the page is sent to its end, playing');assert(!sent.length,'That push is not taken for a new video');
 time=3;v.dispatchEvent(new w.Event('playing'));assert.strictEqual(sent.at(-1).event,'playing','The next video in the same element is reported');
 dom.window.close();
 console.log('PASS: viewer hand-over (playlist choice, hold, release, finish, next video).');
})().catch(error=>{console.error(error);process.exit(1);});
// Fullscreen on any site goes to the viewer: what got into real fullscreen with a
// video in it is left at once and handed over; anything else, or window-fill mode, is not.
(async()=>{
 const run=async(mode,markup)=>{
  const dom=new JSDOM('<html><body>'+markup+'</body></html>',{url:'https://unknown.example/watch',runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window,sent=[];let exited=0;
  for(const v of w.document.querySelectorAll('video'))v.getBoundingClientRect=()=>({width:800,height:450,left:0,top:0});
  w.browser={runtime:{sendMessage:m=>{if(m.type==='fill-browser-mode')return Promise.resolve(mode);sent.push(m);return Promise.resolve();}},storage:{onChanged:{addListener(){}}}};
  w.eval(fs.readFileSync(path.join(p,'fullscreen.js'),'utf8'));
  await new Promise(resolve=>setImmediate(resolve));
  Object.defineProperty(w.document,'fullscreenElement',{get:()=>w.document.getElementById('box')});
  w.document.exitFullscreen=()=>{exited++;return Promise.resolve();};
  w.document.dispatchEvent(new w.Event('fullscreenchange'));
  dom.window.close();
  return {exited,sent};
 };
 let r=await run('viewer','<div id="box"><video></video></div>');
 assert.strictEqual(r.exited,1,'Real fullscreen of a video is left');assert.strictEqual(r.sent.at(-1).command,'toggle','and the video handed to the viewer');
 r=await run('viewer','<div id="box"><canvas></canvas></div>');
 assert(!r.exited&&!r.sent.length,'Fullscreen without a video is left alone');
 r=await run('fill','<div id="box"><video></video></div>');
 assert(!r.exited&&!r.sent.length,'In window-fill mode fullscreen is left alone');
 console.log('PASS: fullscreen on any site goes to the viewer.');
})().catch(error=>{console.error(error);process.exit(1);});
// Where the video is (spot.js): the picture for the viewer, and the whole box it blacks out in the page.
(async()=>{
 const dom=new JSDOM('<html><body><video></video></body></html>',{url:'https://unknown.example/watch',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,v=w.document.querySelector('video'),sent=[];let top=100,seen='visible';
 v.style.objectFit='contain';w.mozInnerScreenX=10;w.mozInnerScreenY=80;w.innerWidth=1200;w.innerHeight=700;
 Object.defineProperty(w,'devicePixelRatio',{value:1.5});
 Object.defineProperty(v,'videoWidth',{get:()=>1600});Object.defineProperty(v,'videoHeight',{get:()=>900});
 Object.defineProperty(w.document,'visibilityState',{get:()=>seen});
 v.getBoundingClientRect=()=>({width:1000,height:450,left:0,top});w.document.elementsFromPoint=()=>[v];
 w.browser={runtime:{sendMessage:m=>{sent.push(m.spot);return Promise.resolve();}}};
 w.eval(fs.readFileSync(path.join(p,'spot.js'),'utf8'));
 const first=w.__fillBrowserSpot.begin(v);
 assert.deepStrictEqual([...first.picture],[165,270,1200,675],'The picture without the bars beside it');
 assert.deepStrictEqual([...first.cover],[15,270,1500,675],'The black covers the bars too');
 top=-50;w.dispatchEvent(new w.Event('scroll'));
 assert.deepStrictEqual([...sent.at(-1).cover],[15,120,1500,600],'It goes along with a scroll at once, and stays inside the page');
 seen='hidden';w.document.dispatchEvent(new w.Event('visibilitychange'));
 assert.strictEqual(sent.at(-1),null,'Another tab in front: told at once');
 w.__fillBrowserSpot.end();const told=sent.length;seen='visible';top=0;w.dispatchEvent(new w.Event('scroll'));
 assert.strictEqual(sent.length,told,'Nothing is told once it is over');
 dom.window.close();
 console.log('PASS: what the viewer shows and what it blacks out in the page.');
})().catch(error=>{console.error(error);process.exit(1);});
// YouTube and Twitch: the viewer is asked to work the stream out while the video plays
// in the page, so a fullscreen press only waits for the stream itself (a short lead).
(async()=>{
 const vm=require('vm');
 const calls=[];let onMessage,waits=0;
 const page={time:100,playing:true};
 const frameApi={
  info:()=>({area:1,playing:page.playing,time:page.time,duration:600,live:false,src:'blob:https://www.youtube.com/x',volume:80,muted:false,rate:1,subs:[],url:'https://www.youtube.com/watch?v=abc123&list=PL9&t=4s',agent:'UA'}),
  sync:o=>({time:o.target,paused:false}),hold:()=>true,settle:()=>true,release:()=>true,
  cover:()=>{calls.push({route:'(page covered)'});return true;}};
 const tab={id:7,url:'https://www.youtube.com/watch?v=abc123&list=PL9&t=4s',title:'A video - YouTube'};
 const sandbox={console,URL,setTimeout:(f,ms)=>setTimeout(f,Math.min(ms||0,20)),clearTimeout,
  fetch:(url,init)=>{const route=url.replace(/^http:\/\/127\.0\.0\.1:\d+/,''),body=JSON.parse(init.body);calls.push({route,body});
   const answer=route==='/prepare'?{prepared:'ready'}:route==='/play'?{session:1,version:1,status:'loading',ready:false}:
    route==='/mirror'?{mirrored:true,asked:0,press:4}:route==='/asked'?new Promise(()=>{}):
    route==='/wait'?(++waits<3?{session:1,version:2,status:'playing',ready:true}:new Promise(()=>{})):route==='/next'?new Promise(()=>{}):{};
   return Promise.resolve(answer).then(value=>({json:async()=>value}));},
  browser:{action:{onClicked:{addListener(){}},setBadgeText:async()=>{},setTitle:async()=>{}},
   runtime:{onMessage:{addListener:f=>onMessage=f},onConnect:{addListener(){}},getBrowserInfo:async()=>({name:'Firefox'}),getManifest:()=>({host_permissions:[]})},
   storage:{local:{get:async()=>({}),set:async()=>{}},session:{get:async()=>({}),set:async()=>{}},onChanged:{addListener(){}}},
   tabs:{get:async()=>tab,onRemoved:{addListener(){}},sendMessage:async()=>{}},
   scripting:{executeScript:async({target,func,args})=>func?[{frameId:0,result:func.toString().includes('__fillBrowserMedia')?frameApi[args[0]]?.(args[1]):false}]:[]}}};
 vm.runInNewContext(fs.readFileSync(path.join(p,'background.js'),'utf8'),sandbox);
 const settle=ms=>new Promise(resolve=>setTimeout(resolve,ms||60));
 await onMessage({type:'fill-browser-viewer',event:'playing'},{tab,url:tab.url,frameId:0});
 await settle();
 const prepared=calls.filter(c=>c.route==='/prepare');
 assert.strictEqual(prepared.length,1,'A YouTube video playing in a tab is worked out ahead');
 assert.strictEqual(prepared[0].body.url,'https://www.youtube.com/watch?v=abc123','Only the video itself, not the playlist or the moment');
 await onMessage({type:'fill-browser-viewer',event:'playing'},{tab:{...tab,id:8,url:'https://www.youtube.com/'},url:'https://www.youtube.com/',frameId:0});
 await settle();
 assert.strictEqual(calls.filter(c=>c.route==='/prepare').length,1,'A home-page preview is not worked out');
 const spot={picture:[0,0,640,360],seen:[0,0,640,360],cover:[0,0,640,380],page:{time:100}};
 await onMessage({type:'fill-browser-command',command:'toggle',spot},{tab,frameId:0});
 await settle(150);
 const play=calls.find(c=>c.route==='/play');
 assert(play,'The press hands the video over');
 assert.strictEqual(play.body.url,'https://www.youtube.com/watch?v=abc123');
 assert(!('prepared' in play.body),'The viewer is not sent the add-on\'s own note');
 assert(play.body.hold&&play.body.time>100&&play.body.time<102.5,'A worked-out video only needs a short lead (got '+play.body.time+')');
 assert(calls.some(c=>c.route==='/pause'&&c.body.paused===false),'The viewer is let go once the page reaches that moment');
 const order=calls.map(c=>c.route),up=order.indexOf('/mirror');
 assert.deepStrictEqual(calls[up].body.cover,[0,0,640,380],'The viewer is told what to black out in the page, with the picture');
 assert(up<order.indexOf('/play'),'before the stream is asked for');
 assert(order.indexOf('(page covered)')>up&&order.indexOf('/uncover')>order.indexOf('(page covered)'),'The viewer\'s black goes only after the page has its own cover');
 assert.strictEqual(calls.find(c=>c.route==='/uncover').body.press,4,'and only the one of this press');
 console.log('PASS: YouTube worked out ahead; the press waits only for the stream.');
})().catch(error=>{console.error(error);process.exit(1);});
// The owner goes on to another page, tab or video while the viewer has one: the page is free at once, and nothing
// on the next one is stopped, covered, made to fill the window or sent to the viewer unless it is picked there.
(async()=>{
 const vm=require('vm');
 const WATCH='https://www.youtube.com/watch?v=one',NEXT='https://www.youtube.com/watch?v=two';
 const spot={picture:[0,0,640,360],seen:[0,0,640,360],cover:[0,0,640,360],page:{time:100}};
 const settle=ms=>new Promise(resolve=>setTimeout(resolve,ms||60));
 // A browser with one tab, and a viewer whose state the test sets.
 const world=(url=WATCH)=>{
  const calls=[],on={},page={url,time:100},tab={id:7,url,title:'A video'};
  let state={session:0,version:1,status:'idle',ready:false},waiting=[],prepared=null,pressed=0,seek=null;
  const tell=change=>{state={...state,...change,version:state.version+1};for(const go of waiting.splice(0))go(state);};
  const event=name=>({addListener:f=>{(on[name]=on[name]||[]).push(f);}});
  const frameApi={
   info:()=>({area:1,playing:true,time:page.time,duration:600,live:false,src:/youtube/.test(page.url)?'blob:x':'https://site.example/clip.mp4',volume:80,muted:false,rate:1,subs:[],url:page.url,agent:'UA'}),
   sync:o=>({time:o.target,paused:false}),hold:()=>({paused:false}),spot:()=>spot,touched:()=>false};
  const sandbox={console,URL,clearTimeout,setTimeout:(f,ms)=>setTimeout(f,ms>=20000?250:Math.min(ms||0,20)),
   fetch:(address,init)=>{const route=address.replace(/^http:\/\/127\.0\.0\.1:\d+/,''),body=JSON.parse(init.body);calls.push({route,body});
    let answer={};
    if(route==='/prepare')answer=prepared||{prepared:'ready'};
    if(route==='/play'){state={session:state.session+1,version:state.version+1,status:'loading',ready:false};answer=state;}
    if(route==='/seek'&&seek)answer=seek;
    if(route==='/mirror')answer={mirrored:true,asked:0,press:4};
    if(route==='/wait')answer=body.version===state.version?new Promise(resolve=>waiting.push(resolve)):state;
    if(route==='/stop'){if(state.status!=='idle')tell({status:'closed',time:50});answer=state;}
    if(route==='/asked'||route==='/next')answer=new Promise(()=>{});
    return Promise.resolve(answer).then(value=>({json:async()=>value}));},
   browser:{action:{onClicked:event('click'),setBadgeText:async()=>{},setTitle:async()=>{}},
    runtime:{onMessage:event('message'),onConnect:event('connect'),getBrowserInfo:async()=>({name:'Firefox'}),getManifest:()=>({host_permissions:[]})},
    storage:{local:{get:async()=>({}),set:async()=>{}},session:{get:async()=>({}),set:async()=>{}},onChanged:event('changed')},
    webRequest:{onSendHeaders:event('request'),onHeadersReceived:event('answer')},
    tabs:{get:async()=>({...tab}),onRemoved:event('removed'),onUpdated:event('updated'),onActivated:event('activated'),sendMessage:async()=>{}},
    scripting:{insertCSS:async()=>{calls.push({route:'(window filled)'});},executeScript:async({func,args})=>{
     if(!func)return [];
     if(!func.toString().includes('__fillBrowserMedia'))return [{frameId:0,result:func.toString().includes('toggle()')?{active:true}:false}];
     if(typeof args[0]!=='string')return [{frameId:0,result:true}];
     calls.push({route:'('+args[0]+')',body:args[1]});return [{frameId:0,result:await(frameApi[args[0]]?.(args[1])??(args[0]!=='touched'))}];}}}};
  vm.runInNewContext(fs.readFileSync(path.join(p,'background.js'),'utf8'),sandbox);
  const say=message=>on.message[0](message,{tab:{...tab},url:page.url,frameId:0});
  return {calls,tell,page,settle,
   count:route=>calls.filter(call=>call.route===route).length,
   at:route=>calls.findIndex(call=>call.route===route),
   hang(){prepared=new Promise(()=>{});},later(){let go;prepared=new Promise(resolve=>go=()=>resolve({prepared:'ready'}));return go;},
   async press(bare){await settle(Math.max(0,pressed+720-Date.now()));pressed=Date.now();say({type:'fill-browser-command',command:'toggle',spot:bare?undefined:spot});await settle();},
   video:more=>{say({type:'fill-browser-viewer',event:'playing',...more});return settle(100);},
   say,
   // Within the page, as YouTube goes about; and a whole new page.
   go(to){tab.url=page.url=to;page.time=0;for(const f of on.updated||[])f(7,{url:to},{...tab});return settle();},
   load(to,typed){for(const f of on.request)f({tabId:7,type:'main_frame',url:to,originUrl:typed?undefined:tab.url,requestHeaders:[]});return this.go(to);},
  frame(frameId){for(const f of on.request)f({tabId:7,type:'sub_frame',frameId,url:'https://embed.example/2',requestHeaders:[]});return settle();},
  close(){for(const f of on.removed)f(7);return settle();},touch(){frameApi.touched=()=>true;},slow(name){const was=frameApi[name];let go;const until=new Promise(resolve=>go=resolve);frameApi[name]=argument=>until.then(()=>was(argument));return go;},
  late(){frameApi.sync=o=>o.now?{time:300,paused:false}:{late:true,time:300,rate:1,duration:600};},
  slowSeek(){let go;seek=new Promise(resolve=>go=()=>resolve({}));return go;},
   async over(){await this.press();tell({status:'playing',ready:true});await settle(100);assert(this.count('(cover)'),'The viewer took over');}};
 };
 let w=world();await w.over();
 for(const how of ['go','load']){
  w=world();await w.over();await w[how](NEXT);
  assert(w.count('(drop)'),how+': the page left is let go of');
  assert.strictEqual(w.count('/stop'),0,how+': the viewer plays on');
  await w.video();
  assert.strictEqual(w.count('/play'),1,how+': the next video is not taken from the page');
  await w.press();
  assert.strictEqual(w.count('/play'),2,how+': picked, it is, at the first press');
 }
 // Left while the viewer is still loading: the page is free, and the viewer goes on alone.
 for(const how of ['go','load']){
  w=world();await w.press();assert.strictEqual(w.count('/play'),1);
  await w[how](NEXT);
  assert(w.count('/unmirror')&&w.count('/uncover')&&w.count('(drop)'),how+': the black and the picture go at once');
  assert(w.calls.some(c=>c.route==='/pause'&&c.body.paused===false),how+': the viewer does not wait for the page any more');
  const before=w.count('(sync)')+w.count('(hold)')+w.count('(cover)');
  w.tell({status:'playing',ready:true});await w.settle(400);
  assert.strictEqual(w.count('(sync)')+w.count('(hold)')+w.count('(cover)'),before,how+': the new page is not stopped or covered');
  await w.video();assert.strictEqual(w.count('/play'),1);assert.strictEqual(w.count('(window filled)'),0);
 }
 // Left before the stream was even worked out.
 w=world();let go=w.later();await w.press();assert.strictEqual(w.count('/play'),0);
 await w.go(NEXT);go();await w.settle();
 const play=w.calls.find(c=>c.route==='/play');
 assert(play&&play.body.url===WATCH&&!play.body.hold,'What was picked plays in the viewer, held for no page');
 w.tell({status:'playing',ready:true});await w.settle();
 assert.strictEqual(w.count('(hold)')+w.count('(cover)')+w.count('(sync)'),0);
 // The address changes, the video does not (the moment or playlist in it).
 w=world();await w.over();await w.go(WATCH+'&t=30s');assert.strictEqual(w.count('(drop)'),0,'Still the same video');
 // No picture, or an error: the page has its video back and is not taken over by it.
 w=world();await w.press();await w.settle(400);
 assert(w.count('/stop')&&w.count('(release)'),'No picture in time: given back');assert.strictEqual(w.count('(window filled)'),0,'The window is not filled');
 w=world();await w.press();w.tell({status:'error',error:'x'});await w.settle();
 assert(w.count('(release)'));assert.strictEqual(w.count('(window filled)'),0,'nor after an error');
 // Another video on the page itself (a preview under the mouse) is not a pick either.
 w=world();await w.over();await w.video();assert.strictEqual(w.count('/play'),1,'A video that starts by itself is left alone');
 w=world();await w.over();await w.video({moved:true});await w.press();assert.strictEqual(w.count('/play'),2,'Another in the place of the one handed over: a press picks it');
 // The next episode is still followed, when the last one ended and the site goes on by itself.
 for(const how of ['go','load']){
  w=world();await w.over();w.tell({status:'ended'});await w.settle();await w[how](NEXT);await w.video();
  assert.strictEqual(w.count('/play'),2,how+': the next episode follows');
  w=world();await w.over();w.tell({status:'ended'});await w.settle();
  if(how==='load')w.say({type:'fill-browser-viewer',event:'leaving'});
  await w[how](NEXT);await w.video({byHand:how==='go'});
  assert.strictEqual(w.count('/play'),1,how+': not one chosen by hand');
  w=world();await w.over();await w[how](NEXT);w.tell({status:'ended'});await w.settle();await w.video();
  assert.strictEqual(w.count('/play'),1,how+': nor one on a page gone to before the end');
 }
 // Picked on the next page while the last pick is still being worked out: that one goes to the viewer, only.
 w=world();go=w.later();await w.press();await w.go(NEXT);go();w.settle();await w.press();
 assert.strictEqual(w.calls.filter(c=>c.route==='/play').at(-1)?.body.url,NEXT,'The press on the next page counts');
 w=world();const never=w.later();await w.press();await w.go(NEXT);await w.press();never();await w.settle(150);
 assert.deepStrictEqual(w.calls.filter(c=>c.route==='/play').map(c=>c.body.url),[NEXT],'also while the first is being worked out');
 // The next episode is another page by its number in the address, or by the player's frame loading anew.
 const SHOW='https://site.example/watch/21?ep=1';
 for(const how of ['go','frame']){
  w=world(SHOW);await w.over();await(how==='go'?w.go('https://site.example/watch/21?ep=2'):w.frame(0));
  assert(w.count('(drop)'),how);await w.press();assert.strictEqual(w.count('/play'),2,how+': one press picks it');
 }
 // Left while the page is asked to stop a second time.
 w=world();w.late();const seeked=w.slowSeek();await w.press();w.tell({status:'playing',ready:true});await w.settle(100);
 assert.strictEqual(w.count('/seek'),1);await w.go(NEXT);const syncs=w.count('(sync)');seeked();await w.settle(100);
 assert.strictEqual(w.count('(sync)'),syncs,'The next page is not asked to stop');
 // Left while it is looked at where the video is (a press on the toolbar): no black over the next page.
 w=world();const looked=w.slow('spot');await w.press(true);await w.go(NEXT);looked();await w.settle(100);
 assert.strictEqual(w.count('/mirror'),0);assert(w.count('/play'),'It still goes to the viewer');
 // The tab closed: with its page still there the viewer closes too, not when it had gone on.
 w=world();await w.over();await w.close();assert.strictEqual(w.count('/stop'),1);
 w=world();await w.over();await w.go(NEXT);await w.close();assert.strictEqual(w.count('/stop'),0);
 // After the end: an address typed, or a page just clicked in, is the owner's choice.
 w=world();await w.over();w.tell({status:'ended'});await w.settle();await w.load('https://other.example/',true);await w.video();assert.strictEqual(w.count('/play'),1);
 w=world();await w.over();w.tell({status:'ended'});await w.settle();w.touch();await w.go(NEXT);await w.video();assert.strictEqual(w.count('/play'),1);
 // Paused at the press and left: what the viewer does then is not up to the page any more.
 w=world();await w.press();await w.go(NEXT);assert.strictEqual(w.calls.find(c=>c.route==='/pause').body.paused,false);
 console.log('PASS: the page is free while the viewer has its video.');
})().catch(error=>{console.error(error);process.exit(1);});
// The page's side of that: what drop() lets go of.
(async()=>{
 const make=()=>{
  const dom=new JSDOM('<html><body><video></video></body></html>',{url:'https://www.youtube.com/watch?v=one',runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window,v=w.document.querySelector('video'),sent=[],now={paused:false,time:100,duration:600};
  v.getBoundingClientRect=()=>({width:1000,height:600,left:0,top:0});
  Object.defineProperty(v,'paused',{get:()=>now.paused});Object.defineProperty(v,'duration',{get:()=>now.duration});
  Object.defineProperty(v,'currentTime',{get:()=>now.time,set:value=>{now.time=value;}});
  Object.defineProperty(v,'currentSrc',{get:()=>'blob:the-same'});
  v.pause=()=>{now.paused=true;};v.play=()=>{now.paused=false;v.dispatchEvent(new w.Event('playing'));return Promise.resolve();};
  w.browser={runtime:{sendMessage:m=>{sent.push(m);return Promise.resolve();}}};
  w.eval(fs.readFileSync(path.join(p,'viewer.js'),'utf8'));sent.length=0;
  return {w,v,sent,now,media:w.__fillBrowserMedia,covered:()=>!!w.document.querySelector('[data-fill-browser-cover]'),end:()=>dom.window.close()};
 };
 // YouTube can put the next video into the same element without emptying it.
 let t=make();t.media.info();t.media.hold();assert(t.covered());
 t.w.history.pushState({},'','/watch?v=two');t.now.time=0;t.now.duration=300;t.v.play();
 assert(!t.now.paused&&!t.covered(),'Another video on another page plays, uncovered');
 assert(t.sent.some(m=>m.event==='playing'&&m.moved),'and the background script is told');t.end();
 t=make();t.media.info();t.media.hold();t.media.drop();assert(!t.covered());t.v.play();assert(!t.now.paused,'Nothing holds the page after drop()');t.end();
 // Left during the wait: the picked video goes quiet in the page; the next one does not.
 t=make();t.media.info();t.media.drop();assert(t.now.paused,'The picked video does not play on beside the viewer');t.end();
 t=make();t.media.info();t.now.time=0;t.now.duration=300;t.media.drop();assert(!t.now.paused,'The next video is not stopped');t.end();
 t=make();t.media.info();const waits=t.media.sync({target:101,from:100});t.media.drop();t.now.paused=false;t.now.time=0;t.now.duration=300;
 assert.deepStrictEqual({...(await waits)},{changed:true},'A stop still waited for is off');assert(!t.now.paused);t.end();
 t=make();assert.strictEqual(t.media.hold(),false);assert.deepStrictEqual({...t.media.sync({now:true})},{changed:true});assert(!t.now.paused,'A page nothing was picked on is never stopped');t.end();
 // A page kept by the browser for the Back button is not black when it comes back.
 t=make();t.media.info();t.media.hold();t.w.dispatchEvent(new t.w.Event('pagehide'));assert(!t.covered(),'Leaving the page takes the cover off');
 assert(!t.sent.some(m=>m.event==='leaving'),'gone by itself');t.end();
 t=make();t.w.dispatchEvent(new t.w.Event('pointerdown'));t.w.dispatchEvent(new t.w.Event('pagehide'));assert(t.sent.some(m=>m.event==='leaving'),'left by hand');t.end();
 console.log('PASS: what the page lets go of when it is left.');
})().catch(error=>{console.error(error);process.exit(1);});
