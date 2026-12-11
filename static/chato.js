(()=>{'use strict';
const root=document.querySelector('#chato-assistant');if(!root)return;
const $=s=>root.querySelector(s),panel=$('#chato-panel'),launch=$('#chato-launch'),close=$('#chato-close'),form=$('#chato-form'),question=$('#chato-question'),module=$('#chato-module'),intent=$('#chato-intent'),log=$('#chato-log'),send=$('#chato-send'),clear=$('#chato-clear'),copy=$('#chato-copy'),feedback=$('#chato-feedback'),status=$('#chato-mode-status');
let cfg;try{cfg=JSON.parse(root.dataset.context);}catch(e){return;}
const welcome=log.firstElementChild.cloneNode(true),history=[],links=new Map(cfg.modules.map(m=>[m.url,m.label]));let busy=false,lastAnswer='',controller=null;
function open(value){panel.hidden=!value;launch.setAttribute('aria-expanded',String(value));if(value)question.focus();else launch.focus();}
launch.addEventListener('click',()=>open(panel.hidden));close.addEventListener('click',()=>open(false));
root.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){e.stopPropagation();open(false);}});
function el(tag,text,cls){const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n;}
function message(who,text,cls){const n=el('article','','chato-message '+cls);n.append(el('strong',who),el('p',text));log.append(n);log.scrollTop=log.scrollHeight;return n;}
function reset(){history.length=0;lastAnswer='';log.replaceChildren(welcome.cloneNode(true));copy.hidden=true;feedback.textContent='';question.value='';question.focus();}
clear.addEventListener('click',()=>{if(!busy)reset();});
module.addEventListener('change',()=>{history.length=0;});
root.querySelectorAll('[data-chato-question]').forEach(b=>b.addEventListener('click',()=>{if(busy)return;intent.value=b.dataset.chatoIntent;question.value=b.dataset.chatoQuestion;question.focus();}));
copy.addEventListener('click',async()=>{if(!lastAnswer)return;try{await navigator.clipboard.writeText(lastAnswer);feedback.textContent='Respuesta copiada.';}catch(e){feedback.textContent='Selecciona el texto de la respuesta para copiarlo.';}});
form.addEventListener('submit',async e=>{
 e.preventDefault();const text=question.value.trim();if(busy||text.length<3)return;
 busy=true;send.disabled=true;clear.disabled=true;module.disabled=true;intent.disabled=true;question.disabled=true;feedback.textContent='Chato está consultando…';controller=new AbortController();
 try{
  const r=await fetch('/api/ayuda',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':root.dataset.csrf,'Accept':'application/json'},body:JSON.stringify({question:text,module:module.value,intent:intent.value,history:history.slice(-2)}),signal:controller.signal});
  const result=await r.json().catch(()=>({error:'La sesión puede haber vencido. Vuelve a iniciar sesión.'}));
  if(!r.ok)throw new Error(result.error||'No se pudo realizar la consulta.');
  message('Tú',text,'chato-user');history.push(text);if(history.length>2)history.shift();
  lastAnswer=String(result.answer||'No se encontró respuesta.');
  const article=message('Chato',lastAnswer,'chato-answer');article.append(el('small',result.mode==='ia'?'Respuesta de IA · verifica las instrucciones':'Guía interna · respuesta sin IA generativa'));
  if(Array.isArray(result.sources)&&result.sources.length){const source=el('div','','chato-links');for(const s of result.sources){if(typeof s.id!=='string'||!/^[a-z][a-z0-9-]*$/.test(s.id)||typeof s.title!=='string')continue;const a=el('a',s.title);a.href='/ayuda#help-'+s.id;source.append(a);}article.append(source);}
  if(Array.isArray(result.links)){const nav=el('div','','chato-links');for(const m of result.links){if(!links.has(m.url))continue;const a=el('a','Abrir '+links.get(m.url));a.href=m.url;nav.append(a);}article.append(nav);}
  status.textContent=result.mode==='ia'?'IA disponible':'Guía interna · sin IA generativa';question.value='';copy.hidden=false;feedback.textContent='';log.scrollTop=log.scrollHeight;
 }catch(err){if(err.name!=='AbortError')feedback.textContent=err.message||'No se pudo conectar con Chato.';}
 finally{busy=false;controller=null;send.disabled=false;clear.disabled=false;module.disabled=false;intent.disabled=false;question.disabled=false;if(!panel.hidden)question.focus();}
});
window.addEventListener('pagehide',()=>{controller?.abort();history.length=0;lastAnswer='';});
})();
