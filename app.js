const menuToggle = document.querySelector('.menu-toggle');
const navigation = document.querySelector('#primary-navigation');
const submenuToggles = document.querySelectorAll('.submenu-toggle');
const mobileLayout = window.matchMedia('(max-width: 760px)');

document.documentElement.classList.add('js');
menuToggle.hidden = false;

function setSubmenu(button, expanded) {
  button.setAttribute('aria-expanded', String(expanded));
  document.getElementById(button.getAttribute('aria-controls')).hidden = !expanded;
}

function closeSubmenus() {
  submenuToggles.forEach(button => setSubmenu(button, false));
}

function setMobileMenu(expanded) {
  menuToggle.setAttribute('aria-expanded', String(expanded));
  navigation.hidden = mobileLayout.matches && !expanded;
  if (!expanded) closeSubmenus();
}

submenuToggles.forEach(button => {
  button.hidden = false;
  setSubmenu(button, false);

  button.addEventListener('click', () => {
    const expanded = button.getAttribute('aria-expanded') === 'true';
    closeSubmenus();
    setSubmenu(button, !expanded);
  });

  const item = button.closest('.nav-item');
  item.addEventListener('pointerenter', event => {
    if (!mobileLayout.matches && event.pointerType === 'mouse') {
      closeSubmenus();
      setSubmenu(button, true);
    }
  });
  item.addEventListener('pointerleave', () => {
    if (!mobileLayout.matches && !item.contains(document.activeElement)) {
      setSubmenu(button, false);
    }
  });
  item.addEventListener('focusout', event => {
    if (!item.contains(event.relatedTarget)) setSubmenu(button, false);
  });
});

menuToggle.addEventListener('click', () => {
  setMobileMenu(menuToggle.getAttribute('aria-expanded') !== 'true');
});

document.addEventListener('click', event => {
  if (!event.target.closest('.site-header')) setMobileMenu(false);
});

document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  if (document.querySelector('#connect-chat').open) return;
  const expandedSubmenu = document.querySelector('.submenu-toggle[aria-expanded="true"]');
  if (expandedSubmenu) {
    closeSubmenus();
    expandedSubmenu.focus();
  } else if (mobileLayout.matches && menuToggle.getAttribute('aria-expanded') === 'true') {
    setMobileMenu(false);
    menuToggle.focus();
  }
});

// Keep navigation visible on desktop and collapsed when entering the mobile layout.
mobileLayout.addEventListener('change', () => setMobileMenu(false));
setMobileMenu(false);

// Chat state is kept in this tab's session; storage failures fall back to memory.
const chatLauncher = document.querySelector('#chat-launcher');
const chatDialog = document.querySelector('#connect-chat');
const chatForm = document.querySelector('#chat-form');
const chatInput = document.querySelector('#chat-input');
const chatSend = document.querySelector('#chat-send');
const chatMessages = document.querySelector('#chat-messages');
const chatScroll = document.querySelector('#chat-scroll');
const chatStatus = document.querySelector('#chat-status');
const chatExpand = document.querySelector('#chat-expand');
const chatRefresh = document.querySelector('#chat-refresh');
const suggestedQuestions = document.querySelectorAll('.chat-suggestions button');
const chatStorageKey = 'connect-assistant-history';
let chatHistory = [];
let responsePending = false;
let activeChatRequest = null;

// First-time visitors. The chat asks each browser once whether this is its first visit and
// remembers the answer: no account and no identifier, only "yes" or "no" and when it was given.
// A "yes" counts for 24 hours, so everything a newcomer asks on their first day is marked as such.
const firstVisitPrompt = document.querySelector('#chat-first-visit');
const firstVisitKey = 'connect-first-visit';
const firstVisitWindowMs = 24 * 60 * 60 * 1000;
let firstVisitAnswer = null;
try {
  const saved = JSON.parse(localStorage.getItem(firstVisitKey) || 'null');
  if (saved && typeof saved.isNew === 'boolean' && Number.isFinite(saved.at)) firstVisitAnswer = saved;
} catch {
  // Without browser storage the answer lasts for this page only.
}

// true: a newcomer inside their first day. false: not new, or the day has passed. null: not answered.
function firstVisitFlag() {
  if (!firstVisitAnswer) return null;
  return firstVisitAnswer.isNew && Date.now() - firstVisitAnswer.at < firstVisitWindowMs;
}

