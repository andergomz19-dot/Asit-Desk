(() => {
  let theme = 'dark';
  try {
    const saved = localStorage.getItem('asit_theme') || localStorage.getItem('theme');
    if (saved === 'light') theme = 'light';
  } catch {}
  document.documentElement.dataset.theme = theme;
  document.documentElement.classList.toggle('dark', theme === 'dark');
})();
