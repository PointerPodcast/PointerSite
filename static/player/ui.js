/* Binds the engine to the page: the episode card and its transcript, the mini bar and its panel,
   the full-screen player, the keyboard. */
(function () {
  'use strict';
  const root = document.documentElement;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

  const mini = $('.pp-mini');
  const panel = $('.pp-panel');
  const overlay = $('.pp-overlay');
  const sheet = window.matchMedia('(max-width: 812px)'); // the panel is a bottom sheet

  let views = [];          // live transcript views
  let panelView = null;
  let cardVisible = false; // is the current episode's own player on screen?
  let observer = null;
  let overlayEp = null;
  let overlayReturn = null;
  const dragging = new WeakSet();

  const epFrom = el => ({
    url: el.dataset.url, src: el.dataset.src, title: el.dataset.title, art: el.dataset.art,
    duration: el.dataset.duration, transcript: el.dataset.transcript || null
  });

  function scopeEp(scope) {
    switch (scope.dataset.ppScope) {
      case 'mini':
      case 'panel': return PP.state.current;
      case 'overlay': return overlayEp;
      default: return epFrom(scope);
    }
  }

  const pageCard = () => $('.main .pp-card[data-pp-scope="card"]');

  function createView(host, ep) {
    const view = new PPTranscript(host, ep);
    views.push(view);
    return view;
  }

  function destroyView(view) {
    view.el.remove();
    views = views.filter(v => v !== view);
  }

  /* Bring a view that was hidden back to where it should be. */
  const recentre = view => requestAnimationFrame(() => view.query ? view.showMatch(false) : view.jump(false));

  /* ---------- rendering ---------- */

  function renderScope(scope) {
    const ep = scopeEp(scope);
    if (!ep) return;
    const time = PP.timeOf(ep), duration = PP.durationOf(ep), playing = PP.playing(ep);
    scope.classList.toggle('is-playing', playing);
    scope.classList.toggle('is-current', PP.isCurrent(ep));
    scope.classList.toggle('is-loading', playing && PP.audio.readyState < 3);
    $$('[data-pp-action="toggle"]', scope).forEach(b => b.setAttribute('aria-label', playing ? 'Pausa' : 'Riproduci'));
    /* The buttons of the home list cards carry their state as text. */
    $$('[data-pp="listen"]', scope).forEach(b => {
      const label = playing ? 'Pausa' : 'Ascolta';
      const text = playing ? label : '▶\uFE0E ' + label;
      if (b.textContent !== text) b.textContent = text;
      b.setAttribute('aria-label', `${label} “${ep.title}”`);
    });
    $$('[data-pp="seek"]', scope).forEach(input => {
      if (dragging.has(input)) return;
      input.max = Math.max(1, Math.floor(duration));
      input.value = Math.floor(time);
      input.style.setProperty('--p', (duration ? time / duration * 100 : 0) + '%');
      input.setAttribute('aria-valuetext', `${PPLib.format(time)} di ${PPLib.format(duration)}`);
      input.parentElement.querySelector('[data-pp="cur"]').textContent = PPLib.format(time);
    });
    $$('[data-pp="dur"]', scope).forEach(n => { n.textContent = PPLib.format(duration); });
    $$('[data-pp="rate"]', scope).forEach(n => { n.value = String(PP.state.rate); });
    $$('[data-pp="error"]', scope).forEach(n => { n.hidden = !(PP.state.error && PP.isCurrent(ep)); });
    $$('[data-pp="other"]', scope).forEach(n => {
      const other = PP.state.current && !PP.isCurrent(ep);
      n.hidden = !other;
      if (other) n.textContent = `Stai ascoltando “${PP.state.current.title}”. Premi play per passare a questo episodio.`;
    });
  }

  function renderMeta(scope, ep) {
    $$('[data-pp="art"]', scope).forEach(img => { if (img.getAttribute('src') !== ep.art) img.src = ep.art; img.alt = `Copertina della puntata ${ep.title}`; });
    $$('[data-pp="title"]', scope).forEach(a => { a.textContent = ep.title; a.setAttribute('href', ep.url); });
  }

  /* The mini bar stands in for the current episode's player when that is out of sight. */
  function renderMini() {
    const ep = PP.state.current;
    if (ep) {
      renderMeta(mini, ep);
      $('[data-pp="txbtn"]', mini).hidden = !ep.transcript;
    }
    const show = !!ep && overlay.hidden && (!panel.hidden || !cardVisible);
    if (mini.hidden !== show) return;
    mini.hidden = !show;
    root.classList.toggle('pp-mini-on', show);
    if (show) place();
  }

  function render() {
    renderMini();
    $$('[data-pp-scope]').forEach(scope => { if (!scope.hidden && !scope.closest('[hidden]')) renderScope(scope); });
    views = views.filter(v => v.el.isConnected);
    views.forEach(v => { if (!v.el.closest('[hidden]')) v.update(); });
  }

  /* Watch the current episode's own card, to know when the mini bar is needed. */
  function watchCard() {
    if (observer) observer.disconnect();
    observer = null;
    const card = pageCard();
    const target = card && PP.isCurrent(epFrom(card)) ? $('.pp-buttons', card) : null;
    if (!target) { cardVisible = false; return; }
    const box = target.getBoundingClientRect();
    cardVisible = box.bottom > 0 && box.top < window.innerHeight;
    observer = new IntersectionObserver(entries => {
      const visible = entries[entries.length - 1].isIntersecting;
      if (visible !== cardVisible) { cardVisible = visible; render(); }
    }, { threshold: 0.2 });
    observer.observe(target);
  }

  /* The bar starts where the left sidebar ends, so it never covers it. */
  function place() {
    const sidebar = $('.left-sidebar');
    const left = !sheet.matches && sidebar && sidebar.offsetWidth ? Math.round(sidebar.getBoundingClientRect().right) : 0;
    root.style.setProperty('--pp-left', left + 'px');
    if (!mini.hidden) root.style.setProperty('--pp-mini-h', mini.offsetHeight + 'px');
  }

  /* ---------- Back button ---------- */

  /* While the full-screen player or the bottom sheet is open it owns one history entry,
     so that Back closes it and stays on the page. */
  let layerPushed = false;
  let releasing = null;

  const layerOpen = () => !overlay.hidden || (sheet.matches && !panel.hidden);

  function pushLayer() {
    if (layerPushed) return;
    history.scrollRestoration = 'manual'; // Back must not move the page under the layer
    history.pushState(Object.assign({}, history.state, { ppLayer: true }), '');
    layerPushed = true;
  }

  /* Drop that entry once nothing is open. Resolves when the browser has gone back. */
  function releaseLayer() {
    if (releasing) return releasing.promise;
    if (!layerPushed || layerOpen()) return Promise.resolve();
    layerPushed = false;
    let done;
    const promise = new Promise(resolve => { done = resolve; });
    releasing = { promise, done };
    history.back();
    return promise;
  }

  /* Queued, so that closing one layer to open another keeps the same entry. */
  const releaseSoon = () => queueMicrotask(releaseLayer);

  window.addEventListener('popstate', () => {
    if (releasing) {
      releasing.done();
      releasing = null;
    } else if (layerPushed) {
      layerPushed = false;
      if (overlay.hidden) closePanel();
      else closeOverlay();
    } else if (history.state && history.state.ppLayer) {
      history.back(); // "Forward" onto an overlay that is closed
    }
  });

  if (history.state && history.state.ppLayer) { // reloaded while an overlay was open
    const state = Object.assign({}, history.state);
    delete state.ppLayer;
    history.replaceState(state, '');
  }

  /* ---------- transcript in the episode card ---------- */

  /* On short screens the open transcript runs past the bottom edge: scroll just enough, keeping the controls on screen. */
  function reveal(host, card) {
    const floor = window.innerHeight - (mini.hidden ? 0 : mini.offsetHeight) - 8;
    const by = Math.min(host.getBoundingClientRect().bottom - floor,
      $('.pp-seekrow', card).getBoundingClientRect().top - 8);
    const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (by > 0) window.scrollBy({ top: by, behavior: smooth ? 'smooth' : 'auto' });
  }

  function toggleDrawer(button, card) {
    const host = $('.pp-drawer', card);
    const open = host.hidden;
    host.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) {
      let view = views.find(v => v.el.parentElement === host);
      if (view && view.failed) { destroyView(view); view = null; } // try the download again
      if (view) {
        view.following = true;
        view.update();
        recentre(view);
      } else createView(host, epFrom(card));
    }
    render();
    if (open) reveal(host, card);
  }

  /* ---------- transcript panel above the mini bar ---------- */

  function openPanel() {
    const ep = PP.state.current;
    if (!ep || !ep.transcript) return;
    panel.hidden = false;
    if (sheet.matches) pushLayer();
    $('[data-pp="txbtn"]', mini).setAttribute('aria-expanded', 'true');
    render();
    place();
    panelView = createView($('.pp-panel__body', panel), ep);
    render();
  }

  function closePanel() {
    if (panel.hidden) return;
    const hadFocus = panel.contains(document.activeElement);
    panel.hidden = true;
    destroyView(panelView);
    panelView = null;
    const button = $('[data-pp="txbtn"]', mini);
    button.setAttribute('aria-expanded', 'false');
    releaseSoon();
    render();
    if (hadFocus && !mini.hidden) button.focus({ preventScroll: true });
  }

  /* ---------- full screen player ---------- */

  const overlayViews = () => views.filter(v => overlay.contains(v.el));

  /* The tabs only show on narrow screens; wide ones have player and transcript side by side. */
  function setTab(tab) {
    overlay.dataset.tab = tab;
    $('[data-pp-action="tab-player"]', overlay).setAttribute('aria-pressed', String(tab === 'player'));
    $('[data-pp-action="tab-tx"]', overlay).setAttribute('aria-pressed', String(tab === 'tx'));
    if (tab === 'tx') overlayViews().forEach(recentre);
  }

  function openOverlay(ep) {
    if (!ep) return;
    closePanel();
    overlayEp = ep;
    overlayReturn = document.activeElement;
    overlayViews().forEach(destroyView);
    overlay.classList.toggle('has-no-tx', !ep.transcript);
    overlay.hidden = false;
    pushLayer();
    root.classList.add('pp-noscroll');
    $('.main-container').inert = true;
    renderMeta(overlay, ep);
    $('.pp-overlay__art', overlay).alt = `Copertina della puntata ${ep.title}`;
    setTab('player');
    if (ep.transcript) createView($('.pp-overlay__tx', overlay), ep);
    render();
    $('[data-pp-action="overlay-close"]', overlay).focus({ preventScroll: true });
  }

  function closeOverlay() {
    if (overlay.hidden) return;
    overlay.hidden = true;
    overlayViews().forEach(destroyView);
    overlayEp = null;
    root.classList.remove('pp-noscroll');
    $('.main-container').inert = false;
    releaseSoon();
    watchCard();
    render(); // the mini bar, where this may have been opened from, has to be back before it can take focus
    if (overlayReturn && overlayReturn.isConnected) overlayReturn.focus({ preventScroll: true });
  }

  /* ---------- events ---------- */

  document.addEventListener('click', e => {
    /* The title in the full-screen player, when it points at the page underneath, just closes it. */
    const title = e.target.closest('.pp-overlay__title');
    if (title && title.pathname === location.pathname && !(e.metaKey || e.ctrlKey || e.shiftKey)) {
      e.preventDefault();
      closeOverlay();
      return;
    }
    const button = e.target.closest('[data-pp-action]');
    if (!button) return;
    const scope = button.closest('[data-pp-scope]');
    const ep = scope ? scopeEp(scope) : null;
    if (e.detail && button.closest('.pp-buttons, .pp-mini__buttons')) button.blur(); // keeps Space = play/pause
    switch (button.dataset.ppAction) {
      case 'toggle': PP.toggle(ep); break;
      case 'back': PP.skip(ep, -15); break;
      case 'fwd': PP.skip(ep, 30); break;
      case 'stop': closePanel(); PP.stop(); break;
      case 'drawer': toggleDrawer(button, scope); break;
      case 'overlay': openOverlay(ep); break;
      case 'overlay-close': closeOverlay(); break;
      case 'tab-player': setTab('player'); break;
      case 'tab-tx': setTab('tx'); break;
      case 'mini-tx': if (panel.hidden) openPanel(); else closePanel(); break;
      case 'panel-close': closePanel(); break;
      case 'open-player': openOverlay(PP.state.current); break;
    }
  });

  document.addEventListener('input', e => {
    if (!e.target.matches('[data-pp="seek"]')) return;
    dragging.add(e.target);
    const max = +e.target.max || 1;
    e.target.style.setProperty('--p', (e.target.value / max * 100) + '%');
    e.target.parentElement.querySelector('[data-pp="cur"]').textContent = PPLib.format(e.target.value);
  });

  /* A drag that ends where it started fires no "change": without this the bar would stop following.
     The timeout lets "change", when there is one, run first. */
  ['pointerup', 'pointercancel'].forEach(type => document.addEventListener(type, () => setTimeout(() => {
    $$('[data-pp="seek"]').forEach(input => dragging.delete(input));
    render();
  })));

  document.addEventListener('change', e => {
    const scope = e.target.closest('[data-pp-scope]');
    if (!scope) return;
    if (e.target.matches('[data-pp="seek"]')) {
      dragging.delete(e.target);
      PP.seek(scopeEp(scope), +e.target.value);
    } else if (e.target.matches('[data-pp="rate"]')) {
      PP.setRate(+e.target.value);
    }
  });

  document.addEventListener('keydown', e => {
    if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
    if (e.key === 'Escape') {
      if (overlay.hidden) closePanel();
      else closeOverlay();
      return;
    }
    if (![' ', 'ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    /* Outside the full-screen player these keys scroll the page until something has been played. */
    if (overlay.hidden && !PP.state.started) return;
    const t = e.target;
    if (t.isContentEditable || (t.matches('input, textarea, select') && t.type !== 'range')) return;
    if (e.key === ' ' && t.matches('button, a, summary')) return; // native activation
    if (t.closest('.pp-tx__scroll')) return; // the transcript scrolls with these keys
    if (document.querySelector('.pswp--open')) return;
    const ep = overlay.hidden ? PP.state.current : overlayEp;
    if (!ep) return;
    e.preventDefault();
    if (e.key === ' ') { if (!e.repeat) PP.toggle(ep); }
    else PP.skip(ep, e.key === 'ArrowLeft' ? -15 : 30);
  });

  /* ---------- lifecycle ---------- */

  PP.on(type => {
    if (type === 'load' || type === 'stop') {
      if (panelView && (!PP.state.current || panelView.ep.url !== PP.state.current.url)) closePanel();
      views.forEach(v => {
        v.line = null;
        if (v.lines) v.lines.forEach(n => { n.classList.remove('is-now'); n.removeAttribute('aria-current'); });
      });
      watchCard();
    }
    render();
  });

  /* The page content was just replaced by the in-site navigation. */
  function showPage() {
    views = views.filter(v => v.el.isConnected);
    /* The episode in the player may be the one of any card here, not only of the first. */
    $$('[data-pp-scope="card"], [data-pp-scope="list"]').forEach(card => PP.refresh(epFrom(card)));
    watchCard();
    place();
    render();
  }

  window.addEventListener('resize', place);
  if ('ResizeObserver' in window) new ResizeObserver(place).observe(mini);

  window.PPUI = {
    /* Before leaving a page: close what is in the way. Resolves when the history entry is gone. */
    closeLayers() {
      closeOverlay();
      if (sheet.matches) closePanel();
      return releaseLayer();
    },
    showPage
  };

  showPage();
})();
