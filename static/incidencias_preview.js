(() => {
  'use strict';
  const root = document.querySelector('#triage');
  const card = document.querySelector('#triage-preview');
  if (!root || !card) return;
  const folioEl = document.querySelector('#triage-preview-folio');
  const titleEl = document.querySelector('#triage-preview-title');
  const textEl = document.querySelector('#triage-preview-text');
  const supportsPopover = typeof card.showPopover === 'function';
  let activeSubject = null;
  let hideTimer = null;
  let dismissedSubject = null;

  function place(subject) {
    const r = subject.getBoundingClientRect();
    const w = Math.min(390, window.innerWidth - 20);
    const left = Math.max(10, Math.min(r.left, window.innerWidth - w - 10));
    card.style.left = left + 'px';
    card.style.top = (r.bottom + 6) + 'px';
    const ch = card.offsetHeight || 160;
    if (r.bottom + 6 + ch > window.innerHeight - 10 && r.top - 6 - ch >= 10) {
      card.style.top = (r.top - 6 - ch) + 'px';
    }
  }

  function show(subject) {
    if (subject === dismissedSubject) return;
    clearTimeout(hideTimer);
    const row = subject.closest('tr[data-id]');
    if (!row) return;
    activeSubject = subject;
    card.hidden = false;
    folioEl.textContent = 'ID de solicitud de incidente: # ' + (row.dataset.ticket || row.dataset.id || '');
    titleEl.textContent = row.dataset.asunto || subject.textContent.trim();
    const tpl = row.querySelector('template.triage-description');
    const body = (tpl ? tpl.content.textContent : '').trim();
    textEl.textContent = body || 'Sin descripción registrada.';
    if (supportsPopover) {
      try { if (!card.matches(':popover-open')) card.showPopover(); } catch (_) { card.classList.add('is-open'); }
    } else {
      card.classList.add('is-open');
    }
    place(subject);
  }

  function hide(immediate) {
    clearTimeout(hideTimer);
    const doHide = () => {
      activeSubject = null;
      if (supportsPopover) {
        try { if (card.matches(':popover-open')) card.hidePopover(); } catch (_) {}
      }
      card.classList.remove('is-open');
      card.hidden = true;
    };
    if (immediate) doHide();
    else hideTimer = setTimeout(doHide, 140);
  }

  root.addEventListener('pointerenter', e => {
    const subj = e.target.closest?.('.subject');
    if (subj) show(subj);
  }, true);

  root.addEventListener('pointerleave', e => {
    const subj = e.target.closest?.('.subject');
    if (subj === dismissedSubject && document.activeElement !== subj) dismissedSubject = null;
    if (subj && subj === activeSubject) hide(false);
  }, true);

  root.addEventListener('focusin', e => {
    const subj = e.target.closest?.('.subject');
    if (subj) show(subj);
  });

  root.addEventListener('focusout', e => {
    const subj = e.target.closest?.('.subject');
    if (subj === dismissedSubject) dismissedSubject = null;
    if (subj && subj === activeSubject) hide(false);
  });

  card.addEventListener('pointerenter', () => clearTimeout(hideTimer));
  card.addEventListener('pointerleave', () => hide(false));
  root.addEventListener('triage:filtered', () => hide(true));
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && activeSubject) { dismissedSubject = activeSubject; hide(true); } }, true);
  root.querySelector('.triage-scroll')?.addEventListener('scroll', () => hide(true), { passive: true });
})();
