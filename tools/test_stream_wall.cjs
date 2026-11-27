// Player lifecycle checks with no network or real playback.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('jsdom');
const file = process.argv[2] || path.join(__dirname, '../stream-wall/wall.html');
const html = fs.readFileSync(file, 'utf8');
const dom = new JSDOM('<body></body>', {url: 'http://localhost:8791/wall', runScripts: 'outside-only'});
const w = dom.window;
const timers = new Map(), images = [];
let serial = 0, pauses = 0, loads = 0;
w.setTimeout = w.setInterval = (fn, delay) => { const id = ++serial; timers.set(id, {fn, delay}); return id; };
w.clearTimeout = w.clearInterval = (id) => timers.delete(id);
w.fetch = () => new Promise(() => {});
w.Image = function () { const img = w.document.createElement('img'); images.push(img); return img; };
w.HTMLMediaElement.prototype.pause = () => pauses++;
w.HTMLMediaElement.prototype.load = () => loads++;
w.eval(html.match(/<script>([\s\S]*?)<\/script>/)[1] + '\nwindow.wallTest = {render, tiles, retried};');
const {render, tiles, retried} = w.wallTest;
const state = {layout: 'grid', covered: false, audio: null, sound_seq: 0,
  slots: Array.from({length: 8}, (_, i) => ({kind: 'youtube', id: 'video' + i, nonce: 0, title: 'Live'}))};
render(state);
assert.equal(w.document.querySelectorAll('iframe').length, 8);
const first = tiles[0].el.querySelector('iframe');
render(state);
assert.equal(tiles[0].el.querySelector('iframe'), first, 'polling preserves active players');
first.onload();
const starts = [...tiles[0].startTimers];
state.layout = 'focus';
render(state);
assert.equal(w.document.querySelectorAll('iframe').length, 5, 'focus unloads hidden players');
retried.add('old-video');
state.covered = true;
render(state);
assert.equal(w.document.querySelectorAll('iframe').length, 0);
assert(starts.every((id) => !timers.has(id)), 'replacement cancels delayed startup callbacks');
assert.equal(retried.size, 0, 'removed streams leave no retry entries');
assert.equal(first.onload, null);
assert.equal(first.src, 'about:blank', 'old iframe is navigated away from the live player');

state.covered = false;
state.slots = [{kind: 'camera', id: 'cam', image: 'https://example.com/cam.jpg', every: 3}];
render(state);
let timer = tiles[0].timer;
const refresh = timers.get(timer).fn;
timers.delete(timer);
refresh();
assert.equal(images.length, 1);
assert(!timers.has(tiles[0].timer), 'no refresh is scheduled while the image is loading');
images[0].onerror();
assert(timers.has(tiles[0].timer), 'a failed request schedules the next refresh');
timer = tiles[0].timer;
const again = timers.get(timer).fn;
timers.delete(timer);
again();
images[1].onload();
assert.equal(tiles[0].el.querySelector('img').src, images[1].src, 'a completed request updates the camera');
timer = tiles[0].timer;
const third = timers.get(timer).fn;
timers.delete(timer);
third();
const staleLoad = images[2].onload;
render({...state, covered: true});
assert.equal(images[2].getAttribute('src'), null);
assert.equal(images[2].onload, null);
staleLoad();
assert.equal(w.document.querySelectorAll('.tile img').length, 0, 'late image load cannot restore a disposed tile');

state.slots = [{kind: 'camera', id: 'clip', image: 'https://example.com/poster.jpg', video: 'https://example.com/clip.mp4'}];
render(state);
const clip = tiles[0].el.querySelector('video');
render({...state, covered: true});
assert.equal(pauses, 1);
assert.equal(loads, 1);
assert.equal(clip.getAttribute('src'), null, 'disposed video releases its media source');
assert.equal(clip.getAttribute('poster'), null);
assert([...timers.values()].some(({delay}) => delay > 1000 && delay <= 60000), 'clock wakes at the next minute');

const players = [];
class FakeHls {
  static Events = {ERROR: 'error', MANIFEST_PARSED: 'manifest'};
  static ErrorTypes = {MEDIA_ERROR: 'media', NETWORK_ERROR: 'network'};
  static isSupported() { return true; }
  constructor(config) { this.config = config; this.handlers = {}; players.push(this); }
  on(event, handler) { this.handlers[event] = handler; }
  loadSource(url) { this.source = url; }
  attachMedia(video) { this.video = video; }
  recoverMediaError() { this.recoveries = (this.recoveries || 0) + 1; }
  destroy() { this.destroyed = true; }
}
w.Hls = FakeHls;
w.eval(fs.readFileSync(path.join(__dirname, '../stream-wall/live-player.js'), 'utf8'));
state.playback = 'efficient'; state.quality = 480; state.layout = 'grid';
state.slots = Array.from({length: 8}, (_, i) => ({kind: 'youtube', id: 'video' + i, nonce: 0, title: 'Live'}));
render(state);
assert.equal(w.document.querySelectorAll('.tile video').length, 8);
assert.equal(w.document.querySelectorAll('iframe').length, 0, 'efficient mode loads no streaming-site documents');
const nativeFirst = tiles[0].native;
state.audio = 0; state.sound_seq++;
render(state);
assert.equal(tiles[0].native, nativeFirst, 'audio switches without restarting the feed');
assert.equal(nativeFirst.video.muted, false);
assert.equal(tiles[1].native.video.muted, true);
assert(players.every((p) => p.source.includes('height=480') && p.config.backBufferLength < 30), 'quality and retained history stay bounded');
nativeFirst.video.dispatchEvent(new w.Event('playing'));
assert.equal(tiles[0].idle, null);
assert.equal(tiles[0].played, true);
players[0].handlers.error('error', {fatal: true, type: 'network'});
assert.equal(players[0].destroyed, true);
assert.equal(w.document.querySelectorAll('iframe').length, 1, 'a failing feed alone falls back');
assert.equal(w.document.querySelectorAll('.tile video').length, 7);
render(state);
assert.equal(players.length, 8, 'polling does not loop between native and fallback players');
tiles[1].native.startedAt -= 120000;
players[1].handlers.error('error', {fatal: true, type: 'network'});
assert(players[1].source.includes('renew=1'), 'an expired feed renews before falling back');
assert(!players[1].destroyed);
players[1].handlers.error('error', {fatal: true, type: 'network'});
assert(players[1].destroyed, 'failed renewal falls back without a retry loop');
render({...state, layout: 'focus'});
assert.equal(w.document.querySelectorAll('.tile video, .tile iframe').length, 5, 'focus disposes three live decoders');
state.quality = 720;
render(state);
assert.equal(w.document.querySelectorAll('.tile video').length, 8);
assert(tiles.every((tile) => tile.native.hls.source.includes('height=720')), 'quality changes reach all feeds');
render({...state, covered: true});
assert(players.every((p) => p.destroyed), 'privacy cover destroys every HLS worker and buffer');
assert.equal(w.document.querySelectorAll('.tile video, .tile iframe').length, 0);

dom.window.close();
console.log('Stream Wall lifecycle checks passed.');
