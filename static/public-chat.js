(() => {
  const code = /^#chat-([A-Za-z0-9_-]{32,100})$/.exec(location.hash);
  if (!code) return;
  const field = document.querySelector('[data-chat-recovery]');
  field.querySelector('input').value = code[1];
  field.hidden = false;
  history.replaceState(null, '', location.pathname);
})();
