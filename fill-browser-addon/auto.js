(() => {
  if(window.__fillBrowserAuto) return;
  window.__fillBrowserAuto=true;
  const fullscreenSelector='[data-plyr="fullscreen"],.jw-icon-fullscreen,.ytp-fullscreen-button,[data-a-target="player-fullscreen-button"],.vjs-fullscreen-control'+
    (location.hostname==='beta.0neko.cc' ? ',.player button[aria-label="Enter fullscreen"],.player button[aria-label="Exit fullscreen"]' : '')+
    // anilast's own player: one "Fullscreen" button in its control bar for both entering and leaving.
    (/(^|\.)anilast\.xyz$/.test(location.hostname) ? ',.aspect-video.select-none button[aria-label="Fullscreen"]' : '');
  const send=command=>browser.runtime.sendMessage({type:'fill-browser-command',command}).catch(()=>{});
  const intercept=(event,command='toggle')=>{
    event.preventDefault();event.stopImmediatePropagation();send(command);
  };
  // Capture before site handlers so their fullscreen buttons retain their place
  // in the native control bar but toggle the existing browser window instead.
  window.addEventListener('click',event=>{
    if(event.target instanceof Element && event.target.closest(fullscreenSelector))intercept(event);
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
    browser.runtime.onMessage.addListener(message=>{
      if(message.type!=='fill-browser-command')return;
      const api=window.__fillBrowserController;
      if(message.command==='toggle')return Promise.resolve(api.toggle());
      if(message.command==='exit'){api.exit();return Promise.resolve({active:false});}
    });
    document.addEventListener('yt-navigate-start',()=>window.__fillBrowserController.reset());
    let lastURL=location.href;
    setInterval(()=>{
      if(location.href===lastURL)return;
      lastURL=location.href;window.__fillBrowserController.reset();
    },1000);
  }
})();
