const show = document.querySelector('[data-show]');
show?.addEventListener('change', () => {
  document.getElementById('password').type = show.checked ? 'text' : 'password';
});
document.querySelector('[data-back]')?.addEventListener('click', () => history.back());
const root = document.documentElement;
root.classList.toggle('dark', localStorage.getItem('theme') === 'dark');
document.querySelector('[data-theme]')?.addEventListener('click', () => {
  localStorage.setItem('theme', root.classList.toggle('dark') ? 'dark' : 'light');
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
async function refreshNotices() {
  if (!bellCount || document.hidden) return;
  try {
    const response = await fetch('/notificaciones/contador');
    const count = await response.text();
    if (!response.ok || !/^\d+$/.test(count)) return;
    bellCount.hidden = count === '0';
    bellCount.textContent = Number(count) > 50 ? '50+' : count;
    bellCount.closest('a').setAttribute('aria-label', 'Notificaciones: ' + count + ' sin leer');
  } catch { /* Retry on the next refresh. */ }
}
if (bellCount) {
  refreshNotices();
  setInterval(refreshNotices, 10000);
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
      if (sequence === version) content.replaceChildren(fragment);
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
  document.addEventListener('click', event => {
    const link = event.target.closest('[data-floating-link]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openChat(link.getAttribute('href'));
  });
  content.addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.target;
    const button = form.querySelector('button');
    button.disabled = true;
    try {
      const response = await fetch(form.action, {method:'POST', body:new URLSearchParams(new FormData(form))});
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
        stream.replaceChildren(...update.childNodes);
      }
    } catch { /* Retry on the next refresh. */ }
  }, 7000);
  if (sessionStorage.getItem('asit-chat-open') === '1') openChat(route);
}
