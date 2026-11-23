(() => {
  'use strict';
const menu = document.querySelector('.layout > nav');
if (menu) {
  const tip = document.createElement('span');
  tip.className = 'menu-tooltip';
  tip.hidden = true;
  tip.setAttribute('aria-hidden','true');
  document.body.append(tip);
  const hide = () => { tip.hidden = true; };
  for (const link of menu.querySelectorAll('[title][aria-label]')) {
    function show() {
      tip.textContent = link.getAttribute('aria-label');
      tip.hidden = false;
      const rect = link.getBoundingClientRect();
      const left = rect.right + 8;
      tip.style.left = Math.max(4, Math.min(left, innerWidth - tip.offsetWidth - 4)) + 'px';
      tip.style.top = Math.max(4, Math.min(rect.top, innerHeight - tip.offsetHeight - 4)) + 'px';
    }
    link.addEventListener('pointerenter', show);
    link.addEventListener('focus', show);
    link.addEventListener('pointerleave', hide);
    link.addEventListener('blur', hide);
  }
  window.addEventListener('scroll', hide, true);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
}

})();
