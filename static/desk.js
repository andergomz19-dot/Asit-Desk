const show = document.querySelector('[data-show]');
show?.addEventListener('change', () => {
  document.getElementById('password').type = show.checked ? 'text' : 'password';
});
document.querySelector('[data-back]')?.addEventListener('click', () => history.back());
const root = document.documentElement;
document.querySelector('button[data-theme]')?.addEventListener('click', () => {
  const theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  root.dataset.theme = theme;
  root.classList.toggle('dark', theme === 'dark');
  try { localStorage.setItem('asit_theme', theme); } catch {}
});
const film = document.querySelector('.login-film');
if (film) {
  const control = document.querySelector('[data-motion]');
  const preference = matchMedia('(prefers-reduced-motion: reduce)');
  const play = () => {
    if (!film.getAttribute('src')) film.src = film.dataset.src;
    film.play().catch(() => { control.textContent = 'Reproducir fondo'; });
  };
  const syncLabel = () => { control.textContent = film.paused ? 'Reproducir fondo' : 'Pausar fondo'; };
  control.hidden = false;
  film.addEventListener('play', syncLabel);
  film.addEventListener('pause', syncLabel);
  control.addEventListener('click', () => film.paused ? play() : film.pause());
  preference.addEventListener('change', () => preference.matches ? film.pause() : play());
  syncLabel();
  if (!preference.matches) play();
}

const conversation = document.querySelector('[data-chat-stream]');
if (conversation) {
  let pending = false;
  async function refreshConversation() {
    if (document.hidden || pending) return;
    pending = true;
    try {
      const response = await fetch(location.href, {cache: 'no-store'});
      if (!response.ok) return;
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      const stream = html.querySelector('[data-chat-stream]');
      if (stream && stream.innerHTML !== conversation.innerHTML) {
        const atBottom = conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight < 24;
        conversation.replaceChildren(...stream.childNodes);
        if (atBottom) conversation.scrollTop = conversation.scrollHeight;
      }
    } catch { /* Retry on the next refresh. */ }
    finally { pending = false; }
  }
  setInterval(refreshConversation, 5000);
}

document.querySelector('[data-template]')?.addEventListener('change', event => {
  const field = event.target.form.elements.body;
  if (event.target.value) field.setRangeText(event.target.value, field.selectionStart, field.selectionEnd, 'end');
  event.target.selectedIndex = 0;
  field.focus();
});

document.querySelector('[data-manual-folder]')?.addEventListener('change', event => {
  const input = event.target;
  input.form.elements.paths.value = JSON.stringify(Array.from(input.files, file => file.webkitRelativePath));
});

const privateCode = document.querySelector('form[action="/consultar"] input[name="code"]');
if (privateCode && /^#[A-Za-z0-9_-]{32,100}$/.test(location.hash)) {
  privateCode.value = location.hash.slice(1);
  history.replaceState(null, '', location.pathname + location.search);
}


const bellCount = document.querySelector('[data-notice-count]');
const noticeMenu = document.querySelector('.notice-menu');
const noticeBody = document.querySelector('[data-notice-body]');
const enableNotices = document.querySelector('[data-enable-notices]');
const installButton = document.querySelector('[data-install-app]');
const worker = 'serviceWorker' in navigator
  ? navigator.serviceWorker.register('/service-worker.js').catch(() => null)
  : Promise.resolve(null);

let installPrompt;
window.addEventListener('beforeinstallprompt', event => {
  if (!installButton) return;
  event.preventDefault();
  installPrompt = event;
  installButton.hidden = false;
});
installButton?.addEventListener('click', async () => {
  if (!installPrompt) return;
  await installPrompt.prompt();
  installPrompt = null;
  installButton.hidden = true;
});
window.addEventListener('appinstalled', () => {
  if (installButton) installButton.hidden = true;
});

