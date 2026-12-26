/* Transcript view: the list of lines, following playback, with search. */
(function () {
  'use strict';
  const cache = new Map();
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  const escapeHTML = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function loadTranscript(url) {
    if (!cache.has(url)) {
      const request = fetch(url)
        .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(list => {
          const segments = list.map(([start, text]) => ({ start, text }));
          return { segments, index: PPLib.buildIndex(segments) };
        });
      request.catch(() => cache.delete(url));
      cache.set(url, request);
    }
    return cache.get(url);
  }

  let counter = 0;

  class TranscriptView {
    constructor(host, ep) {
      this.ep = ep;
      this.following = true;
      this.query = '';
      this.matches = [];
      this.match = -1;
      this.line = null;
      this.data = null;

      const id = 'pp-q-' + (++counter);
      const el = this.el = document.createElement('div');
      el.className = 'pp-tx';
      el.innerHTML = `
        <div class="pp-tx__bar">
          <div class="pp-tx__search">
            <label class="pp-sr" for="${id}">Cerca nella trascrizione</label>
            <input type="search" id="${id}" placeholder="Cerca nella trascrizione" autocomplete="off" spellcheck="false">
            <span class="pp-tx__count" aria-live="polite"></span>
            <button type="button" class="pp-btn pp-icon" data-find="-1" aria-label="Risultato precedente" disabled>↑</button>
            <button type="button" class="pp-btn pp-icon" data-find="1" aria-label="Risultato successivo" disabled>↓</button>
          </div>
        </div>
        <p class="pp-tx__note">Trascrizione automatica</p>
        <div class="pp-tx__scroll" tabindex="0" role="region" aria-label="Testo dell'episodio"><p class="pp-tx__status">Carico la trascrizione…</p></div>
        <button type="button" class="pp-btn pp-tx__back" hidden>↓ Torna al punto in ascolto</button>`;
      host.appendChild(el);

      this.scroller = el.querySelector('.pp-tx__scroll');
      this.input = el.querySelector('input');
      this.count = el.querySelector('.pp-tx__count');
      this.back = el.querySelector('.pp-tx__back');
      this.bind();

      loadTranscript(ep.transcript).then(data => {
        this.data = data;
        this.renderLines();
        this.update();
        this.jump(false);
      }).catch(() => {
        this.failed = true;
        this.scroller.innerHTML = '<p class="pp-tx__status">Trascrizione non disponibile al momento.</p>';
      });
    }

    bind() {
      const el = this.el;
      el.addEventListener('click', e => {
        const button = e.target.closest('button');
        if (!button) return;
        if (button.dataset.find) return this.step(+button.dataset.find);
        if (button === this.back) return this.resume();
        if (button.dataset.i != null && this.data) {
          const i = +button.dataset.i;
          if (e.detail) button.blur();
          if (!this.query) this.following = true;
          PP.seek(this.ep, this.data.segments[i].start);
          if (!PP.playing(this.ep)) PP.play(this.ep);
        }
      });

      let timer;
      this.input.addEventListener('input', () => {
        clearTimeout(timer);
        timer = setTimeout(() => this.search(this.input.value), 120);
      });
      this.input.addEventListener('keydown', e => {
        if (e.key === 'Enter') {
          e.preventDefault();
          if (this.input.value !== this.query) { clearTimeout(timer); this.search(this.input.value); }
          else this.step(e.shiftKey ? -1 : 1);
        }
        if (e.key === 'Escape' && this.input.value) {
          e.preventDefault();
          e.stopPropagation();
          this.input.value = '';
          this.search('');
        }
      });

      /* A manual scroll stops the auto-follow. Only real user input counts: telling it apart
         from our own scrolling by timing breaks on a busy or background tab. */
      const manual = () => this.setFollowing(false);
      const box = this.scroller;
      box.addEventListener('wheel', manual, { passive: true });
      box.addEventListener('touchmove', manual, { passive: true });
      box.addEventListener('pointerdown', e => {
        if (e.target === box && e.offsetX >= box.clientWidth - 16) manual(); // scrollbar
      });
      box.addEventListener('keydown', e => {
        if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End'].includes(e.key)) manual();
      });
    }

    renderLines() {
      const list = document.createElement('ol');
      list.className = 'pp-tx__list';
      list.innerHTML = this.data.segments.map((s, i) =>
        `<li><button type="button" class="pp-line" data-i="${i}"><time>${PPLib.format(s.start)}</time><span>${escapeHTML(s.text)}</span></button></li>`
      ).join('');
      this.scroller.replaceChildren(list);
      this.lines = Array.from(list.querySelectorAll('.pp-line'));
      if (this.input.value) this.search(this.input.value);
    }

    update() {
      if (!this.data) return;
      const active = PP.isCurrent(this.ep);
      const line = active ? PPLib.lineAt(this.data.segments, PP.timeOf(this.ep)) : -1;
      if (line !== this.line) {
        if (this.lines[this.line]) { this.lines[this.line].classList.remove('is-now'); this.lines[this.line].removeAttribute('aria-current'); }
        this.line = line;
        if (this.lines[line]) {
          this.lines[line].classList.add('is-now');
          this.lines[line].setAttribute('aria-current', 'true');
          if (this.following && !this.query) this.scrollTo(line, true);
        }
      }
      this.back.hidden = !(active && line >= 0 && (!this.following || this.query));
    }

    setFollowing(value) {
      if (this.following === value) return;
      this.following = value;
      this.update();
    }

    resume() {
      this.following = true;
      if (this.query) { this.input.value = ''; this.search(''); }
      this.jump(true);
      this.update();
    }

    jump(smooth) {
      if (this.following && !this.query && this.line >= 0) this.scrollTo(this.line, smooth);
    }

    /* Scrolls the transcript box only, never the page. */
    scrollTo(i, smooth) {
      const node = this.lines && this.lines[i];
      const box = this.scroller;
      if (!node || !box.clientHeight) return;
      const offset = node.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
      const top = Math.max(0, Math.min(offset - (box.clientHeight - node.offsetHeight) / 2, box.scrollHeight - box.clientHeight));
      const distance = Math.abs(top - box.scrollTop);
      if (distance < 2) return;
      if (distance > box.clientHeight * 4) smooth = false; // a long jump: animating it only delays
      box.scrollTo({ top, behavior: smooth && !reduceMotion.matches ? 'smooth' : 'auto' });
    }

    search(value) {
      this.query = value;
      if (!this.data) return;
      const { segments, index } = this.data;
      (this.marked || []).forEach(i => { this.lines[i].querySelector('span').textContent = segments[i].text; });
      this.marked = [];
      this.matches = [];
      this.match = -1;

      const ranges = new Map();
      PPLib.findMatches(index, value).forEach((parts, m) => {
        parts.forEach(part => {
          if (!ranges.has(part.line)) ranges.set(part.line, []);
          ranges.get(part.line).push(Object.assign({ m }, part));
        });
        this.matches.push(parts[0].line);
      });
      ranges.forEach((parts, i) => {
        const text = segments[i].text;
        let html = '', last = 0;
        parts.forEach(p => {
          if (p.from < last) return;
          html += escapeHTML(text.slice(last, p.from)) + `<mark data-m="${p.m}">${escapeHTML(text.slice(p.from, p.to))}</mark>`;
          last = p.to;
        });
        this.lines[i].querySelector('span').innerHTML = html + escapeHTML(text.slice(last));
        this.marked.push(i);
      });

      if (!value.trim()) this.query = '';
      this.el.querySelectorAll('[data-find]').forEach(b => { b.disabled = !this.matches.length; });
      if (this.matches.length) { this.match = 0; this.showMatch(true); }
      else this.count.textContent = this.query ? 'Nessun risultato' : '';
      if (!this.query) { this.following = true; this.jump(false); }
      this.update();
    }

    step(delta) {
      if (!this.matches.length) return;
      this.match = (this.match + delta + this.matches.length) % this.matches.length;
      this.showMatch(true);
    }

    showMatch(smooth) {
      if (this.match < 0) return;
      this.count.textContent = `${this.match + 1} di ${this.matches.length}`;
      this.el.querySelectorAll('mark.is-on').forEach(m => m.classList.remove('is-on'));
      this.el.querySelectorAll(`mark[data-m="${this.match}"]`).forEach(m => m.classList.add('is-on'));
      this.scrollTo(this.matches[this.match], smooth);
    }
  }

  window.PPTranscript = TranscriptView;
})();
