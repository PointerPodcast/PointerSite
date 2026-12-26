/* Shared player engine: one <audio> element, saved positions, Media Session. No page DOM here. */
(function () {
  'use strict';
  const STORE = 'pp-player-v1';
  const audio = document.getElementById('pp-audio');
  const listeners = [];

  let stored = null;
  try { stored = localStorage.getItem(STORE); } catch (e) {} // storage can be blocked
  const saved = PPLib.readStore(stored);
  const positions = saved.positions;

  const state = {
    current: saved.current, // episode loaded in the player
    pending: null,          // start time to apply once metadata is there
    rate: saved.rate,
    error: false,
    started: false          // something was played since this document loaded
  };
  if (state.current) state.pending = positions[state.current.url] || 0;

  const isCurrent = ep => !!(ep && state.current && ep.url === state.current.url);
  const emit = type => listeners.forEach(fn => fn(type));

  function timeOf(ep) {
    if (!ep) return 0;
    if (isCurrent(ep)) return state.pending != null ? state.pending : audio.currentTime;
    return positions[ep.url] || 0;
  }

  function durationOf(ep) {
    if (!ep) return 0;
    if (isCurrent(ep) && isFinite(audio.duration) && audio.duration > 0) return audio.duration;
    return PPLib.parseDuration(ep.duration);
  }

  let lastWrite = 0;
  function save(force) {
    if (state.current && !audio.ended) positions[state.current.url] = Math.floor(timeOf(state.current) * 10) / 10;
    const now = Date.now();
    if (!force && now - lastWrite < 2000) return;
    lastWrite = now;
    try { localStorage.setItem(STORE, JSON.stringify({ current: state.current, positions, rate: state.rate })); } catch (e) {}
  }

  const clamp = (ep, t) => {
    const d = durationOf(ep);
    return Math.max(0, d ? Math.min(t, d - 0.25) : t);
  };

  /* Make `ep` the current episode. Does not start playback by itself. */
  function load(ep) {
    if (state.current) save(true);
    audio.pause();
    state.current = Object.assign({}, ep);
    state.pending = positions[ep.url] || 0;
    state.error = false;
    audio.removeAttribute('src');
    audio.load();
    setMetadata();
    emit('load');
  }

  /* The page's own data is newer than what was saved on an earlier visit. */
  function refresh(ep) {
    if (isCurrent(ep) && (!audio.getAttribute('src') || audio.getAttribute('src') === ep.src)) {
      state.current = Object.assign({}, ep);
    }
  }

  function ensureSource() {
    if (audio.getAttribute('src') && !state.error) return;
    if (state.error) state.pending = timeOf(state.current);
    state.error = false;
    audio.src = state.current.src;
    audio.defaultPlaybackRate = state.rate;
    audio.playbackRate = state.rate;
    audio.load();
  }

  function play(ep) {
    ep = ep || state.current;
    if (!ep) return;
    if (!isCurrent(ep)) load(ep);
    ensureSource();
    setMetadata();
    state.started = true;
    const attempt = audio.play();
    if (attempt) attempt.catch(() => emit('pause'));
    emit('play');
  }

  function toggle(ep) {
    ep = ep || state.current;
    if (isCurrent(ep) && !audio.paused) audio.pause();
    else play(ep);
  }

  /* Seeking an episode that is not playing only moves its own start point. */
  function seek(ep, t) {
    ep = ep || state.current;
    if (!ep) return;
    t = clamp(ep, t);
    if (!isCurrent(ep)) positions[ep.url] = t;
    else if (audio.readyState >= 1) { audio.currentTime = t; state.pending = null; }
    else state.pending = t;
    save(true);
    emit('seek');
  }

  const skip = (ep, delta) => seek(ep || state.current, timeOf(ep || state.current) + delta);

  function stop() {
    if (!state.current) return;
    save(true);
    audio.pause();
    state.current = null;
    state.pending = null;
    audio.removeAttribute('src');
    audio.load();
    if ('mediaSession' in navigator) {
      navigator.mediaSession.metadata = null;
      navigator.mediaSession.playbackState = 'none';
    }
    save(true);
    emit('stop');
  }

  function setRate(rate) {
    state.rate = rate;
    audio.defaultPlaybackRate = rate;
    audio.playbackRate = rate;
    save(true);
    emit('rate');
  }

  function setMetadata() {
    if (!('mediaSession' in navigator) || !state.current) return;
    const art = new URL(state.current.art, location.origin).href;
    navigator.mediaSession.metadata = new MediaMetadata({
      title: state.current.title,
      artist: 'PointerPodcast',
      album: 'PointerPodcast',
      artwork: [{ src: art }]
    });
  }

  function updatePositionState() {
    if (!('mediaSession' in navigator) || !navigator.mediaSession.setPositionState) return;
    if (!isFinite(audio.duration) || !audio.duration) return;
    try {
      navigator.mediaSession.setPositionState({
        duration: audio.duration,
        playbackRate: audio.playbackRate,
        position: Math.min(audio.currentTime, audio.duration)
      });
    } catch (e) {}
  }

  if ('mediaSession' in navigator) {
    const handlers = {
      play: () => play(),
      pause: () => audio.pause(),
      stop: () => stop(),
      seekbackward: d => skip(state.current, -(d.seekOffset || 15)),
      seekforward: d => skip(state.current, d.seekOffset || 30),
      previoustrack: () => skip(state.current, -15),
      nexttrack: () => skip(state.current, 30),
      seekto: d => seek(state.current, d.seekTime)
    };
    Object.keys(handlers).forEach(name => {
      try { navigator.mediaSession.setActionHandler(name, handlers[name]); } catch (e) {}
    });
  }

  audio.addEventListener('loadedmetadata', () => {
    if (state.pending != null) {
      audio.currentTime = Math.min(state.pending, Math.max(0, audio.duration - 0.25));
      state.pending = null;
    }
    audio.playbackRate = state.rate;
    updatePositionState();
    emit('meta');
  });
  audio.addEventListener('timeupdate', () => {
    if (!state.current || state.pending != null) return;
    save(false);
    emit('time');
  });
  ['play', 'pause', 'waiting', 'playing', 'seeked', 'durationchange', 'ratechange'].forEach(type => {
    audio.addEventListener(type, () => {
      if (!state.current) return;
      if ('mediaSession' in navigator && (type === 'play' || type === 'pause')) {
        navigator.mediaSession.playbackState = audio.paused ? 'paused' : 'playing';
      }
      if (type === 'pause') save(true);
      updatePositionState();
      emit(type);
    });
  });
  audio.addEventListener('ended', () => {
    if (!state.current) return;
    positions[state.current.url] = 0;
    state.pending = 0;
    audio.removeAttribute('src');
    audio.load();
    save(true);
    emit('pause');
  });
  audio.addEventListener('error', () => {
    if (!state.current || !audio.getAttribute('src')) return;
    state.error = true;
    audio.pause(); // Safari and Firefox stay "playing", so the next press would pause instead of retrying
    emit('error');
  });
  /* Changes made while paused are already saved: an idle tab must not overwrite what another one saved since. */
  window.addEventListener('pagehide', () => { if (!audio.paused) save(true); });

  window.PP = {
    audio, state, isCurrent, timeOf, durationOf, refresh, play, toggle, seek, skip, stop, setRate,
    playing: ep => isCurrent(ep) && !audio.paused,
    on: fn => listeners.push(fn)
  };
})();
