// DOM heads-up display: status line, minimaps, piece card, bars and dialogs.
// All wording (piece card, help, lessons) comes from Python's guide.py via the
// snapshot / guide data; this file only lays it out.

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  for (const k of kids) e.append(k);
  return e;
};

const ICONS = {
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
  undo: '<path d="M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17h.01"/>',
  cpu: '<rect x="6" y="6" width="12" height="12"/><rect x="10" y="10" width="4" height="4" fill="currentColor"/><path d="M9 3v3M12 3v3M15 3v3M9 18v3M12 18v3M15 18v3M3 9h3M3 12h3M3 15h3M18 9h3M18 12h3M18 15h3"/>',
  side: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/>',
  full: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
};

const rgb = (c, a = 1) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

export class Hud {
  constructor(cfg, guide, assetUrl, handlers) {
    this.cfg = cfg;
    this.guide = guide;
    this.assetUrl = assetUrl;
    this.h = handlers;
    this.helpIndex = 0;
    this.lesson = { index: 0, tab: 0, white: true };
    this.snap = null;
    this.buildLogo();
    this.buildIcons();
    this.buildMinimaps();
    this.buildPromotion();
    this.buildHelp();
    this.buildLesson();
    this.wire();
  }

  // ------------------------------------------------------------- building
  buildLogo() {
    // Tiny three-level cascade mark: brass-edged stone tiles.
    const { mini, boards } = this.cfg;
    let svg = '';
    for (let i = 0; i < 3; i++) {
      const bx = 2 + i * 14;
      const by = 28 - i * 12;
      for (let r = 0; r < 2; r++) {
        for (let f = 0; f < 2; f++) {
          svg += `<rect x="${bx + f * 7}" y="${by + r * 7}" width="7" height="7" fill="${rgb((r + f) % 2 ? mini.dark : mini.light)}"/>`;
        }
      }
      svg += `<rect x="${bx}" y="${by + 15}" width="14" height="2" fill="${rgb(boards[i].edge_rgb)}"/>`;
    }
    $('logo').innerHTML = svg;
  }

  buildIcons() {
    for (const b of document.querySelectorAll('[data-icon]')) {
      b.insertAdjacentHTML('afterbegin', `<svg viewBox="0 0 24 24">${ICONS[b.dataset.icon]}</svg>`);
    }
  }

  buildMinimaps() {
    const host = $('minimaps');
    this.cells = [];
    // Top board first, like the stack on screen.
    for (const level of [2, 1, 0]) {
      const grid = el('div', { className: 'mini-grid' });
      this.cells[level] = {};
      for (let rank = 7; rank >= 0; rank--) {
        for (let file = 0; file < 8; file++) {
          const cell = el('div', { className: 'mini-cell' });
          cell.addEventListener('click', () => this.h.onSquare([level, rank, file]));
          this.cells[level][`${rank},${file}`] = cell;
          grid.append(cell);
        }
      }
      host.append(el('section', { className: 'mini panel' }, el('h3', { textContent: this.cfg.boards[level].name }), grid));
      host.lastChild.dataset.level = level;
    }
  }

  buildPromotion() {
    const host = $('promo-buttons');
    for (const type of this.h.promotables) {
      host.append(el('button', { className: 'btn', textContent: type[0].toUpperCase() + type.slice(1), onclick: () => this.h.onPromote(type) }));
    }
  }

  buildHelp() {
    const nav = $('help-nav');
    this.guide.help.forEach((section, i) => {
      nav.append(el('button', { className: 'btn', textContent: section.title, onclick: () => this.setHelp(i) }));
    });
  }

  buildLesson() {
    $('lesson-prev').onclick = () => this.stepLesson(-1);
    $('lesson-next').onclick = () => this.stepLesson(1);
    $('lesson-close').onclick = () => this.closeAll();
    $('lesson-back').onclick = () => { this.show('lesson', false); this.show('help', true); };
  }

  wire() {
    $('btn-new').onclick = () => this.h.onNew();
    $('btn-undo').onclick = () => this.h.onUndo();
    $('btn-cpu').onclick = () => this.h.onCpuLevel();
    $('btn-side').onclick = () => this.h.onCpuSide();
    $('btn-tutorial').onclick = () => { this.h.onClick(); this.closeAll(); this.h.onTutorial('start'); };
    $('coach-exit').onclick = () => { this.h.onClick(); this.h.onTutorial('exit'); };
    $('coach-skip').onclick = () => { this.h.onClick(); this.h.onTutorial('next'); };
    $('coach-next').onclick = () => { this.h.onClick(); this.h.onTutorial('next'); };
    $('btn-settings').onclick = () => this.toggleSettings();
    $('btn-help').onclick = () => this.toggleHelp();
    $('btn-fullscreen').onclick = () => {
      this.h.onClick();
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen?.().catch(() => {});
    };
    $('card-more').onclick = () => {
      this.h.onClick();
      const type = this.snap?.card?.type;
      if (type) this.openLesson(type, this.snap.card.white);
      else this.toggleHelp(true);
    };
    $('settings-close').onclick = () => this.toggleSettings(false);
    $('help-close').onclick = () => this.toggleHelp(false);
    $('help-prev').onclick = () => this.setHelp(this.helpIndex - 1);
    $('help-next').onclick = () => this.setHelp(this.helpIndex + 1);
    // Clicking the dim backdrop closes a dialog (never the promotion picker).
    for (const id of ['settings', 'help', 'lesson']) {
      $(id).addEventListener('pointerdown', (e) => { if (e.target === $(id)) this.closeAll(); });
    }
  }

