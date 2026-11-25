(() => {
'use strict';
for(const opener of document.querySelectorAll('[data-workspace-filter-open]')){
 const dialog=document.getElementById(opener.dataset.workspaceFilterOpen);
 if(!dialog)continue;
 const fields=[...dialog.querySelectorAll('select,input:not([type=hidden])')].filter(e=>!e.disabled);
 let snapshot=[],accepted=false;
 function count(){const n=fields.filter(e=>e.value!=='').length,b=opener.querySelector('[data-workspace-filter-count]');b.hidden=!n;b.textContent=n?String(n):'';opener.setAttribute('aria-label',n?'Filtros: '+n+' activos':'Filtros');}
 // The existing filter listeners remain intact; changes are applied only when confirmed.
 for(const field of fields)field.addEventListener('change',e=>{if(dialog.open)e.stopImmediatePropagation();},true);
 opener.addEventListener('click',()=>{snapshot=fields.map(e=>e.value);accepted=false;dialog.showModal();});
 dialog.querySelectorAll('[data-workspace-filter-cancel]').forEach(b=>b.addEventListener('click',()=>dialog.close()));
 dialog.querySelector('[data-workspace-filter-reset]').addEventListener('click',()=>fields.forEach(e=>e.value=''));
 dialog.querySelector('[data-workspace-filter-apply]').addEventListener('click',()=>{accepted=true;dialog.close();});
 dialog.addEventListener('close',()=>{if(!accepted)fields.forEach((e,i)=>e.value=snapshot[i]);else fields.forEach((e,i)=>{if(e.value!==snapshot[i])e.dispatchEvent(new Event('change',{bubbles:true}));});count();opener.focus();});
 count();
}
const form=document.querySelector('[data-menu-preferences]');
if(!form)return;
const list=form.querySelector('[data-menu-list]'),status=form.querySelector('[data-menu-status]');
const rows=()=>[...list.querySelectorAll('[data-menu-option]')];
function sync(){
 const items=rows();form.elements.menu_order.value=JSON.stringify(items.filter(e=>e.querySelector('input').checked).map(e=>e.dataset.menuOption));
 items.forEach((row,i)=>{row.querySelector('[data-menu-up]').disabled=i===0;row.querySelector('[data-menu-down]').disabled=i===items.length-1;});
}
list.addEventListener('change',sync);
list.addEventListener('click',e=>{
 const button=e.target.closest('[data-menu-up],[data-menu-down]');if(!button)return;
 const row=button.closest('li'),up=button.hasAttribute('data-menu-up'),other=up?row.previousElementSibling:row.nextElementSibling;
 if(other){if(up)list.insertBefore(row,other);else list.insertBefore(other,row);sync();status.textContent=row.querySelector('label').textContent.trim()+' · posición '+(rows().indexOf(row)+1);(button.disabled?row.querySelector(up?'[data-menu-down]':'[data-menu-up]'):button).focus();}
});
let dragged=null;
list.addEventListener('dragstart',e=>{dragged=e.target.closest('[data-menu-option]');if(dragged)e.dataTransfer.setData('text/plain',dragged.dataset.menuOption);});
list.addEventListener('dragover',e=>{if(dragged)e.preventDefault();});
list.addEventListener('drop',e=>{const target=e.target.closest('[data-menu-option]');if(!dragged||!target||target===dragged)return;e.preventDefault();const rect=target.getBoundingClientRect();list.insertBefore(dragged,e.clientY<rect.top+rect.height/2?target:target.nextElementSibling);sync();status.textContent='Orden actualizado';dragged=null;});
list.addEventListener('dragend',()=>{dragged=null;});
form.addEventListener('submit',sync);sync();
})();