async function loadNotices() {
  try {
    const response = await fetch('/notificaciones');
    const html = new DOMParser().parseFromString(await response.text(), 'text/html');
    const list = html.querySelector('[data-notification-content]');
    if (!response.ok || !list) throw Error();
    noticeBody.replaceChildren(...list.childNodes);
  } catch {
    noticeBody.textContent = 'No se pudieron cargar los avisos. Abre Ver todas para volver a intentarlo.';
  }
}
noticeMenu?.addEventListener('toggle', () => { if (noticeMenu.open) loadNotices(); });
document.addEventListener('click', event => {
  if (noticeMenu?.open && !noticeMenu.contains(event.target)) noticeMenu.open = false;
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && noticeMenu?.open) {
    noticeMenu.open = false;
    noticeMenu.querySelector('summary').focus();
  }
});
if ('Notification' in window && enableNotices) {
  enableNotices.hidden = Notification.permission !== 'default';
  enableNotices.addEventListener('click', async () => {
    const permission = await Notification.requestPermission();
    enableNotices.hidden = permission !== 'default';
  });
}

// Sound is unlocked only by a real user gesture (browser autoplay policy).
const soundButton = document.querySelector('[data-issue-sound]');
const soundKey = 'asit-issue-sound:' + bellCount?.dataset.noticeCount;
const soundCursor = soundKey + ':cursor';
let audioContext, lastIssue;
let soundEnabled = true;
try { soundEnabled = localStorage.getItem(soundKey) !== 'off'; } catch {}
function soundLabel() {
  if (!soundButton) return;
  const active = soundEnabled && audioContext?.state === 'running';
  soundButton.setAttribute('aria-pressed', String(!!active));
  soundButton.textContent = active ? 'Silenciar sonido de incidencias' : 'Activar sonido de incidencias';
}
async function unlockSound() {
  if (!soundButton || !soundEnabled) return;
  try {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) { soundButton.disabled = true; soundButton.textContent = 'Sonido no disponible'; return; }
    audioContext ||= new Audio();
    if (audioContext.state !== 'running') await audioContext.resume();
    soundLabel();
  } catch {}
}
function playIssueSound() {
  if (!soundEnabled || audioContext?.state !== 'running') return;
  const start = audioContext.currentTime;
  for (const [index,frequency] of [660,880].entries()) {
    const oscillator = audioContext.createOscillator(), gain = audioContext.createGain();
    const t = start + index * .18;
    oscillator.type = 'sine'; oscillator.frequency.value = frequency;
    gain.gain.setValueAtTime(.001,t);
    gain.gain.exponentialRampToValueAtTime(.12,t+.025);
    gain.gain.exponentialRampToValueAtTime(.001,t+.15);
    oscillator.connect(gain); gain.connect(audioContext.destination);
    oscillator.start(t); oscillator.stop(t+.16);
  }
}
soundButton?.addEventListener('click', async () => {
  if (soundEnabled && audioContext?.state === 'running') soundEnabled = false;
  else soundEnabled = true;
  try { localStorage.setItem(soundKey,soundEnabled?'on':'off'); } catch {}
  if (soundEnabled) { await unlockSound(); playIssueSound(); }
  soundLabel();
});
document.addEventListener('pointerdown', event => { if (!event.target.closest('[data-issue-sound]')) unlockSound(); }, {passive:true});
document.addEventListener('keydown', event => { if (!event.target.closest?.('[data-issue-sound]')) unlockSound(); });
window.addEventListener('storage', event => {
  if (event.key === soundKey) { soundEnabled = event.newValue !== 'off'; soundLabel(); }
});
soundLabel();
async function newIssueSound(value) {
  if (!soundButton || !Number.isSafeInteger(value) || value < 0) return;
  const previous=lastIssue;
  lastIssue=Math.max(lastIssue??0,value);
  if (previous===undefined || value<=previous) return;
  if (!soundEnabled || audioContext?.state!=='running') return;
  const claim=()=>{
    try {
      if (Number(localStorage.getItem(soundCursor)||0)>=value) return;
      localStorage.setItem(soundCursor,String(value));
    } catch {}
    playIssueSound();
  };
  if (navigator.locks) await navigator.locks.request(soundCursor,claim);
  else claim();
}

