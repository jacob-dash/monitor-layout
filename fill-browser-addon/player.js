(() => {
  if (window !== window.top || window.__fillBrowserController) return;
  const prefix = 'pepsi-window-player';
  const titlePrefix = '[Window Video] ';
  let cleanup = null, suppressAuto = false, currentTarget = null, relocating = false;
  function hide() { if (cleanup) cleanup(); }
  function show() {
    if (cleanup && !currentTarget.isConnected) hide();
    if (cleanup) return {active:true};
    const candidates = [...document.querySelectorAll('video,iframe,strmcx-embed')].filter(el => {
      const r=el.getBoundingClientRect(), s=getComputedStyle(el);
      return r.width>120 && r.height>80 && s.display!=='none' && s.visibility!=='hidden';
    });
    const area=el=>{const r=el.getBoundingClientRect();return r.width*r.height;};
    candidates.sort((a,b)=>area(b)-area(a));
    // A known player frame wins over a larger frame elsewhere on the page
    // (miruro's comment section grows taller than its player).
    const media=candidates.find(el=>el.matches('iframe#eplayer,strmcx-embed')) || candidates[0];
    if(!media) return {error:'No visible player found.'};
    // miruro: the player frame sits in the shadow root of a <strmcx-embed>
    // element, out of reach of selectors; that element is handled as the frame.
    const embed=media.matches('iframe,strmcx-embed');
    const target=embed ? media :
      media.closest('.html5-video-player,.video-player') ||
      media.closest('.jwplayer,.plyr,.video-js,[data-a-target="video-player"]') ||
      (location.hostname==='beta.0neko.cc' && media.closest('.player[role="region"]')) ||
      // anilast: the 16:9 box that holds the video and its control bar (what its own fullscreen expands).
      (/(^|\.)anilast\.xyz$/.test(location.hostname) && media.closest('.aspect-video.select-none')) ||
      // 1anime: the shell around its ArtPlayer, which also holds the site's loading and error notices.
      (/(^|\.)1anime\.app$/.test(location.hostname) && media.closest('.watch-player-shell')) ||
      media.closest('.art-video-player') || media;
    const mediaPath=[];
    for(let el=media.parentElement;media!==target && el && el!==target;el=el.parentElement){
      mediaPath.push(el);el.classList.add(prefix+'-media-path');
    }
    currentTarget=target;
    const ancestors=[];
    for(let el=target.parentElement;el;el=el.parentElement) ancestors.push(el);
    // Hide only sibling branches. Do not override visibility inside the player:
    // native control bars and settings menus depend on their own visibility rules.
    const hidden=[];
    for(let child=target;child.parentElement;child=child.parentElement){
      for(const sibling of child.parentElement.children){
        if(sibling!==child && !['SCRIPT','STYLE','LINK'].includes(sibling.tagName)){
          sibling.classList.add(prefix+'-hidden');hidden.push(sibling);
        }
      }
    }
    // Native players can retain a compositor clip from their original page
    // container even after fixed-position bounds are corrected. Place the whole
    // player (including controls) directly under the page/React root. Keep
    // embedded iframes in place, since moving an iframe reloads its document.
    const originalParent=target.parentElement, originalNext=target.nextSibling;
    const portalRoot=(location.hostname.endsWith('twitch.tv') || location.hostname==='beta.0neko.cc') ?
      (document.getElementById('root') || document.body) : document.body;
    const relocate=parent=>{
      const live=[...target.querySelectorAll('video')].filter(v=>!v.paused&&!v.ended);
      relocating=true;
      if(parent===originalParent && originalNext?.parentNode===parent)parent.insertBefore(target,originalNext);
      else parent.append(target);
      for(const v of live){const pending=v.play();if(pending)pending.catch(()=>{});}
      setTimeout(()=>{relocating=false;},250);
    };
    // ArtPlayer empties its own container whenever it rebuilds (new source or
    // episode), and React owns the 1anime shell, so a player moved elsewhere
    // would be left behind. Those stay in place, like iframes.
    const inPlace=embed || target.matches('.watch-player-shell,.art-video-player');
    const portaled=!inPlace && target!==media && target.parentElement!==portalRoot;
    if(portaled)relocate(portalRoot);
    // Twitch renders its settings menu in a separate React portal. Keep that
    // native menu above the expanded player, with its event handlers intact.
    const popups=new Set(), popupPaths=new Set();
    const twitch=location.hostname.endsWith('twitch.tv');
    const liftPopups=()=>{
      if(!twitch)return;
      for(const menu of document.querySelectorAll('[role="menu"]')){
        if(target.contains(menu) || !/Video Player Settings/i.test((menu.getAttribute('aria-label')||'')+' '+menu.textContent))continue;
        popups.add(menu);menu.classList.add(prefix+'-popup');
        // Keep React's portal ancestry intact so delegated settings events work.
        for(let el=menu.parentElement;el && el!==document.body;el=el.parentElement){
          popupPaths.add(el);el.classList.remove(prefix+'-hidden');
          el.classList.add(prefix+'-popup-path');
        }
      }
    };
    const popupObserver=new MutationObserver(liftPopups);
    if(twitch)popupObserver.observe(document.body,{childList:true,subtree:true});
    liftPopups();
    const savedOffsets=['--fb-left','--fb-top'].map(name=>[name,target.style.getPropertyValue(name),target.style.getPropertyPriority(name)]);
    let fitFrame=0;
    const fit=()=>{
      target.style.setProperty('--fb-left','0px');
      target.style.setProperty('--fb-top','0px');
      const rect=target.getBoundingClientRect();
      // Correct remaining fixed-position containing blocks without reparenting
      // an iframe (reparenting would restart its video).
      target.style.setProperty('--fb-left',`${-rect.left || 0}px`);
      target.style.setProperty('--fb-top',`${-rect.top || 0}px`);
    };
    const queueFit=()=>{cancelAnimationFrame(fitFrame);fitFrame=requestAnimationFrame(fit);};
    const scroll=[scrollX,scrollY];
    const markTitle=()=>{
      if(!document.title.startsWith(titlePrefix)) document.title=titlePrefix+document.title;
    };
    const titleObserver=new MutationObserver(markTitle);
    markTitle();
    titleObserver.observe(document.head,{childList:true,subtree:true,characterData:true});
    // A site can rebuild its player while it fills the window; do not leave the
    // rest of the page hidden around a player that is gone.
    const gone=setInterval(()=>{if(!target.isConnected)hide();},500);
    cleanup=()=>{
      clearInterval(gone);
      titleObserver.disconnect();
      popupObserver.disconnect();
      popups.forEach(el=>el.classList.remove(prefix+'-popup'));
      popupPaths.forEach(el=>el.classList.remove(prefix+'-popup-path'));
      if(portaled && originalParent.isConnected)relocate(originalParent);
      cancelAnimationFrame(fitFrame);
      window.removeEventListener('resize',queueFit);
      hidden.forEach(el=>el.classList.remove(prefix+'-hidden'));
      mediaPath.forEach(el=>el.classList.remove(prefix+'-media-path'));
      for(const [name,value,priority] of savedOffsets){
        if(value)target.style.setProperty(name,value,priority);else target.style.removeProperty(name);
      }
      if(document.title.startsWith(titlePrefix)) document.title=document.title.slice(titlePrefix.length);
      document.documentElement.classList.remove(prefix+'-root');
      target.classList.remove(prefix+'-target');
      target.removeAttribute('data-pepsi-window-player');
      ancestors.forEach(el=>el.classList.remove(prefix+'-path'));
      ancestors.forEach(el=>el.classList.remove(prefix+'-iframe-path'));
      cleanup=null;currentTarget=null;window.scrollTo(...scroll);
    };
    ancestors.forEach(el=>el.classList.add(prefix+'-path'));
    if(inPlace)ancestors.forEach(el=>{
      if(el!==document.body && el!==document.documentElement)el.classList.add(prefix+'-iframe-path');
    });
    target.classList.add(prefix+'-target');
    // React replaces the beta player's className when its controls hide on
    // mouseleave/blur. A separate attribute survives those normal updates.
    target.setAttribute('data-pepsi-window-player','');
    document.documentElement.classList.add(prefix+'-root');
    fit();queueFit();window.addEventListener('resize',queueFit);
    return {active:true};
  }
  const api={
    toggle(){if(cleanup){suppressAuto=true;hide();return {active:false};}suppressAuto=false;return show();},
    playback(){return {active:!!cleanup};},
    exit(){suppressAuto=true;hide();},
    reset(){suppressAuto=false;hide();},
    get active(){return !!cleanup;}
  };
  window.__fillBrowserController=api;
  document.addEventListener('keydown',e=>{if(e.key==='Escape')api.exit();},true);
  window.addEventListener('hashchange',()=>{suppressAuto=false;hide();});
})();
