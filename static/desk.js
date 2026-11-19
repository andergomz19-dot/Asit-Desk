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
const intro = document.querySelector('#intro');
if (intro && !sessionStorage.getItem('welcome') && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  sessionStorage.setItem('welcome', '1');
  const video = intro.querySelector('video');
  const close = () => { intro.hidden = true; video.pause(); };
  video.src = video.dataset.src;
  intro.hidden = false;
  intro.querySelector('button').addEventListener('click', close);
  video.addEventListener('ended', close);
  video.play().catch(close);
  setTimeout(close, 4000);
}
