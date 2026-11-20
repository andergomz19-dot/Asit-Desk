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
