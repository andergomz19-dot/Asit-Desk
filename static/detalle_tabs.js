(() => {
  'use strict';
  const container = document.querySelector('[data-sdp-tabs]');
  if (!container) return;
  const tablist = container.querySelector('[focusgroup~="tablist"]');
  if (!tablist) return;
  const tabs = [...tablist.querySelectorAll('button[data-sdp-tab]')];
  const panels = [...container.querySelectorAll('[role="tabpanel"][data-sdp-panel]')];

  if (!Object.hasOwn(HTMLElement.prototype, 'focusGroup')) {
    tablist.setAttribute('role', 'tablist');
    tabs.forEach(t => t.setAttribute('role', 'tab'));
  }

  function selectTab(targetTab, focusTab = false) {
    const key = targetTab.dataset.sdpTab;
    for (const tab of tabs) {
      const isSelected = tab === targetTab;
      tab.setAttribute('aria-selected', isSelected ? 'true' : 'false');
      tab.toggleAttribute('focusgroupstart', isSelected);
      if (!Object.hasOwn(HTMLElement.prototype, 'focusGroup')) {
        tab.tabIndex = isSelected ? 0 : -1;
      }
    }
    for (const panel of panels) {
      const match = panel.dataset.sdpPanel === key;
      if (match) {
        panel.removeAttribute('hidden');
      } else {
        panel.hidden = 'until-found';
      }
    }
    targetTab.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (focusTab) targetTab.focus();
  }

  tabs.forEach(tab => {
    tab.addEventListener('click', () => selectTab(tab));
  });

  tablist.addEventListener('keydown', e => {
    const idx = tabs.indexOf(document.activeElement);
    if (idx < 0) return;
    let next = -1;
    if (e.key === 'ArrowRight') next = (idx + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') next = (idx - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = tabs.length - 1;
    if (next >= 0) {
      e.preventDefault();
      selectTab(tabs[next], true);
    }
  });

  panels.forEach(panel => {
    panel.addEventListener('beforematch', () => {
      const tab = tabs.find(t => t.dataset.sdpTab === panel.dataset.sdpPanel);
      if (tab) selectTab(tab);
    });
  });

  const replyBtn = document.querySelector('[data-sdp-reply-focus]');
  if (replyBtn) {
    replyBtn.addEventListener('click', () => {
      const convTab = tabs.find(t => t.dataset.sdpTab === 'conversaciones');
      if (convTab) selectTab(convTab);
      const box = document.querySelector('#issue-follow-form textarea[name="body"]');
      const form = document.querySelector('#issue-follow-form');
      if (form) form.scrollIntoView({ behavior: 'smooth', block: 'center' });
      if (box && !box.disabled) setTimeout(() => box.focus({ preventScroll: true }), 180);
    });
  }
})();