  // ------------------------------------------------------------- settings
  buildSettings(state) {
    const rows = [
      ['sound', 'Sound effects'],
      ['volume', 'Volume'],
      ['music', 'Ambient music'],
      ['music_volume', 'Ambient volume'],
      ['animations', 'Animate moves'],
      ['guides', 'Cross-board light beams'],
      ['glow', 'Pulsing highlights'],
    ];
    const host = $('settings-rows');
    host.replaceChildren();
    this.settingButtons = {};
    for (const [key, label] of rows) {
      const button = el('button', { className: 'btn' });
      button.onclick = async () => {
        const value = await this.h.onSetting(key);
        this.setSettingButton(key, value);
      };
      this.settingButtons[key] = button;
      host.append(el('div', { className: 'row' }, el('span', { textContent: label }), button));
      this.setSettingButton(key, state[key]);
    }
  }

  setSettingButton(key, value) {
    const b = this.settingButtons[key];
    if (typeof value === 'number') { b.textContent = `${Math.round(value * 100)}%`; b.className = 'btn on'; return; }
    b.textContent = value ? 'On' : 'Off';
    b.className = `btn ${value ? 'on' : 'off'}`;
  }

  // --------------------------------------------------------------- dialogs
  show(id, on) { $(id).hidden = !on; }
  modalOpen() { return ['settings', 'help', 'lesson', 'promo'].some((id) => !$(id).hidden); }
  closeAll() { for (const id of ['settings', 'help', 'lesson']) this.show(id, false); }
  /** Esc: close the topmost dialog.  Returns false when nothing was open. */
  escape() {
    for (const id of ['lesson', 'settings', 'help']) {
      if (!$(id).hidden) { this.show(id, false); return true; }
    }
    if (this.snap?.tutorial) { this.h.onTutorial('exit'); return true; }
    return false;
  }

  toggleSettings(on = $('settings').hidden) { this.h.onClick(); this.show('settings', on); }

  toggleHelp(on = $('help').hidden) {
    if (on && this.modalOpen()) this.closeAll();
    this.h.onClick();
    this.show('help', on);
    if (on) this.setHelp(this.helpIndex);
  }

  setHelp(index) {
    const sections = this.guide.help;
    this.helpIndex = Math.max(0, Math.min(sections.length - 1, index));
    const section = sections[this.helpIndex];
    [...$('help-nav').children].forEach((b, i) => b.classList.toggle('on', i === this.helpIndex));
    const body = $('help-body');
    body.replaceChildren(el('h3', { textContent: section.title }), ...this.paragraphs(section.body));
    if (section.key === 'pieces') {
      const links = el('div', { className: 'lesson-links' });
      for (const p of this.guide.pieces) {
        links.append(el('button', { className: 'btn', textContent: p.name, onclick: () => this.openLesson(p.type, true) }));
      }
      body.append(links);
    }
    $('help-prev').disabled = this.helpIndex === 0;
    $('help-next').disabled = this.helpIndex === sections.length - 1;
  }

  /** Paragraph strings -> DOM; '- ' starts a bullet (consecutive ones share a list). */
  paragraphs(list) {
    const out = [];
    let ul = null;
    for (const text of list) {
      if (text.startsWith('- ')) {
        if (!ul) { ul = el('ul'); out.push(ul); }
        ul.append(el('li', { textContent: text.slice(2) }));
      } else {
        ul = null;
        out.push(el('p', { textContent: text }));
      }
    }
    return out;
  }

  openLesson(type, white = true) {
    const index = Math.max(0, this.guide.pieces.findIndex((p) => p.type === type));
    this.lesson = { index, tab: 0, white };
    this.closeAll();
    this.show('lesson', true);
    this.refreshLesson();
  }

  stepLesson(step) {
    const n = this.guide.pieces.length;
    this.lesson.index = (this.lesson.index + step + n) % n;
    this.lesson.tab = 0;
    this.refreshLesson();
  }