// A visitor who skipped the question above the chat is asked once more, under their first message.
// The message is sent only after they answer, because the answer travels with it: asking while the
// reply is already on its way would leave a newcomer's first question unmarked. Nobody is held up
// for long: with no answer after a few seconds the message is sent anyway, marked "not answered".
const firstVisitLabel = firstVisitPrompt.querySelector('p');
const firstVisitActions = firstVisitPrompt.querySelector('.chat-first-visit-actions');
const firstVisitQuestion = firstVisitLabel.textContent;
const firstVisitHome = document.createComment('first-visit question');
firstVisitPrompt.before(firstVisitHome);
const firstVisitWaitMs = 10000;
let firstVisitAsked = false;
let endFirstVisitWait = null;

function askFirstVisit(controller) {
  if (firstVisitAnswer || firstVisitAsked) return Promise.resolve();
  firstVisitAsked = true;
  firstVisitLabel.textContent = `Before I answer: ${firstVisitQuestion.charAt(0).toLowerCase()}${firstVisitQuestion.slice(1)}`;
  chatMessages.after(firstVisitPrompt);
  firstVisitPrompt.hidden = false;
  chatStatus.textContent = 'One quick question before your answer.';
  scrollToLatestMessage();
  // Focus goes to the pair of buttons, not to "Yes" itself, so a second press of Enter answers nothing.
  firstVisitActions.tabIndex = -1;
  firstVisitActions.focus({ preventScroll: true });
  return new Promise(resolve => {
    const finish = () => {
      clearTimeout(timer);
      controller.signal.removeEventListener('abort', finish);
      endFirstVisitWait = null;
      // Unanswered, the question goes back above the chat and does not interrupt again.
      firstVisitLabel.textContent = firstVisitQuestion;
      firstVisitHome.after(firstVisitPrompt);
      resolve();
    };
    const timer = setTimeout(finish, firstVisitWaitMs);
    controller.signal.addEventListener('abort', finish);
    endFirstVisitWait = finish;
  });
}

// The chat API is on this page's origin unless the chat-api-base meta tag in index.html names another one.
// A copy opened from this computer always uses the backend that served it, so local work never
// depends on, or writes to, the hosted backend.
const servedLocally = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname);
const chatApiBase = servedLocally
  ? ''
  : (document.querySelector('meta[name="chat-api-base"]')?.content || '').trim().replace(/\/+$/, '');
// A static host serves the page but has no chat API behind it: it answers /chat with "not found" or
// "method not allowed". That is a setup gap, not an outage, so it gets its own message and no retry.
const chatNotConnected = {
  answer: 'The assistant is not connected on this page yet. It answers when the site is opened from the project backend.',
  sources: [],
  status: 'unavailable'
};
// A free host puts an idle backend to sleep and takes about a minute to wake it. Start waking it
// as the page loads, and give the first question long enough to outlast that wake-up.
if (chatApiBase) fetch(`${chatApiBase}/health`, { mode: 'no-cors' }).catch(() => {});
const chatRequestTimeoutMs = 90000;
// Sources and links in an answer may point to the organization's site and to the document and form
// hosts it uses. Text and addresses from the backend are untrusted: anything else stays plain text.
const chatSourceHosts = ['connectgovs.org', 'drive.google.com', 'docs.google.com', 'forms.gle', 'eepurl.com', 'mailchi.mp'];

function trustedChatUrl(address) {
  let url;
  try { url = new URL(address); } catch { return null; }
  const allowedHost = chatSourceHosts.some(host => url.hostname === host || url.hostname.endsWith(`.${host}`));
  return url.protocol === 'https:' && allowedHost ? url : null;
}

function chatLink(url, text) {
  const link = document.createElement('a');
  link.href = url.href;
  link.textContent = text;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.setAttribute('aria-label', `${text} (opens in a new tab)`);
  return link;
}

