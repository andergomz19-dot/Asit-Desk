(() => {
  'use strict';
  const form = document.querySelector('#issue-follow-form');
  const input = form?.querySelector('input[type=file][name=files]');
  const list = document.querySelector('#issue-pending-files');
  const feedback = document.querySelector('#issue-upload-feedback');
  if (!input || !list || !feedback) return;
  const imageTypes = new Map([['image/png', 'png'], ['image/jpeg', 'jpg'], ['image/webp', 'webp'], ['image/gif', 'gif']]);
  const saved = form.elements.namedItem('use_files');
  let pending = [], nextCapture = 0;
  try {
    input.files = new DataTransfer().files;
  } catch {
    const hint = document.querySelector('#issue-paste-hint');
    if (hint) hint.textContent = 'Para añadir una captura, guárdala y usa Adjuntar archivos.';
    return;
  }
  function limits(files, maximum) {
    const count = saved?.checked ? Number(saved.dataset.fileCount) : 0;
    const bytes = saved?.checked ? Number(saved.dataset.fileBytes) : 0;
    if (count + files.length > 5) return 'Puedes adjuntar hasta 5 archivos, incluidos los del borrador.';
    if (bytes + files.reduce((total, file) => total + file.size, 0) > maximum) {
      return maximum === 2800000 ? 'Para enviar por correo, los adjuntos deben sumar hasta 2.8 MB.' : 'Los adjuntos deben sumar hasta 5 MB, incluidos los del borrador.';
    }
    return '';
  }
  function redraw() {
    list.replaceChildren();
    for (const [index, file] of pending.entries()) {
      const row = document.createElement('li');
      row.className = 'issue-pending-file';
      if (imageTypes.has(file.type)) {
        const thumbnail = document.createElement('img');
        thumbnail.alt = '';
        thumbnail.hidden = true;
        const reader = new FileReader();
        reader.addEventListener('load', () => {
          thumbnail.src = reader.result;
          thumbnail.hidden = false;
        }, {once: true});
        reader.readAsDataURL(file);
        row.append(thumbnail);
      }
      const label = document.createElement('span');
      label.textContent = file.name;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = '×';
      remove.title = 'Quitar '+file.name;
      remove.setAttribute('data-asit-custom-icon','');
      remove.setAttribute('aria-label', 'Quitar ' + file.name);
      remove.addEventListener('click', () => {
        replace(pending.filter((_, i) => i !== index));
        (list.querySelectorAll('button')[Math.min(index, pending.length - 1)] || input).focus();
      });
      row.append(label, remove);
      list.append(row);
    }
    list.hidden = pending.length === 0;
  }
  function replace(files, message) {
    const transfer = new DataTransfer();
    for (const file of files) transfer.items.add(file);
    input.files = transfer.files;
    pending = files;
    redraw();
    feedback.textContent = message || (files.length ? files.length + (files.length === 1 ? ' archivo listo para enviar.' : ' archivos listos para enviar.') : '');
  }
  function append(added) {
    const files = [...pending, ...added];
    const error = limits(files, 5 * 1024 * 1024);
    replace(error ? pending : files, error);
  }
  input.addEventListener('change', () => append([...input.files]));
  form.addEventListener('paste', event => {
    if (!event.target.closest('textarea[name=body], #rich-reply-editor')) return;
    const clip = event.clipboardData;
    if (!clip) return;
    let incoming = [...(clip.files || [])];
    if (!incoming.length) incoming = [...(clip.items || [])].filter(item => item.kind === 'file').map(item => item.getAsFile()).filter(Boolean);
    incoming = incoming.filter(file => file.type.startsWith('image/'));
    if (!incoming.length) return;
    // Leave HTML tables (e.g. Excel clipboard which also includes a bitmap image) to the rich-text editor.
    if (/<table[\s>]/i.test(clip.getData('text/html'))) return;
    if (!clip.getData('text/plain').trim()) {
      event.preventDefault();
      event.stopPropagation();
    }
    const accepted = incoming.filter(file => imageTypes.has(file.type) && file.size > 0).map(file => {
      const name = 'captura-' + Date.now() + '-' + (++nextCapture) + '.' + imageTypes.get(file.type);
      return new File([file], name, {type: file.type});
    });
    if (accepted.length) append(accepted);
    if (!accepted.length) feedback.textContent = 'Pega una captura PNG, JPG, WebP o GIF, o usa Adjuntar archivos.';
  }, true);
  saved?.addEventListener('change', () => {
    feedback.textContent = limits(pending, 5 * 1024 * 1024);
  });
  form.addEventListener('submit', event => {
    const isDraft = event.submitter?.value === 'draft';
    const maximum = form.dataset.replyEmail === 'true' && !isDraft ? 2800000 : 5 * 1024 * 1024;
    const error = limits(pending, maximum);
    if (error) {
      event.preventDefault();
      event.stopImmediatePropagation();
      feedback.textContent = error;
      feedback.focus();
    }
  }, true);
})();
