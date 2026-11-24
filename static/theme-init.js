(() => {
  let theme = 'light';
  try {
    const saved = localStorage.getItem('asit_theme') || localStorage.getItem('theme');
    if (saved === 'light' || saved === 'dark') theme = saved;
  } catch {}
  document.documentElement.dataset.theme = theme;
  document.documentElement.classList.toggle('dark', theme === 'dark');
})();
