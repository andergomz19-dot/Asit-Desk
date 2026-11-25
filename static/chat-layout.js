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
    for (const card of list.querySelectorAll('[data-name]')) card.hidden = !fold(card.dataset.name+' '+(card.dataset.department||'')).includes(query);
    for (const group of list.querySelectorAll('[data-chat-department-group]')) group.hidden = !group.querySelector('[data-name]:not([hidden])');
    list.querySelector('[data-no-match]').hidden = !query || !!list.querySelector('[data-name]:not([hidden])');
  }
});

// Fixed-position tooltip avoids clipping inside the chat's single-scroll containers.
let chatTip=null,chatTipTarget=null;
function hideChatTip(){chatTip?.remove();chatTip=null;chatTipTarget=null;}
function showChatTip(target){
  if(!target?.isConnected||!target.dataset.chatTip)return;
  hideChatTip();
  chatTipTarget=target;
  chatTip=document.createElement('span');
  chatTip.className='chat-tooltip-bubble';
  chatTip.setAttribute('aria-hidden','true');
  chatTip.textContent=target.dataset.chatTip;
  document.body.append(chatTip);
  const r=target.getBoundingClientRect(),b=chatTip.getBoundingClientRect();
  chatTip.style.left=Math.max(8,Math.min(innerWidth-b.width-8,r.left+(r.width-b.width)/2))+'px';
  chatTip.style.top=(r.top>b.height+10?r.top-b.height-8:Math.min(innerHeight-b.height-8,r.bottom+8))+'px';
}
document.addEventListener('pointerover',e=>{if(e.pointerType==='touch')return;const t=e.target.closest('[data-chat-tip]');if(t&&t!==chatTipTarget)showChatTip(t);});
document.addEventListener('pointerout',e=>{if(chatTipTarget&&!chatTipTarget.contains(e.relatedTarget))hideChatTip();});
document.addEventListener('focusin',e=>{const t=e.target.closest('[data-chat-tip]');if(t&&e.target.matches(':focus-visible'))showChatTip(t);});
document.addEventListener('focusout',e=>{if(chatTipTarget&&!chatTipTarget.contains(e.relatedTarget))hideChatTip();});
document.addEventListener('pointerdown',hideChatTip);
window.addEventListener('resize',hideChatTip);
document.addEventListener('scroll',hideChatTip,true);
