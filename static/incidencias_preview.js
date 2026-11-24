(() => {
'use strict';
const root=document.querySelector('#triage');if(!root)return;
const $=q=>root.querySelector(q),table=$('.triage-scroll'),controls=$('#triage-controls'),toggle=$('#triage-filter-toggle'),panel=$('#triage-preview'),chooser=$('#chooser');
const mobile=matchMedia('(max-width:700px)');let collapsed=mobile.matches;
function syncFilters(){controls.dataset.collapsed=String(collapsed);toggle.setAttribute('aria-expanded',String(!collapsed));toggle.textContent=collapsed?'Mostrar filtros':'Ocultar filtros';fit();}
toggle.addEventListener('click',()=>{collapsed=!collapsed;syncFilters();});
mobile.addEventListener('change',e=>{collapsed=e.matches;syncFilters();});
function fit(){
 if(mobile.matches){table.style.removeProperty('max-height');return;}
 const top=table.getBoundingClientRect().top+scrollY;
 table.style.maxHeight=Math.max(240,innerHeight-top-12)+'px';
}
const observer=new ResizeObserver(fit);observer.observe(controls);observer.observe($('.triage-bar'));observer.observe(document.querySelector('.triage-heading'));window.addEventListener('resize',fit);
syncFilters();
 // Escape from the scroll container so the preview is not clipped.
 document.body.append(panel);
 const closeButton=panel.querySelector('#triage-preview-close'),body=panel.querySelector('.triage-preview-body'),text=panel.querySelector('#triage-preview-text');
 let current=null,anchor=null,pinned=false,showTimer,hideTimer;
 function hide(restore=false){
 clearTimeout(showTimer);clearTimeout(hideTimer);
 const old=current?.querySelector('.triage-preview-trigger');
 if(old)old.setAttribute('aria-expanded','false');
 panel.hidden=true;current=null;anchor=null;pinned=false;
 if(restore&&old&&!old.closest('tr').hidden)old.focus({preventScroll:true});
 }
 function position(){
 if(panel.hidden||!anchor)return;
 const r=anchor.getBoundingClientRect(),w=panel.offsetWidth,h=panel.offsetHeight;
 const left=Math.max(8,Math.min(innerWidth-w-8,r.left));
 const top=r.bottom+h+8<=innerHeight?r.bottom+6:Math.max(8,r.top-h-6);
 panel.style.left=left+'px';panel.style.top=Math.max(8,Math.min(innerHeight-h-8,top))+'px';
 }
 function open(row,origin,pin=false){
 if(chooser.open||row.hidden)return;
 clearTimeout(showTimer);clearTimeout(hideTimer);
 if(current&&current!==row)current.querySelector('.triage-preview-trigger')?.setAttribute('aria-expanded','false');
 current=row;anchor=origin||row.querySelector('.triage-subject');pinned=pin;
 panel.querySelector('#triage-preview-folio').textContent=row.dataset.ticket;
 panel.querySelector('#triage-preview-title').textContent=row.dataset.asunto;
 text.textContent=row.querySelector('.triage-description')?.content.textContent.trim()||'Sin descripción registrada.';
 row.querySelector('.triage-preview-trigger')?.setAttribute('aria-expanded','true');
 panel.hidden=false;body.scrollTop=0;position();
 }
 function later(){clearTimeout(showTimer);clearTimeout(hideTimer);if(!pinned)hideTimer=setTimeout(()=>hide(),180);}
 table.addEventListener('pointerover',e=>{
 if(e.pointerType!=='mouse'||pinned||chooser.open)return;
 const row=e.target.closest('tr[data-id]');if(!row)return;
 clearTimeout(hideTimer);if(row===current||row.contains(e.relatedTarget))return;
 clearTimeout(showTimer);showTimer=setTimeout(()=>open(row,e.target.closest('td')||row),350);
 });
 table.addEventListener('pointerout',e=>{
 const row=e.target.closest('tr[data-id]');if(!row||row.contains(e.relatedTarget))return;
 later();
 });
 panel.addEventListener('pointerenter',()=>clearTimeout(hideTimer));panel.addEventListener('pointerleave',later);
 table.addEventListener('click',e=>{
 const trigger=e.target.closest('.triage-preview-trigger');
 if(trigger){e.preventDefault();const row=trigger.closest('tr');if(current===row&&pinned)hide(true);else{open(row,trigger,true);closeButton.focus({preventScroll:true});}return;}
 hide();
 });
 closeButton.addEventListener('click',()=>hide(true));
 document.addEventListener('pointerdown',e=>{if(!panel.hidden&&!panel.contains(e.target)&&!e.target.closest('.triage-preview-trigger'))hide();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){e.preventDefault();hide(pinned);}});
 document.addEventListener('scroll',e=>{if(!panel.contains(e.target))hide();},true);
 window.addEventListener('resize',()=>hide());
 root.addEventListener('triage:filtered',()=>hide());
})();
