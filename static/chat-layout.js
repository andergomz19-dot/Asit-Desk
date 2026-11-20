function scrollChatToEnd(stream) {
  stream.scrollTo({top:stream.scrollHeight, behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
}
function initializeChat(container) {
  const stream = container.querySelector('.chat-messages-stream');
  if (stream) requestAnimationFrame(() => scrollChatToEnd(stream));
  if (container !== document) bindIcons(container);
}
document.addEventListener('DOMContentLoaded', () => initializeChat(document));
document.addEventListener('input', event => {
  const field = event.target;
  if (field.matches('.chat-composer-bar textarea')) {
    field.style.height = 'auto';
    field.style.height = Math.min(field.scrollHeight, parseFloat(getComputedStyle(field).lineHeight) * 3) + 'px';
  }
  if (field.matches('[data-chat-search]')) {
    const list = field.closest('.chat-view-contacts');
    const fold = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
    const query = fold(field.value);
    for (const card of list.querySelectorAll('[data-name]')) card.hidden = !fold(card.dataset.name).includes(query);
    list.querySelector('[data-no-match]').hidden = !query || !!list.querySelector('[data-name]:not([hidden])');
  }
});
