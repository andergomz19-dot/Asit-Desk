(()=>{'use strict';
const root=document.querySelector('#help-center');if(!root)return;
const form=root.querySelector('#help-form'),question=root.querySelector('#help-question'),log=root.querySelector('#help-conversation'),send=root.querySelector('#help-send'),feedback=root.querySelector('#help-feedback'),clear=root.querySelector('#help-clear');
const initial=log.firstElementChild.cloneNode(true);
const norm=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e;};
function message(who,text,cls){const article=node('article','','help-message '+cls);article.append(node('strong',who),node('p',text));log.append(article);return article;}
function showSources(article,sources){
 if(!Array.isArray(sources)||!sources.length)return;
 const wrap=node('div','','help-sources');wrap.append(node('small','Procedimientos consultados'));
 for(const s of sources){if(typeof s.id!=='string'||typeof s.title!=='string'||!document.getElementById('help-'+s.id))continue;const a=node('a',s.title);a.href='#help-'+s.id;wrap.append(a);}
 article.append(wrap);
}
let busy=false;
form.addEventListener('submit',async e=>{
 e.preventDefault();const text=question.value.trim();if(busy||text.length<3)return;
 busy=true;send.disabled=true;clear.disabled=true;question.disabled=true;feedback.textContent='Consultando la guía…';message('Tú',text,'help-user');
 try{
  const r=await fetch('/api/ayuda',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':form.elements.csrf.value,'Accept':'application/json'},body:JSON.stringify({question:text})});
  const result=await r.json();
  if(!r.ok)throw new Error(result.error||'No fue posible realizar la consulta.');
  const label=result.mode==='ia'?'ASIT · Asistente IA':'ASIT · Guía del manual';
  const answer=message(label,String(result.answer||'No se encontró respuesta.'),'help-answer');showSources(answer,result.sources);
  question.value='';feedback.textContent=result.mode==='ia'?'Respuesta generada por IA. Verifica las instrucciones.':'Respuesta de la guía, sin generación por IA.';
 }catch(err){feedback.textContent=err.message||'No fue posible conectar. Consulta los procedimientos.';}
 finally{busy=false;send.disabled=false;clear.disabled=false;question.disabled=false;question.focus();log.scrollTop=log.scrollHeight;}
});
clear.addEventListener('click',()=>{if(!busy){log.replaceChildren(initial.cloneNode(true));feedback.textContent='';question.value='';question.focus();}});
root.querySelectorAll('[data-question]').forEach(b=>b.addEventListener('click',()=>{if(!busy){question.value=b.dataset.question;question.focus();}}));
const search=root.querySelector('#help-search'),articles=[...root.querySelectorAll('[data-help-article]')],index=[...root.querySelectorAll('#help-index a')];
search.addEventListener('input',()=>{const q=norm(search.value.trim());let count=0;for(const article of articles){article.hidden=!norm(article.dataset.helpWords).includes(q);if(!article.hidden)count++;}for(const a of index){a.hidden=!!document.querySelector(a.hash)?.hidden;}root.querySelector('#help-empty').hidden=!!count;});
root.addEventListener('click',e=>{const a=e.target.closest('a[href^="#help-"]');if(a){const target=document.getElementById(a.hash.slice(1));if(target){target.hidden=false;target.open=true;}}});
})();
