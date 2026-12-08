(() => {
'use strict';
const $=s=>document.querySelector(s);
const original=$('#iw-original-dialog'), source=$('#iw-original-content');
$('#iw-extra-open')?.addEventListener('click',()=>$('#iw-extra-dialog')?.showModal());
$('#iw-original-open')?.addEventListener('click',()=>{if(!original||!source)return;$('#iw-original-full').replaceChildren(...Array.from(source.childNodes,n=>n.cloneNode(true)));original.showModal();});
document.querySelectorAll('dialog.iw-dialog [data-iw-close]').forEach(b=>b.addEventListener('click',()=>b.closest('dialog').close()));
const form=$('#issue-follow-form'),dialog=$('#iw-preview');
if(!form||!dialog)return;
const send=form.querySelector('button[value=send]'),confirm=$('#iw-preview-confirm');
let approved=false;
function line(dl,label,value){if(!value)return;const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=value;dl.append(dt,dd);}
function parseArray(raw){try{return JSON.parse(raw||'[]');}catch{return [];}}
function populate(){
 const data=new FormData(form),value=k=>String(data.get(k)||''),mail=form.dataset.replyEmail==='true'&&value('mode')!=='internal';
 const meta=$('#iw-preview-meta');meta.replaceChildren();
 $('#iw-preview-channel').textContent=mail?'Notificación por correo al solicitante':'Registro de seguimiento en el portal';
 line(meta,'Para',mail?form.dataset.recipient:'Portal ASIT DESK');
 const copies=[...new Set([...parseArray(form.dataset.currentFollowers),...value('cc_email').split(',').map(v=>v.trim()).filter(Boolean)])];
 if(mail&&copies.length)line(meta,'Copias y seguidores',copies.join(', '));
 if(mail&&value('cc_email'))line(meta,'Seguimiento de nuevas copias',value('cc_follow')==='0'?'Solo esta respuesta':'Mantener en seguimiento');
 const next=value('state')||form.dataset.currentState,display=next==='reasignar'?'Reasignada':next;
 line(meta,'Estado',display);
 if(next==='reasignar')line(meta,'Área de destino',value('reassignment_area'));
 for(const [k,label] of [['closure_client','Cliente'],['closure_resolver','Persona que resolvió'],['closure_area','Área encargada'],['closure_classification','Clasificación'],['closure_solution','Tipo de solución']]){
  const el=form.elements.namedItem(k);
  if(el&&!el.closest('[hidden]')&&el.value)line(meta,label,el.selectedOptions[0]?.textContent||el.value);
 }
 $('#iw-preview-subject').textContent='ASIT DESK · Actualización de solicitud '+form.dataset.folio;
 $('#iw-preview-status').textContent='Asunto: '+form.dataset.subject+'\n'+(next!==form.dataset.currentState?'Estado anterior: '+form.dataset.currentState+'\nNuevo estado: '+display:'Estado actual: '+display);
 const body=$('#iw-preview-body');body.replaceChildren();
 if(value('body_html')&&form.asitPreviewFragment)body.append(form.asitPreviewFragment());else body.textContent=value('body')||'Sin texto adicional; se registrarán los cambios seleccionados.';
 $('#iw-preview-signature').textContent=mail?'Saludos,\nMesa de servicio ASIT DESK':'';
 const names=[...(value('use_files')==='yes'?parseArray(form.dataset.savedFiles):[]),...data.getAll('files').filter(f=>f instanceof File&&f.name).map(f=>f.name)];
 const files=$('#iw-preview-files');files.hidden=!names.length;const list=files.querySelector('ul');list.replaceChildren();for(const name of names){const li=document.createElement('li');li.textContent=name;list.append(li);}
}
form.addEventListener('submit',event=>{
 if(event.submitter?.value==='draft')return;
 if(approved){approved=false;return;}
 event.preventDefault();event.stopImmediatePropagation();
 if(!form.reportValidity())return;
 populate();if(!dialog.open)dialog.showModal();
},true);
confirm.addEventListener('click',()=>{
 if(!dialog.open||send.disabled)return;
 dialog.close();approved=true;
 try{form.requestSubmit(send);}finally{approved=false;}
});
})();
