(() => {
  const panel = document.querySelector('.ops-live');
  if (!panel) return;
  const button = panel.querySelector('[data-ops-refresh]');
  const status = panel.querySelector('[data-ops-status]');
  let busy = false;
  async function refresh(manual) {
    if (busy || (document.hidden && !manual)) return;
    // Never replace a focused area link or a user's text selection in the panel.
    const region = panel.querySelector('[data-ops-body]');
    if (!manual && (region.contains(document.activeElement) || String(window.getSelection()))) return;
    busy = true;
    button.disabled = true;
    if (manual) status.textContent = 'Actualizando…';
    try {
      const response = await fetch(location.pathname + location.search, {cache:'no-store', redirect:'error'});
      if (!response.ok) throw new Error('No disponible');
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      const next = doc.querySelector('[data-ops-body]');
      if (!next) throw new Error('No disponible');
      if (manual || !region.contains(document.activeElement)) region.replaceChildren(...next.childNodes);
      status.textContent = manual ? 'Vista actualizada.' : '';
    } catch {
      status.textContent = 'No se pudo actualizar. Se conserva la última lectura.';
    } finally {
      busy = false;
      button.disabled = false;
      if (manual) button.focus();
    }
  }
  button.addEventListener('click',() => refresh(true));
  setInterval(() => refresh(false),30000);
})();