// Write an answer as text, turning each trusted address in it into a link.
function appendAnswerText(paragraph, text) {
  let written = 0;
  for (const match of text.matchAll(/https?:\/\/[^\s<>"')\]]+/g)) {
    const address = match[0].replace(/[.,;:!?]+$/, '');
    const url = trustedChatUrl(address);
    if (!url) continue;
    paragraph.append(text.slice(written, match.index), chatLink(url, address));
    written = match.index + address.length;
  }
  paragraph.append(text.slice(written));
}

// Response: { answer: string, sources: [{ title, url }], status: 'ok' | 'unavailable' | 'error' }.
async function sendChatMessage(question, replyIndex, controller) {
  // Earlier questions give a follow-up like "Who is eligible?" its context.
  const asked = chatHistory.slice(0, replyIndex).filter(message => message.role === 'user').map(message => message.answer);
  if (asked.at(-1) === question) asked.pop();
  const response = await fetch(`${chatApiBase}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, history: asked.slice(-6), first_visit: firstVisitFlag() }),
    signal: controller.signal
  });
  if (response.status === 404 || response.status === 405) return chatNotConnected;
  if (!response.ok) throw new Error(`Chat request failed with status ${response.status}`);
  return response.json();
}

function saveChatHistory() {
  try {
    sessionStorage.setItem(chatStorageKey, JSON.stringify(chatHistory));
  } catch {
    // The current conversation remains available when browser storage is disabled or full.
  }
}

function scrollToLatestMessage() {
  chatScroll.scrollTop = chatMessages.childElementCount ? chatScroll.scrollHeight : 0;
}

function updateChatControls() {
  chatSend.disabled = responsePending || !chatInput.value.trim();
  suggestedQuestions.forEach(button => { button.disabled = responsePending; });
  chatMessages.querySelectorAll('.chat-retry').forEach(button => { button.disabled = responsePending; });
  chatStatus.textContent = responsePending ? 'Finding an answer…' : '';
}

function renderChatMessage(message, index) {
  const item = document.createElement('div');
  item.className = `chat-message chat-message-${message.role}`;
  if (message.status === 'error') item.classList.add('chat-message-error');

  const label = document.createElement('span');
  label.className = 'chat-message-label';
  label.textContent = message.role === 'user' ? 'You' : 'CONNECT · Assistant';
  if (message.status === 'error') label.textContent = 'CONNECT · Response unavailable';
  const answer = document.createElement('p');
  if (message.role === 'user') answer.textContent = message.answer;
  else appendAnswerText(answer, message.answer);
  item.append(label, answer);

  const sources = document.createElement('div');
  sources.className = 'chat-sources';
  const sourceList = document.createElement('ul');
  for (const source of Array.isArray(message.sources) ? message.sources : []) {
    const url = trustedChatUrl(source.url);
    if (!url) continue;
    const sourceItem = document.createElement('li');
    sourceItem.append(chatLink(url, source.title || 'CONNECT source'));
    sourceList.append(sourceItem);
  }
  if (sourceList.childElementCount) {
    const sourceLabel = document.createElement('strong');
    sourceLabel.textContent = 'Sources';
    sources.append(sourceLabel, sourceList);
    item.append(sources);
  }

  if (message.status === 'error' && message.retryQuestion) {
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'chat-retry';
    retry.textContent = 'Try again';
    retry.addEventListener('click', () => submitChatMessage(message.retryQuestion, index));
    item.append(retry);
  }
  const previous = chatMessages.children[index];
  if (previous) previous.replaceWith(item);
  else chatMessages.append(item);
}

async function submitChatMessage(question, retryIndex = null) {
  question = question.trim();
  if (!question || question.length > 2000 || responsePending) return;
  responsePending = true;
  const controller = new AbortController();
  activeChatRequest = controller;
  if (retryIndex === null) {
    const message = { role: 'user', answer: question };
    chatHistory.push(message);
    renderChatMessage(message, chatHistory.length - 1);
    scrollToLatestMessage();
    chatInput.value = '';
  }
  const replyIndex = retryIndex ?? chatHistory.length;
  chatInput.focus({ preventScroll: true });
  updateChatControls();
  saveChatHistory();

  if (retryIndex === null) {
    await askFirstVisit(controller);
    // Refresh can start another conversation while the first-visit question is still open.
    if (activeChatRequest !== controller) return;
    updateChatControls();
    chatInput.focus({ preventScroll: true });
  }
  // The time limit covers the request only, not the moment spent on the question above.
  const timeout = setTimeout(() => controller.abort(), chatRequestTimeoutMs);

  let response;
  try {
    response = await sendChatMessage(question, replyIndex, controller);
    if (!response || typeof response.answer !== 'string' || !['ok', 'unavailable', 'error'].includes(response.status)) {
      throw new Error('Invalid assistant response');
    }
  } catch {
    response = { answer: 'We couldn’t load a response. Please try again.', sources: [], status: 'error' };
  } finally {
    clearTimeout(timeout);
  }
  // Refresh can start another conversation while this request is still settling.
  if (activeChatRequest !== controller) return;
  activeChatRequest = null;
  const message = { role: 'assistant', answer: response.answer, sources: response.sources, status: response.status, retryQuestion: question };
  chatHistory[replyIndex] = message;
  renderChatMessage(message, replyIndex);
  if (replyIndex === chatHistory.length - 1) scrollToLatestMessage();
  saveChatHistory();
  responsePending = false;
  updateChatControls();
}

function closeChat() {
  chatDialog.close();
}

function setChatExpanded(expanded) {
  chatDialog.classList.toggle('is-expanded', expanded);
  chatExpand.setAttribute('aria-expanded', String(expanded));
  chatExpand.setAttribute('aria-label', expanded ? 'Collapse chat' : 'Expand chat');
  chatExpand.title = expanded ? 'Collapse chat' : 'Expand chat';
}

chatExpand.addEventListener('click', () => {
  setChatExpanded(chatExpand.getAttribute('aria-expanded') !== 'true');
});

document.addEventListener('focusin', event => {
  if (chatDialog.open && chatDialog.classList.contains('is-expanded') && !chatDialog.contains(event.target)) {
    setChatExpanded(false);
  }
});

chatRefresh.addEventListener('click', () => {
  activeChatRequest?.abort();
  activeChatRequest = null;
  responsePending = false;
  chatHistory = [];
  chatMessages.replaceChildren();
  chatInput.value = '';
  saveChatHistory();
  updateChatControls();
  chatStatus.textContent = 'New conversation started.';
  scrollToLatestMessage();
  chatInput.focus({ preventScroll: true });
});

firstVisitPrompt.hidden = firstVisitAnswer !== null;
firstVisitPrompt.querySelectorAll('button').forEach(button => {
  button.addEventListener('click', () => {
    firstVisitAnswer = { isNew: button.dataset.firstVisit === 'yes', at: Date.now() };
    try {
      localStorage.setItem(firstVisitKey, JSON.stringify(firstVisitAnswer));
    } catch {
      // Kept in memory for this page when storage is unavailable.
    }
    firstVisitPrompt.hidden = true;
    if (endFirstVisitWait) {
      // Asked under a first message: sending that message now takes over the status line and focus.
      endFirstVisitWait();
      return;
    }
    chatStatus.textContent = 'Thanks.';
    chatInput.focus({ preventScroll: true });
  });
});

chatLauncher.hidden = false;
chatLauncher.addEventListener('click', () => {
  if (chatDialog.open) {
    closeChat();
  } else {
    setMobileMenu(false);
    chatDialog.show();
    chatLauncher.setAttribute('aria-expanded', 'true');
    chatInput.focus({ preventScroll: true });
    scrollToLatestMessage();
  }
});
document.querySelector('#chat-close').addEventListener('click', closeChat);
chatDialog.addEventListener('close', () => {
  chatLauncher.setAttribute('aria-expanded', 'false');
  chatLauncher.focus({ preventScroll: true });
});
chatDialog.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    if (chatDialog.classList.contains('is-expanded')) {
      setChatExpanded(false);
      chatExpand.focus({ preventScroll: true });
    } else {
      closeChat();
    }
  }
});
chatInput.addEventListener('input', updateChatControls);
chatInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    chatForm.requestSubmit();
  }
});
chatForm.addEventListener('submit', event => {
  event.preventDefault();
  submitChatMessage(chatInput.value);
});
suggestedQuestions.forEach(button => {
  button.addEventListener('click', () => submitChatMessage(button.textContent));
});

try {
  const saved = JSON.parse(sessionStorage.getItem(chatStorageKey) || '[]');
  if (Array.isArray(saved)) {
    chatHistory = saved.filter(message => message && ['user', 'assistant'].includes(message.role) && typeof message.answer === 'string');
    chatHistory.forEach(renderChatMessage);
  }
} catch {
  // A new conversation is used when saved data cannot be read.
}
updateChatControls();
