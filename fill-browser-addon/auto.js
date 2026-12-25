(() => {
  if(window.__fillBrowserAuto) return;
  window.__fillBrowserAuto=true;
  const fullscreenSelector='[data-plyr="fullscreen"],.jw-icon-fullscreen,.ytp-fullscreen-button,[data-a-target="player-fullscreen-button"],.vjs-fullscreen-control'+
    // ArtPlayer (1anime's own player and its flixcloud embeds): the fullscreen and "web fullscreen" buttons.
    ',.art-control-fullscreen,.art-control-fullscreenWeb'+
    // Vidstack (miruro's strm.cx player frame).
    ',media-fullscreen-button,.vds-fullscreen-button'+
    (location.hostname==='beta.0neko.cc' ? ',.player button[aria-label="Enter fullscreen"],.player button[aria-label="Exit fullscreen"]' : '')+
    // anilast's own player: one "Fullscreen" button in its control bar for both entering and leaving.
    (/(^|\.)anilast\.xyz$/.test(location.hostname) ? ',.aspect-video.select-none button[aria-label="Fullscreen"]' : '');
  // A press that goes to the Video Viewer says at once where the video is (spot.js).
  const where=command=>{try{return command==='toggle'&&window.__fillBrowserViewerMode?window.__fillBrowserSpot.begin():null;}catch(error){return null;}};
  const send=command=>browser.runtime.sendMessage({type:'fill-browser-command',command,spot:where(command)}).catch(()=>{});
  const intercept=(event,command='toggle')=>{
    event.preventDefault();event.stopImmediatePropagation();send(command);
  };
  // Capture before site handlers so their fullscreen buttons retain their place
  // in the native control bar but toggle the existing browser window instead.
  // ArtPlayer has no double-click handler: it counts two clicks on the video
  // within 300 ms and goes to real fullscreen on the second. Swallow that click;
  // the double-click handler below then fills the window instead.
  let artClick=0;
  window.addEventListener('click',event=>{
    if(!(event.target instanceof Element))return;
    if(event.target.closest(fullscreenSelector)){intercept(event);return;}
    if(!event.target.matches('video.art-video'))return;
    const now=Date.now(),quick=now-artClick<=300;
    artClick=now;
    if(quick){event.preventDefault();event.stopImmediatePropagation();}
  },true);
  // Vidstack (miruro) acts on the release of the pointer or key, before any
  // click: left alone, its button and F key also go to real fullscreen.
  const vidstack='media-fullscreen-button,.vds-fullscreen-button';
  for(const type of ['pointerup','touchend'])window.addEventListener(type,event=>{
    if(event.target instanceof Element && event.target.closest(vidstack))event.stopImmediatePropagation();
  },true);
  window.addEventListener('keyup',event=>{
    if(!(event.target instanceof Element) || !document.querySelector('media-player'))return;
    if(event.target.closest('input,textarea,select,[contenteditable="true"],[role="textbox"]'))return;
    if(event.key.toLowerCase()==='f'&&!event.ctrlKey&&!event.altKey&&!event.metaKey)event.stopImmediatePropagation();
  },true);
  window.addEventListener('dblclick',event=>{
    if(event.target instanceof Element && event.target.matches('video,.jw-video,.html5-video-container'))intercept(event);
  },true);
  window.addEventListener('keydown',event=>{
    if(event.target instanceof Element && event.target.closest('input,textarea,select,[contenteditable="true"],[role="textbox"]'))return;
    if(event.key==='Escape'){send('exit');return;}
    if(event.key.toLowerCase()==='f'&&!event.ctrlKey&&!event.altKey&&!event.metaKey && document.querySelector('video'))intercept(event);
  },true);
  if(window===window.top){
    let commandToggle=0,netToggle=0,viewerMode=false;
    // Where a fullscreen press goes is the background script's choice: fill this
    // window, or hand the video to the Video Viewer helper.
    try{
      const asked=browser.runtime.sendMessage({type:'fill-browser-mode'});
      if(asked)asked.then(chosen=>{viewerMode=chosen==='viewer';}).catch(()=>{});
    }catch(error){}
    browser.runtime.onMessage.addListener(message=>{
      if(message.type!=='fill-browser-command')return;
      const api=window.__fillBrowserController;
      if(message.command==='toggle'){
        // One press can arrive twice: as this command and as real fullscreen
        // (handled below). Act on whichever comes first.
        if(Date.now()-netToggle<700)return Promise.resolve({active:api.active});
        commandToggle=Date.now();return Promise.resolve(api.toggle());
      }
      if(message.command==='exit'){api.exit();return Promise.resolve({active:false});}
    });
    document.addEventListener('yt-navigate-start',()=>window.__fillBrowserController.reset());
    // 1anime plays most sources in a frame from another site. Where this add-on
    // cannot run inside that frame, its fullscreen button takes the frame to real
    // fullscreen; undo that and fill the window instead. The same catches the
    // ways into fullscreen that are not intercepted in miruro's player frame
    // (a double-click on its video).
    if(/(^|\.)(1anime\.app|miruro\.cx)$/.test(location.hostname))document.addEventListener('fullscreenchange',()=>{
      const el=document.fullscreenElement;
      if(!(el instanceof HTMLIFrameElement || el?.matches('strmcx-embed')))return;
      const pending=document.exitFullscreen();if(pending)pending.catch(()=>{});
      if(viewerMode){send('toggle');return;}
      if(Date.now()-commandToggle<700)return;
      netToggle=Date.now();window.__fillBrowserController.toggle();
    });
    let lastURL=location.href;
    setInterval(()=>{
      if(location.href===lastURL)return;
      lastURL=location.href;window.__fillBrowserController.reset();
    },1000);
  }
})();