// Keep the badge independent of the bell, sound, and OS notification permission.
const noticeAccount=document.body.dataset.noticeAccount || bellCount?.dataset.noticeCount;
const logoutBadgeKey='asit-badge-signout';
let endingNoticeSession=false;
async function updateAppBadge(count) {
  try {
    if (count === 0 && typeof navigator.clearAppBadge === 'function') await navigator.clearAppBadge();
    else if (typeof navigator.setAppBadge === 'function') await navigator.setAppBadge(count);
  } catch { /* The OS can suppress the badge; the in-app bell remains available. */ }
}
document.addEventListener('submit', event => {
  if (!event.target.matches('form[action="/salir"]')) return;
  endingNoticeSession=true;
  try { sessionStorage.setItem(logoutBadgeKey,'1'); } catch {}
  void updateAppBadge(0);
});
let badgeSignout=false;
try {
  badgeSignout=sessionStorage.getItem(logoutBadgeKey)==='1';
  if (badgeSignout) sessionStorage.removeItem(logoutBadgeKey);
} catch {}
// Guest or public tabs must not erase the installed app's badge for the same origin.
if (!noticeAccount && (badgeSignout || (location.pathname==='/login' && matchMedia('(display-mode: standalone)').matches))) {
  void updateAppBadge(0);
}

function showUnreadCount(count,direct) {
  void updateAppBadge(count);
  document.querySelector('.chat-bubble')?.classList.toggle('has-unread', direct > 0);
  if (!bellCount) return;
  bellCount.hidden = count === 0;
  noticeMenu?.classList.toggle('has-unread', count > 0);
  bellCount.textContent = count > 50 ? '50+' : String(count);
  bellCount.closest('summary')?.setAttribute('aria-label', 'Notificaciones: ' + count + ' sin leer');
}
async function showDesktopNotice(latest) {
  const registration = await worker;
  const marker = 'asit-notice:' + noticeAccount;
  if (!registration || endingNoticeSession || localStorage.getItem(marker) === latest) return;
  localStorage.setItem(marker, latest);
  await registration.showNotification('ASIT DESK', {
    body: 'Tienes un aviso nuevo. Abre el portal para consultar los detalles.',
    icon: '/static/app-192.png', tag: 'asit-activity'
  });
}

let lastNotice;
let refreshingNotices = false;
async function refreshNotices() {
  if (!noticeAccount || refreshingNotices || endingNoticeSession) return;
  refreshingNotices = true;
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),8000);
  try {
    const response = await fetch('/notificaciones/contador',{cache:'no-store',signal:controller.signal});
    if (endingNoticeSession) return;
    if (response.redirected || response.status === 401 || response.status === 403) {
      showUnreadCount(0,0);
      lastNotice=undefined;
      return;
    }
    if (!response.ok) return;
    const {count, latest, direct, new_issue} = await response.json();
    if (endingNoticeSession || !Number.isSafeInteger(count) || count < 0) return;
    showUnreadCount(count,direct);
    void newIssueSound(new_issue).catch(()=>{});
    const previous = lastNotice;
    lastNotice = latest;
    if (noticeMenu?.open && latest !== previous && !noticeBody?.contains(document.activeElement)) void loadNotices();
    if (previous === undefined || !latest || latest === previous ||
        !('Notification' in window) || Notification.permission !== 'granted') return;
    void showDesktopNotice(latest).catch(()=>{});
  } catch { /* Retry on the next refresh, preserving the last known badge. */ }
  finally { clearTimeout(timeout); refreshingNotices = false; }
}
if (noticeAccount) {
  void refreshNotices();
  setInterval(refreshNotices, 10000);
  for (const event of ['focus','pageshow','online']) window.addEventListener(event,refreshNotices);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) void refreshNotices(); });
}