  refreshLesson() {
    const piece = this.guide.pieces[this.lesson.index];
    const side = this.lesson.white ? 'white' : 'black';
    $('lesson-preview').src = this.assetUrl(`previews/${piece.type}_${side}.png`);
    $('lesson-title').textContent = piece.name;
    $('lesson-role').textContent = piece.role;
    $('lesson-meta').textContent = `Boards: ${piece.reach}` + (piece.like ? `  ·  ${piece.like}` : '');
    const tabs = $('lesson-tabs');
    tabs.replaceChildren(
      ...piece.sections.map((s, i) => el('button', {
        className: `btn${i === this.lesson.tab ? ' on' : ''}`,
        textContent: s.title,
        onclick: () => { this.lesson.tab = i; this.refreshLesson(); },
      })),
    );
    $('lesson-body').replaceChildren(...this.paragraphs(piece.sections[this.lesson.tab]?.body ?? []));
  }

  // ------------------------------------------------------------- rendering
  render(snap) {
    this.snap = snap;
    const status = $('status');
    $('status-text').textContent = snap.status;
    status.classList.toggle('check', snap.check);
    status.classList.toggle('over', snap.over);
    const dot = $('turn-dot');
    dot.hidden = snap.over;
    dot.style.background = snap.to_move === 'white' ? 'rgb(244,236,214)' : 'rgb(60,76,110)';
    $('btn-undo').disabled = !snap.can_undo;
    $('btn-cpu').lastChild.textContent = snap.cpu.label;
    $('btn-side').lastChild.textContent = snap.cpu.side_label;
    this.renderCoach(snap.tutorial);
    this.show('promo', snap.promotion);
    this.renderCard(snap.card);
    this.renderMinimaps(snap);
  }

  renderCoach(tut) {
    $('coach').hidden = !tut;
    if (!tut) return;
    $('coach-title').textContent = tut.title;
    $('coach-progress').textContent = tut.progress;
    $('coach-body').replaceChildren(...tut.body.map((line) => el('p', { textContent: line })));
    const feedback = $('coach-feedback');
    feedback.textContent = tut.feedback;
    feedback.classList.toggle('ok', tut.ok);
    $('coach-skip').hidden = tut.solved;
    $('coach-next').hidden = !tut.solved;
    $('coach-next').textContent = tut.next_label;
  }

  renderCard(card) {
    const preview = $('card-preview');
    $('card-more').textContent = card.more;
    if (card.empty) {
      preview.hidden = true;
      $('card-title').textContent = '';
      $('card-side').textContent = '';
      $('card-role').textContent = card.role;
      $('card-moves').replaceChildren();
      $('card-reach').textContent = '';
      $('card-hint').textContent = '';
      return;
    }
    preview.hidden = false;
    preview.src = this.assetUrl(`previews/${card.type}_${card.white ? 'white' : 'black'}.png`);
    $('card-title').textContent = card.title;
    $('card-title').style.color = card.white ? 'rgb(244,216,162)' : 'rgb(176,132,168)';
    $('card-side').textContent = card.side;
    $('card-role').textContent = card.role;
    $('card-moves').replaceChildren(...card.glance.map((line) => el('li', { textContent: line })));
    $('card-reach').textContent = card.reach;
    $('card-hint').textContent = card.hint;
  }

  renderMinimaps(snap) {
    const { cfg } = this;
    const at = new Map();
    for (const p of snap.pieces) if (!p.captured) at.set(p.pos.join(','), p);
    const targets = new Map(snap.targets.map((t) => [t.pos.join(','), t.kind]));
    const selected = snap.selected != null ? snap.pieces[snap.selected] : null;
    for (let level = 0; level < 3; level++) {
      for (let rank = 0; rank < 8; rank++) {
        for (let file = 0; file < 8; file++) {
          const cell = this.cells[level][`${rank},${file}`];
          let base = (rank + file) % 2 ? cfg.mini.dark : cfg.mini.light;
          const key = `${level},${rank},${file}`;
          if (snap.check_square && snap.check_square.join(',') === key) base = cfg.check_square;
          const kind = targets.get(key);
          if (kind) {
            const tint = cfg.markers[kind];
            base = base.map((v, i) => v * 0.35 + tint[i] * 0.65);
          }
          cell.style.background = rgb(base.map(Math.round));
          cell.classList.toggle('sel', !!selected && selected.pos.join(',') === key);
          const piece = at.get(key);
          let img = cell.firstChild;
          if (piece) {
            if (!img) img = cell.appendChild(el('img', { alt: '' }));
            const src = this.assetUrl(`previews/${piece.type}_${piece.color}.png`);
            if (img.dataset.src !== src) { img.src = src; img.dataset.src = src; }
          } else if (img) {
            img.remove();
          }
        }
      }
    }
  }
}
