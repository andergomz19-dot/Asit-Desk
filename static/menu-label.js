(() => {
  'use strict';
  const menu = document.querySelector('.layout > nav');
  if (!menu) return;
  const tip = document.createElement('span');
  tip.className = 'menu-tooltip';
  tip.hidden = true;
  tip.setAttribute('aria-hidden','true');
  document.body.append(tip);
  let anchor = null;
  const hide = () => { tip.hidden = true; anchor = null; };
  function position() {
    if (!anchor || tip.hidden) return;
    const rect = anchor.getBoundingClientRect();
    if (rect.bottom <= 0 || rect.top >= innerHeight || rect.right <= 0 || rect.left >= innerWidth) {
      hide(); return;
    }
    const horizontal = anchor.closest('.icon-submenu') || matchMedia('(max-width:900px)').matches;
    const left = horizontal ? rect.left : rect.right + 8;
    const top = horizontal ? rect.bottom + 6 : rect.top;
    tip.style.left = Math.max(4, Math.min(left, innerWidth - tip.offsetWidth - 4)) + 'px';
    tip.style.top = Math.max(4, Math.min(top, innerHeight - tip.offsetHeight - 4)) + 'px';
  }
  for (const link of document.querySelectorAll('.module-menu [title][aria-label],.icon-submenu [title][aria-label]')) {
    function show() {
      anchor = link;
      tip.textContent = link.getAttribute('aria-label');
      tip.hidden = false;
      position();
    }
    link.addEventListener('pointerenter', show);
    link.addEventListener('focus', show);
    link.addEventListener('pointerleave', () => { if (anchor === link && document.activeElement !== link) hide(); });
    link.addEventListener('blur', () => { if (anchor === link) hide(); });
  }
  // Scrolling must not dismiss the label of a focused fixed-navigation control.
  // Recalculate its position, including during the browser's asynchronous scroll-to-focus.
  window.addEventListener('scroll', position, true);
  window.addEventListener('resize', position);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
})();
