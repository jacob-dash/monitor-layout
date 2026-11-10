/* Fill browser content with the existing player; run again to restore. */
(() => {
  const key = '__pepsiWindowPlayer';
  if (window[key]) { window[key](); return; }
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 120 && r.height > 80 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const candidates = [...document.querySelectorAll('video, iframe')].filter(visible);
  candidates.sort((a,b) => {
    const area = el => { const r=el.getBoundingClientRect(); return r.width*r.height; };
    return area(b)-area(a);
  });
  const media = document.querySelector('iframe#eplayer') || candidates[0];
  if (!media) { alert('No visible video player found on this page.'); return; }
  const target = media.tagName === 'IFRAME' ? media :
    (media.closest('.jwplayer, .plyr, .video-js, .html5-video-player, [data-a-target="video-player"]') || media);
  const prefix = 'pepsi-window-player';
  const ancestors=[];
  for (let el=target.parentElement; el; el=el.parentElement) ancestors.push(el);
  const style=document.createElement('style');
  style.textContent=`
    html.${prefix}-root, html.${prefix}-root body { overflow:hidden!important; background:#000!important; }
    html.${prefix}-root body * { visibility:hidden!important; }
    html.${prefix}-root .${prefix}-path {
      transform:none!important; filter:none!important; perspective:none!important;
      contain:none!important; content-visibility:visible!important;
      overflow:visible!important; clip:auto!important; clip-path:none!important;
      opacity:1!important; isolation:auto!important; z-index:auto!important;
    }
    html.${prefix}-root .${prefix}-target, html.${prefix}-root .${prefix}-target * { visibility:visible!important; }
    html.${prefix}-root .${prefix}-target {
      position:fixed!important; inset:0!important; width:100vw!important; height:100vh!important;
      min-width:0!important; min-height:0!important; max-width:none!important; max-height:none!important;
      margin:0!important; padding:0!important; border:0!important; border-radius:0!important;
      transform:none!important; aspect-ratio:auto!important; background:#000!important;
      z-index:2147483646!important; box-sizing:border-box!important;
    }
    html.${prefix}-root video.${prefix}-target,
    html.${prefix}-root .${prefix}-target video { width:100%!important; height:100%!important; object-fit:contain!important; }
    html.${prefix}-root .${prefix}-exit {
      visibility:visible!important; position:fixed!important; top:8px!important; right:8px!important;
      z-index:2147483647!important; color:white!important; background:rgba(20,20,20,.8)!important;
      border:1px solid #777!important; border-radius:6px!important; padding:7px 12px!important;
      font:13px system-ui!important; cursor:pointer!important; opacity:.45!important;
    }
    html.${prefix}-root .${prefix}-exit:hover, html.${prefix}-root .${prefix}-exit:focus { opacity:1!important; }
  `;
  const exit=document.createElement('button');
  exit.className=prefix+'-exit'; exit.textContent='Exit window view';
  exit.title='Restore page layout (or use Fill browser again)';
  const scroll=[scrollX,scrollY];
  const cleanup=()=>{
    document.documentElement.classList.remove(prefix+'-root');
    target.classList.remove(prefix+'-target');
    ancestors.forEach(el=>el.classList.remove(prefix+'-path'));
    style.remove();exit.remove();
    document.removeEventListener('keydown',escape,true);
    window.removeEventListener('hashchange',cleanup);
    delete window[key]; window.scrollTo(...scroll);
  };
  const escape=e=>{ if(e.key==='Escape')cleanup(); };
  window[key]=cleanup;
  ancestors.forEach(el=>el.classList.add(prefix+'-path'));
  target.classList.add(prefix+'-target');
  document.documentElement.classList.add(prefix+'-root');
  (document.head||document.documentElement).append(style);
  document.body.append(exit);
  exit.addEventListener('click',cleanup);
  document.addEventListener('keydown',escape,true);
  window.addEventListener('hashchange',cleanup);
})();
