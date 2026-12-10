(() => {
  'use strict';
  const root = document.querySelector('.sdp-tpl-page');
  if (!root) return;
  const csrf = root.dataset.csrf || '';
  const uploadUrl = root.dataset.uploadUrl || '/plantillas/imagen';
  const tags = new Set('p div br b strong i em u s strike span ul ol li table thead tbody tfoot tr td th blockquote h1 h2 h3 h4 sub sup img'.split(' '));
  const drop = new Set('script style iframe object embed svg math template head title noscript textarea select button audio video'.split(' '));
  const palette = {"white":"#ffffff","black":"#111827","gray":"#d1d5db","dark":"#4b5563","blue":"#dbeafe","navy":"#1e3a8a","green":"#dcfce7","yellow":"#fef3c7","red":"#fee2e2","pink":"#fce7f3","purple":"#ede9fe","orange":"#ffedd5"};
  const rules = new Set([...Object.keys(palette).flatMap(k => ['rr-bg-' + k, 'rr-fg-' + k]), ...['left', 'center', 'right', 'justify'].map(k => 'rr-align-' + k), 'rr-bold', 'rr-italic', 'rr-under']);
  const imgSrcRe = /^\/plantillas\/imagen\/([1-9]\d{0,9})$/;
  let activeEditor = null;

  function color(raw) {
    raw = String(raw || '').trim().toLowerCase();
    const names = {white:'#ffffff',black:'#000000',gray:'#808080',grey:'#808080',red:'#ff0000',blue:'#0000ff',green:'#008000',yellow:'#ffff00'};
    raw = names[raw] || raw;
    if (/^#[0-9a-f]{3}$/.test(raw)) raw = '#' + [...raw.slice(1)].map(x => x + x).join('');
    let rgb = /^#[0-9a-f]{6}$/.test(raw) ? [1, 3, 5].map(i => parseInt(raw.slice(i, i + 2), 16)) : null;
    if (!rgb) {
      const m = raw.match(/^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$/);
      if (m) rgb = m.slice(1).map(Number);
    }
    if (!rgb || rgb.some(x => x > 255)) return null;
    const distance = v => [1, 3, 5].reduce((n, i, j) => n + (rgb[j] - parseInt(v.slice(i, i + 2), 16)) ** 2, 0);
    return Object.keys(palette).sort((a, b) => distance(palette[a]) - distance(palette[b]))[0];
  }

  function safeFragment(html) {
    const template = document.createElement('template');
    template.innerHTML = html;
    const fragment = document.createDocumentFragment();
    let count = 0;
    function copy(src, dest, depth) {
      if (++count > 3000 || depth > 48) return;
      if (src.nodeType === 3) { dest.append(document.createTextNode(src.data)); return; }
      if (src.nodeType !== 1) return;
      const tag = src.localName.toLowerCase();
      if (drop.has(tag)) return;
      if (tag === 'img') {
        const rawSrc = (src.getAttribute('src') || '').trim();
        let pathOnly = rawSrc;
        try { pathOnly = new URL(rawSrc, location.origin).pathname; } catch {}
        const m = pathOnly.match(imgSrcRe);
        if (!m) return;
        const img = document.createElement('img');
        img.src = pathOnly;
        img.dataset.tplImg = m[1];
        img.alt = (src.getAttribute('alt') || 'Firma').slice(0, 120);
        img.className = 'rr-inline-img';
        dest.append(img);
        return;
      }
      let target = dest;
      if (tags.has(tag)) {
        target = document.createElement(tag);
        dest.append(target);
        const classes = new Set([...src.classList].filter(x => rules.has(x)));
        const css = src.style;
        for (const [prop, pre] of [['backgroundColor', 'rr-bg-'], ['color', 'rr-fg-']]) {
          const tone = color(css[prop]);
          if (tone) classes.add(pre + tone);
        }
        const align = css.textAlign || src.getAttribute('align');
        if (['left', 'center', 'right', 'justify'].includes(align)) classes.add('rr-align-' + align);
        if (/^(bold|bolder|[6-9]00)$/.test(css.fontWeight)) classes.add('rr-bold');
        if (css.fontStyle === 'italic') classes.add('rr-italic');
        if (css.textDecoration.includes('underline')) classes.add('rr-under');
        if (classes.size) target.className = [...classes].join(' ');
      }
      for (const child of src.childNodes) copy(child, target, depth + 1);
    }
    for (const child of template.content.childNodes) copy(child, fragment, 0);
    return fragment;
  }

  function plainText(el) {
    const blocks = new Set('p div blockquote h1 h2 h3 h4 ul ol li table thead tbody tfoot tr'.split(' '));
    let text = '';
    function walk(node) {
      if (node.nodeType === 3) { text += node.data; return; }
      const tag = node.localName;
      if (tag === 'br' || blocks.has(tag)) text += '\n';
      for (const child of node.childNodes) walk(child);
      if (tag === 'th' || tag === 'td') text += '\t';
      else if (blocks.has(tag)) text += '\n';
    }
    walk(el);
    return text.split('\n').map(l => l.trim()).join('\n').replace(/\n{3,}/g, '\n\n').trim();
  }

  function insertNodeAtCursor(editor, node) {
    editor.focus();
    const sel = getSelection();
    if (sel?.rangeCount && editor.contains(sel.anchorNode)) {
      const range = sel.getRangeAt(0);
      range.deleteContents();
      range.insertNode(node);
      range.setStartAfter(node);
      range.collapse(true);
      sel.removeAllRanges();
      sel.addRange(range);
    } else {
      editor.append(node);
    }
  }

  function createImageNode(id, url, alt) {
    const img = document.createElement('img');
    img.src = url;
    img.dataset.tplImg = String(id);
    img.alt = (alt || 'Firma').slice(0, 120);
    img.className = 'rr-inline-img';
    return img;
  }

  async function uploadImage(file, editor, statusEl, syncFn) {
    if (!file || !file.type.startsWith('image/')) {
      statusEl.textContent = 'Selecciona o pega una imagen PNG, JPG, GIF o WebP.';
      return;
    }
    if (file.size > 1500000) {
      statusEl.textContent = 'La imagen supera 1.5 MB.';
      return;
    }
    statusEl.textContent = 'Subiendo imagen de firma…';
    const fd = new FormData();
    fd.append('csrf', csrf);
    fd.append('files', file, file.name || 'firma.png');
    try {
      const res = await fetch(uploadUrl, {
        method: 'POST',
        body: fd,
        headers: { Accept: 'application/json' },
        credentials: 'same-origin'
      });
      const raw = await res.text();
      let data = null;
      try { data = JSON.parse(raw); } catch {}
      if (!res.ok || !data?.ok) {
        throw new Error(data?.error || 'No se pudo subir la imagen.');
      }
      const img = createImageNode(data.id, data.url, data.filename);
      insertNodeAtCursor(editor, img);
      syncFn();
      statusEl.textContent = 'Imagen de firma insertada. Pulsa Guardar para conservar los cambios.';
    } catch (err) {
      statusEl.textContent = err.message || 'Error al subir la imagen.';
    }
  }

  document.querySelectorAll('[data-tpl-form]').forEach(form => {
    const editor = form.querySelector('[data-tpl-editor]');
    const bodyField = form.querySelector('textarea[name=body]');
    const htmlField = form.querySelector('input[name=body_html]');
    const fileInput = form.querySelector('[data-tpl-file]');
    const statusEl = form.querySelector('[data-tpl-status]');
    if (!editor || !bodyField || !htmlField) return;

    if (htmlField.value) editor.append(safeFragment(htmlField.value));
    else if (bodyField.value) editor.append(document.createTextNode(bodyField.value));

    function sync() {
      const temp = document.createElement('div');
      temp.append(safeFragment(editor.innerHTML));
      const html = temp.innerHTML;
      const text = plainText(temp);
      const hasImg = !!temp.querySelector('img[src]');
      if (text.length > 4000 || new TextEncoder().encode(html).length > 24000) {
        statusEl.textContent = 'La plantilla admite hasta 4,000 caracteres y 24 KB de formato.';
        return false;
      }
      bodyField.value = text;
      htmlField.value = (text || hasImg) ? html : '';
      return true;
    }
    sync();

    editor.addEventListener('focus', () => { activeEditor = { editor, sync, statusEl }; });
    editor.addEventListener('input', sync);
    editor.addEventListener('paste', async e => {
      const clip = e.clipboardData;
      if (!clip) return;
      const imgFiles = [...(clip.files || []), ...[...(clip.items || [])].filter(i => i.kind === 'file').map(i => i.getAsFile()).filter(Boolean)]
        .filter(f => f && f.type.startsWith('image/'));
      if (imgFiles.length && !/<table[\s>]/i.test(clip.getData('text/html') || '')) {
        e.preventDefault();
        await uploadImage(imgFiles[0], editor, statusEl, sync);
        return;
      }
      const html = clip.getData('text/html');
      if (!html) return;
      e.preventDefault();
      insertNodeAtCursor(editor, safeFragment(html));
      sync();
    });

    form.querySelectorAll('[data-tpl-cmd]').forEach(btn => {
      btn.addEventListener('mousedown', e => e.preventDefault());
      btn.addEventListener('click', () => {
        editor.focus();
        document.execCommand(btn.dataset.tplCmd, false, null);
        sync();
      });
    });

    fileInput?.addEventListener('change', async () => {
      if (fileInput.files?.[0]) {
        await uploadImage(fileInput.files[0], editor, statusEl, sync);
        fileInput.value = '';
      }
    });

    form.addEventListener('submit', e => {
      if (e.submitter?.value === 'delete') return;
      if (!sync()) {
        e.preventDefault();
        editor.focus();
        return;
      }
      if (!bodyField.value.trim() && !htmlField.value.trim()) {
        e.preventDefault();
        statusEl.textContent = 'Escribe el texto de la plantilla o inserta una imagen de firma.';
        editor.focus();
      }
    });
  });

  document.querySelectorAll('[data-insert-saved-img]').forEach(btn => {
    btn.addEventListener('click', () => {
      const target = activeEditor || (() => {
        const firstForm = document.querySelector('.sdp-tpl-new');
        const ed = firstForm?.querySelector('[data-tpl-editor]');
        const st = firstForm?.querySelector('[data-tpl-status]');
        const bField = firstForm?.querySelector('textarea[name=body]');
        const hField = firstForm?.querySelector('input[name=body_html]');
        if (!ed) return null;
        return {
          editor: ed,
          statusEl: st,
          sync: () => {
            const tmp = document.createElement('div');
            tmp.append(safeFragment(ed.innerHTML));
            bField.value = plainText(tmp);
            hField.value = (bField.value || tmp.querySelector('img[src]')) ? tmp.innerHTML : '';
          },
        };
      })();
      if (!target) return;
      const id = btn.dataset.insertSavedImg;
      const img = createImageNode(id, '/plantillas/imagen/' + id, btn.dataset.imgAlt || 'Firma');
      insertNodeAtCursor(target.editor, img);
      target.sync();
      target.statusEl.textContent = 'Firma insertada. Pulsa Guardar para aplicar los cambios.';
    });
  });
})();
