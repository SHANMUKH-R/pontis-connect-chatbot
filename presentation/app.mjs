// Shell, navigation and the order of the talk. The left panel lists the slides, then Project and Team.
// The header has the pager. A terminal slide has tabs: a tab puts a command on the terminal's line.
//   ← →  previous / next slide        ↑ ↓  previous / next tab        Enter  run the command shown

import {
  appShell, initAppShell, workspaceSidebar, pageHeader, pageLayout, pageGrid, contentSection,
  badge, banner, iconButton, tabs, listRow, avatar, mount
} from './vendor/sesama-ui/src/index.mjs';
import { icon, esc, facts, sidePanels } from './lib/ui.mjs';
import { SLIDES, REFERENCE } from './lib/slides.mjs';
import { Terminal } from './lib/terminal.mjs';
import { wake } from './lib/backend.mjs';

const PAGES = [...SLIDES, ...REFERENCE];
const app = document.getElementById('app');
const chosen = new Map();           // slide id -> tab last shown
let current = null;

const pageFromHash = () => PAGES.find(page => `#${page.id}` === location.hash) || PAGES[0];
const treeItem = (page, active, number) => ({
  id: page.id, label: number ? `${number}  ${page.label}` : page.label, icon: icon(page.icon), active: page === active
});

function sidebar(active) {
  return workspaceSidebar({
    brand: { name: 'Team Pontis', badge: 'Demo' },
    workspaceSelector: '<span hidden></span>',
    headerAction: `<button type="button" class="ibtn" data-shell-toggle aria-expanded="true" aria-label="Hide sidebar">${icon('panel-left')}</button>`,
    navigation: SLIDES.map((page, index) => treeItem(page, active, index + 1)),
    groups: [{ title: 'Project', items: REFERENCE.map(page => treeItem(page, active)) }],
    projects: '',
    projectsTitle: '',
    profile: '<footer class="sb-profile"><span class="sb-profile-info pt-course"><span class="sb-profile-name">95-891 Introduction to AI</span><span class="sb-profile-role">Carnegie Mellon · Fall 2026</span></span></footer>'
  });
}

function header(page) {
  const index = PAGES.indexOf(page);
  const pager = `<div class="pt-pager">${iconButton({ icon: 'chevron-left', ariaLabel: 'Previous slide', disabled: index === 0, attributes: 'data-goto="prev"' })}<span class="pt-pager-count">${index + 1} / ${PAGES.length}</span>${iconButton({ icon: 'chevron-right', ariaLabel: 'Next slide', disabled: index === PAGES.length - 1, attributes: 'data-goto="next"' })}</div>`;
  return pageHeader({ title: page.title, icon: icon(page.icon), actions: pager });
}

/* ---------- what each kind of page draws ---------- */
const VIEWS = {
  hero: () => `<div class="pt-hero">
      <p class="pt-eyebrow">95-891 Introduction to AI · Final presentation · Team Pontis</p>
      <h2>A website assistant that shows its sources</h2>
      <p>Members of a regional council of governments ask everyday questions: how to join, where a report is, who to contact. The answers are on the website, spread over about 200 pages. Our assistant answers from that website only, names the page each answer came from, and says so when the website has no answer.</p>
      <div class="pt-roles">${['Shanmukh Rachakunta', 'Jack Edwards', 'Premices Irakoze', 'Akshay Iyer', 'Alan Zhou'].map(name => badge({ label: name, tone: 'neutral' })).join('')}</div>
      <p class="pt-note">→ next slide &nbsp;·&nbsp; ↓ next step on a slide &nbsp;·&nbsp; on a terminal slide, Enter runs the command shown</p>
    </div>`,

  terminal: slide => {
    const key = chosen.get(slide.id) || slide.tabs[0].id;
    const row = `<div class="pt-row">${tabs({ ariaLabel: 'Steps on this slide', variant: 'segmented', panelId: 'pt-panel', activeTabId: key, tabs: slide.tabs.map(tab => ({ id: tab.id, label: tab.label })) })}<span class="pt-note">↑ ↓ steps &nbsp;·&nbsp; ← → slides &nbsp;·&nbsp; Enter runs</span></div>`;
    return `${row}<div id="pt-panel" role="tabpanel" class="pt-panel">${pageGrid([
      { html: '<div data-pt-terminal></div>', span: 8 },
      { html: '<div class="pt-stack" data-pt-side></div>', span: 4 }
    ])}</div>`;
  },

  project: page => pageGrid([
    { html: `<div class="pt-stack">${contentSection({ title: 'Course and client', content: facts(page.course), variant: 'bordered' })}${contentSection({ title: 'What we built', content: facts(page.system), variant: 'bordered' })}</div>`, span: 7 },
    { html: `<div class="pt-ours">${contentSection({ title: 'What the safety layer changed', description: '36 attack questions on a fictional website', content: facts(page.results), variant: 'bordered' })}</div>`, span: 5 }
  ]),

  team: page => pageGrid([
    { html: contentSection({ title: 'Team Pontis', variant: 'bordered', content: `<ul class="pt-people">${page.people.map(([name, role]) => `<li>${listRow({ variant: 'plain', title: name, description: role, leading: avatar({ name, size: 28 }) })}</li>`).join('')}</ul>` }), span: 7 }
  ])
};

