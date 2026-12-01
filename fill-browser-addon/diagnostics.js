(async()=>{
 const select=document.getElementById('mode');
 select.value=(await browser.storage.local.get('mode')).mode||'auto';
 select.addEventListener('change',()=>browser.storage.local.set({mode:select.value}));
})();
(async()=>{
 const tabs=await browser.tabs.query({url:['https://0neko.cc/*','https://*.0neko.cc/*','https://1anime.app/*','https://*.1anime.app/*','https://miruro.cx/*','https://*.miruro.cx/*','https://*.youtube.com/*','https://*.twitch.tv/*']});
 const result=[];
 for(const tab of tabs){try{
  const frames=await browser.scripting.executeScript({target:{tabId:tab.id},func:()=>{
   const target=document.querySelector('[data-pepsi-window-player]');
   const rect=el=>{const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height];};
   const info=el=>{const s=getComputedStyle(el);return {tag:el.tagName,cls:el.className,rect:rect(el),position:s.position,top:s.top,left:s.left,transform:s.transform,zoom:s.zoom,pointer:s.pointerEvents,visibility:s.visibility,opacity:s.opacity,style:el.getAttribute('style')};};
   const ancestors=[];for(let el=target;el;el=el.parentElement)ancestors.push(info(el));
   return {hitBottom:document.elementFromPoint(innerWidth/2,innerHeight-30)?.outerHTML.slice(0,500),hover:[...document.querySelectorAll(':hover')].map(el=>el.tagName+'.'+el.className),viewport:[innerWidth,innerHeight],active:window.__fillBrowserController?.active,ancestors,media:[...document.querySelectorAll('video,iframe')].map(info),controls:[...document.querySelectorAll('.plyr__controls,.ytp-chrome-bottom,[data-a-target="player-controls"]')].map(info)};
  }});result.push({tab:tab.id,result:frames});
 }catch(e){result.push({error:e.message});}}
 document.getElementById('output').textContent=JSON.stringify(result,null,2);
})().catch(e=>document.getElementById('output').textContent=e.message);
