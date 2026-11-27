/* HLS.js v1.7.4 plays the feed itself, without eight copies of a streaming site.
   Buffers are bounded in both directions. Nothing is recorded or transcoded. */
window.StreamPlayer = class StreamPlayer {
  constructor(slot, {muted, height, onState, onFailure, onEnded}) {
    const video = this.video = document.createElement('video');
    Object.assign(video, {autoplay: true, muted, playsInline: true, controls: true,
      poster: `https://i.ytimg.com/vi/${encodeURIComponent(slot.id)}/mqdefault.jpg`});
    video.setAttribute('aria-label', slot.title || 'Live stream');
    this.disposed = false;
    this.listeners = [];
    this.recovered = false;
    this.startedAt = Date.now();
    this.lastRenewal = 0;
    const listen = (name, handler) => {
      video.addEventListener(name, handler);
      this.listeners.push([name, handler]);
    };
    const fail = () => {
      if (this.disposed || this.failed) return;
      this.failed = true;
      clearTimeout(this.startTimer);
      onFailure();
    };
    listen('playing', () => { clearTimeout(this.startTimer); onState('playing'); });
    listen('pause', () => { if (!this.disposed && !video.ended) onState('paused'); });
    listen('waiting', () => onState('waiting'));
    listen('ended', () => onEnded());
    listen('error', fail);
    this.startTimer = setTimeout(fail, 45000);
    const Hls = window.Hls;
    if (!Hls || !Hls.isSupported()) {
      // Defer: the caller must finish mounting before a fallback replaces it.
      clearTimeout(this.startTimer);
      this.startTimer = setTimeout(fail, 0);
      return;
    }
    const hls = this.hls = new Hls({
      // Eight small feeds share this runtime instead of keeping eight worker heaps.
      enableWorker: false, lowLatencyMode: false,
      backBufferLength: 5, maxBufferLength: 10, maxMaxBufferLength: 15,
      maxBufferSize: 8 * 1024 * 1024,
      liveSyncDurationCount: 2, liveMaxLatencyDurationCount: 5,
      maxLiveSyncPlaybackRate: 1.05,
      capLevelToPlayerSize: true, ignoreDevicePixelRatio: true,
      manifestLoadPolicy: {default: {
        maxTimeToFirstByteMs: 40000, maxLoadTimeMs: 45000,
        timeoutRetry: null, errorRetry: null,
      }},
    });
    const source = '/api/live?' + new URLSearchParams({video: slot.id, height});
    hls.on(Hls.Events.ERROR, (_event, data) => {
      if (this.disposed || !data.fatal) return;
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR && !this.recovered) {
        this.recovered = true;
        hls.recoverMediaError();
      } else if (data.type === Hls.ErrorTypes.NETWORK_ERROR && Date.now() - this.startedAt > 60000
                 && Date.now() - this.lastRenewal > 60000) {
        // CDN links expire. Renew a previously working feed before falling back
        // to a full site player, so an overnight wall stays lightweight.
        this.lastRenewal = Date.now();
        clearTimeout(this.startTimer);
        this.startTimer = setTimeout(fail, 45000);
        hls.loadSource(source + '&renew=1&at=' + this.lastRenewal);
      } else fail();
    });
    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      if (!this.disposed) video.play().catch(() => {});
    });
    hls.loadSource(source);
    hls.attachMedia(video);
  }
  setMuted(muted) { this.video.muted = muted; }
  stats() {
    const v = this.video, q = v.getVideoPlaybackQuality ? v.getVideoPlaybackQuality() : {};
    let ahead = 0;
    for (let i = 0; i < v.buffered.length; i++) {
      if (v.buffered.start(i) <= v.currentTime && v.buffered.end(i) >= v.currentTime)
        ahead = Math.round(v.buffered.end(i) - v.currentTime);
    }
    return {height: v.videoHeight, time: Math.round(v.currentTime),
      frames: q.totalVideoFrames || 0, buffer: ahead, playing: !v.paused && v.readyState >= 2};
  }
  destroy() {
    if (this.disposed) return;
    this.disposed = true;
    clearTimeout(this.startTimer);
    for (const [name, fn] of this.listeners) this.video.removeEventListener(name, fn);
    this.listeners = [];
    if (this.hls) this.hls.destroy();
    this.hls = null;
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.removeAttribute('poster');
    this.video.load();
  }
};