function paint(markup) {
  const shell = app.querySelector('[data-sui-app-shell]');
  if (!shell) {
    app.innerHTML = markup;
    initAppShell(app.querySelector('[data-sui-app-shell]'));
    mount(app.querySelector('[data-sui-workspace-sidebar]'));
    return;
  }
  const template = document.createElement('template');
  template.innerHTML = markup;
  shell.querySelector('.sb-main').replaceWith(template.content.querySelector('.sb-main'));
}

// One tab: its command goes on the terminal's line, its notes go beside the terminal.
function showTab(main, slide, id) {
  const tab = slide.tabs.find(candidate => candidate.id === id) || slide.tabs[0];
  chosen.set(slide.id, tab.id);
  main.querySelector('[data-pt-side]').innerHTML = sidePanels(tab);
  current.terminal.suggest(tab.command);
  if (current.terminal.idle) current.terminal.focus();
}

function show(page) {
  current?.dispose();
  current = null;
  let content;
  try {
    content = VIEWS[page.kind](page);
  } catch (error) {
    content = banner({ title: 'This slide could not be drawn', description: esc(error.message), tone: 'error' });
  }
  paint(appShell({ sidebar: sidebar(page), header: header(page), content: pageLayout(content, { variant: 'data' }) }));
  const main = app.querySelector('.sb-main');
  const session = mount(main);
  current = { page, terminal: null, dispose() { this.terminal?.dispose(); session.destroy(); } };
  if (page.kind === 'terminal') {
    current.terminal = new Terminal(main.querySelector('[data-pt-terminal]'));
    showTab(main, page, chosen.get(page.id) || page.tabs[0].id);
    main.addEventListener('sui:tab:change', event => { if (event.detail?.id) showTab(main, page, event.detail.id); });
  }
  for (const item of app.querySelectorAll('[data-sui-workspace-sidebar] [data-sel]')) {
    const active = item.dataset.treeKey === page.id;
    item.classList.toggle('on', active);
    item.toggleAttribute('data-active', active);
    if (active) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  }
  document.title = `${page.label} · Team Pontis`;
  main.querySelector('.sb-content, .sx-page-layout')?.scrollTo?.(0, 0);
}

function go(target) {
  const here = pageFromHash();
  const index = PAGES.indexOf(here);
  const page = target === 'next' ? PAGES[index + 1] : target === 'prev' ? PAGES[index - 1] : PAGES.find(p => p.id === target);
  if (page && page !== here) location.hash = `#${page.id}`;
}

function stepTab(direction) {
  const buttons = [...app.querySelectorAll('.sb-main [role="tab"]')];
  if (!buttons.length) return false;
  const at = buttons.findIndex(button => button.getAttribute('aria-selected') === 'true');
  const next = buttons[at + direction];
  if (!next) return false;
  next.click();
  return true;
}

document.addEventListener('click', event => {
  const link = event.target.closest('[data-goto]');
  if (link) { event.preventDefault(); go(link.dataset.goto); return; }
  const item = event.target.closest('[data-sui-workspace-sidebar] [data-tree-key]');
  if (item && PAGES.some(page => page.id === item.dataset.treeKey)) {
    event.preventDefault();
    event.stopImmediatePropagation();
    go(item.dataset.treeKey);
  }
}, true);

// One rule for the keys: left and right change the slide, up and down change the tab, and Page Up /
// Page Down (a presenter clicker) walk through every tab, then the next slide. The terminal's line
// keeps the keys it needs: while it holds text, or a command is running, they all belong to it.
document.addEventListener('keydown', event => {
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const field = event.target.closest?.('input, textarea, select, [contenteditable], dialog');
  const terminal = current?.terminal;
  const quietLine = field && terminal && field === terminal.input && terminal.empty && terminal.idle;
  if (field && !quietLine) return;
  const moves = {
    ArrowRight: () => go('next'), ArrowLeft: () => go('prev'),
    ArrowDown: () => stepTab(1), ArrowUp: () => stepTab(-1),
    PageDown: () => stepTab(1) || go('next'), PageUp: () => stepTab(-1) || go('prev')
  };
  if (!field) moves[' '] = () => stepTab(1) || go('next');
  if (quietLine && terminal.history.length && (event.key === 'ArrowUp' || event.key === 'ArrowDown')) return;   // command history
  const move = moves[event.key];
  if (!move) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  move();
}, true);

window.addEventListener('hashchange', () => show(pageFromHash()));
show(pageFromHash());
wake();
