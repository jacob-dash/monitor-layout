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
browser.action.onClicked.addListener(toggle);
browser.runtime.onMessage.addListener((message,sender)=>{
  if(message.type!=='fill-browser-command'||!sender.tab||!['toggle','exit'].includes(message.command))return;
  return browser.tabs.sendMessage(sender.tab.id,{type:'fill-browser-command',
    command:message.command},{frameId:0}).catch(()=>{});
});