const floatingPanel = document.querySelector('[data-floating-panel]');
if (floatingPanel) {
  const content = floatingPanel.querySelector('[data-floating-body]');
  const bubble = document.querySelector('.chat-bubble');
  let route = sessionStorage.getItem('asit-chat-route') || '/chat-interno';
  let version = 0;
  async function openChat(url) {
    route = url;
    sessionStorage.setItem('asit-chat-route', url);
    sessionStorage.setItem('asit-chat-open', '1');
    floatingPanel.hidden = false;
    bubble.hidden = true;
    bubble.setAttribute('aria-expanded', 'true');
    content.textContent = 'Cargando conversación…';
    const sequence = ++version;
    try {
      const response = await fetch(url);
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      const fragment = html.querySelector('[data-floating-content]');
      if (!fragment || !response.ok) throw Error();
      if (sequence === version) { content.replaceChildren(fragment); initializeChat(fragment); }
    } catch {
      if (sequence === version) content.textContent = 'La conversación no está disponible. Vuelve a abrir el chat.';
    }
  }
  bubble.addEventListener('click', () => openChat(route));
  floatingPanel.querySelector('[data-floating-toggle]').addEventListener('click', () => {
    floatingPanel.hidden = true;
    bubble.hidden = false;
    bubble.setAttribute('aria-expanded', 'false');
    sessionStorage.removeItem('asit-chat-open');
    bubble.focus();
  });
  content.addEventListener('click', event => {
    const link = event.target.closest('[data-floating-link]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openChat(link.getAttribute('href'));
  });
  content.addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.target;
    const button = event.submitter || form.querySelector('button[type=submit], button.primary');
    const fields = new FormData(form);
    if (event.submitter?.name) fields.append(event.submitter.name, event.submitter.value);
    button.disabled = true;
    try {
      const response = await fetch(form.action, {method:'POST', body:form.enctype === 'multipart/form-data' ? fields : new URLSearchParams(fields)});
      if (!response.ok || !response.redirected || new URL(response.url).pathname !== route) throw Error();
      await openChat(route);
    } catch {
      let error = form.querySelector('[role="alert"]');
      if (!error) {
        error = document.createElement('p');
        error.setAttribute('role', 'alert');
        form.append(error);
      }
      error.textContent = 'No se confirmó el envío. Revisa la conversación antes de reintentar.';
      button.disabled = false;
    }
  });
  setInterval(async () => {
    const stream = content.querySelector('[data-chat-stream]');
    if (!stream || floatingPanel.hidden || document.hidden) return;
    try {
      const response = await fetch(route);
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      const update = html.querySelector('[data-floating-content] [data-chat-stream]');
      if (update && stream.isConnected && stream.innerHTML !== update.innerHTML) {
        const nearEnd = stream.scrollHeight - stream.scrollTop - stream.clientHeight < 48;
        stream.replaceChildren(...update.childNodes);
        if (nearEnd) scrollChatToEnd(stream);
      }
    } catch { /* Retry on the next refresh. */ }
  }, 7000);
  if (sessionStorage.getItem('asit-chat-open') === '1') openChat(route);
}

document.addEventListener('click', event => {
  const button = event.target.closest('[data-emoji]');
  if (!button) return;
  const field = button.form.elements.message;
  const emoji = button.dataset.emoji;
  if (field.value.length - (field.selectionEnd - field.selectionStart) + emoji.length > field.maxLength) return;
  field.setRangeText(emoji, field.selectionStart, field.selectionEnd, 'end');
  field.focus();
});

document.addEventListener('keydown', event => {
  const field = event.target;
  if (!field.matches('textarea[name="message"]') || event.key !== 'Enter' ||
      event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (event.repeat || field.form.querySelector('button.primary:disabled')) return;
  if (field.value.trim() || field.form.elements.files?.files.length) field.form.requestSubmit();
});


