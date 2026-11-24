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
const css=fs.readFileSync(path.join(p,'player.css'),'utf8');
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
console.log('PASS: four player types; control containers and click handlers; offset correction; pause/seek retention; manual exit; Escape; cleanup; fullscreen button interception, F shortcut, no expansion on playback, and YouTube navigation.');
}).catch(error=>{console.error(error);process.exit(1);});
