(() => {
  // AnimDL's own player page. Its "Fill window" button (and F, and a double click,
  // which both press that button) fills the browser window by itself. Where a
  // fullscreen press means the Video Viewer, the button hands the video over instead.
  if (window.__fillBrowserAnimdl || !document.querySelector('#player.video-player #fill')) return;
  window.__fillBrowserAnimdl = true;
  let viewerMode = false;
  try {
    const asked = browser.runtime.sendMessage({type: 'fill-browser-mode'});
    if (asked) asked.then(chosen => { viewerMode = chosen === 'viewer'; }).catch(() => {});
  } catch (e) {}
  window.addEventListener('click', event => {
    if (!viewerMode || !(event.target instanceof Element) || !event.target.closest('#player #fill')) return;
    event.preventDefault(); event.stopImmediatePropagation();
    try { const sent = browser.runtime.sendMessage({type: 'fill-browser-command', command: 'toggle'}); if (sent) sent.catch(() => {}); } catch (e) {}
  }, true);
})();
