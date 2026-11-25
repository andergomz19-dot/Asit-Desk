(() => {
'use strict';
const root=document.querySelector('#cls-page');if(!root)return;
const $=s=>root.querySelector(s),dlg=$('#cls-editor'),form=$('#cls-form'),token=$('#cls-token').value;
let data=JSON.parse($('#cls-data').textContent),busy=false;
const norm=x=>String(x??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const el=(tag,t,cls)=>{const e=document.createElement(tag);e.textContent=t??'';if(cls)e.className=cls;return e;};
function select(id,values,label){
 const e=$(id),v=e.value;e.replaceChildren(new Option(label,''),...values.map(x=>new Option(x,x)));e.value=v;if(e.selectedIndex<0)e.selectedIndex=0;
}
const distinct=values=>[...new Set(values)].filter(Boolean).sort((a,b)=>a.localeCompare(b,'es'));
function configure(){
 const active=data.records.filter(x=>!x.archived);
 const displayed=$('#cls-inactive').checked?data.records:active;
 const count=[active.length,distinct(active.flatMap(x=>x.areas)).length,active.filter(x=>x.duration>0).length,active.filter(x=>!x.areas.length).length];
 $('#cls-kpis').querySelectorAll('strong').forEach((e,i)=>e.textContent=count[i]);
 select('#cls-area',distinct(displayed.flatMap(x=>x.areas.length?x.areas:['Sin área asignada'])),'Todas');
 select('#cls-track',distinct(displayed.map(x=>x.subarea||'General')),'Todos');
 select('#cls-client',distinct(displayed.map(x=>x.client||'Todos los clientes')),'Todos');
 const dep=form.elements.area_id;dep.replaceChildren(new Option('Seleccionar área…',''),...data.departments.map(d=>new Option(d.name,d.id)));
 $('#cls-tracks').replaceChildren(...distinct(active.map(x=>x.subarea)).map(x=>new Option(x,x)));
 draw();
}
function draw(){
 const q=norm($('#cls-search').value),area=$('#cls-area').value,track=$('#cls-track').value,client=$('#cls-client').value,mode=$('#cls-mode').value,show=$('#cls-inactive').checked;
 const records=data.records.filter(c=>(show||!c.archived)&&(!area||(c.areas.length?c.areas:['Sin área asignada']).includes(area))&&(!track||(c.subarea||'General')===track)&&(!client||(c.client||'Todos los clientes')===client)&&(!mode||(mode==='sla')===(c.duration>0))&&norm([c.name,c.description,c.subarea,c.client,...c.areas].join(' ')).includes(q));
 const groups=new Map();
 for(const c of records){const a=c.areas.length?c.areas.join(' / '):'Sin área asignada';if(!groups.has(a))groups.set(a,[]);groups.get(a).push(c);}
 const host=$('#cls-groups'),previous=new Set([...host.querySelectorAll('details:not([open])')].map(e=>e.dataset.area));host.replaceChildren();
 for(const [areaName,items] of [...groups].sort((a,b)=>a[0].localeCompare(b[0],'es'))){
  const section=el('details','','cls-area');section.dataset.area=areaName;section.open=!previous.has(areaName);
  section.append(el('summary',areaName+' · '+items.length+' clasificaciones'));
  for(const tr of distinct(items.map(c=>c.subarea||'General'))){
   section.append(el('h3',tr,'cls-track'));
   for(const c of items.filter(c=>(c.subarea||'General')===tr)){
    const row=el('article','','cls-row'),desc=el('div');desc.append(el('strong',c.name),el('small',c.description||'Sin descripción'));
    const policy=el('div');policy.append(el('span',c.duration?'● SLA: '+c.duration+' '+c.unit:'Documental al cierre',c.duration?'cls-sla-pill':'cls-doc'),el('small',c.archived?'Inactiva':'Activa',c.archived?'cls-inactive':''));
    const actions=el('div','','cls-actions'),edit=el('button',c.archived?'Reactivar / editar':'Modificar'),archive=el('button','Desactivar');edit.type=archive.type='button';edit.onclick=()=>open(c);archive.onclick=()=>retire(c);archive.hidden=!!c.archived;actions.append(edit,archive);
    row.append(desc,el('small',c.client||'Todos los clientes'),policy,actions);section.append(row);
   }
  }
  host.append(section);
 }
 $('#cls-count').textContent=records.length+' clasificaciones';if(!records.length)host.append(el('p','No se encontraron clasificaciones.'));
}
for(const id of ['#cls-search','#cls-area','#cls-track','#cls-client','#cls-mode','#cls-inactive'])$(id).addEventListener(id==='#cls-search'?'input':'change',id==='#cls-inactive'?configure:draw);
function time(){const on=form.elements.sla.checked;$('#cls-time').hidden=!on;form.elements.duration.required=on;}
function open(c){
 form.reset();$('#cls-error').textContent='';$('#cls-editor-title').textContent=c?'Modificar clasificación':'Nueva clasificación';
 const values={code:c?.code||'',revision:c?.revision||'',area_id:c?.area_id||data.departments.find(d=>c?.areas?.includes(d.name))?.id||'',subarea:c?.subarea||'',name:c?.name||'',description:c?.description||'',project:c?.project||'',priority:c?.priority||'Media',duration:c?.duration||1,unit:c?.unit||'días',yellow_percent:c?.yellow_percent||35,minutes:c?.minutes||0};
 for(const [k,v] of Object.entries(values))form.elements[k].value=String(v);
 form.elements.sla.checked=!!c?.duration;time();dlg.showModal();
}
form.elements.sla.onchange=time;$('#cls-new').onclick=()=>open(null);
dlg.querySelectorAll('[data-close]').forEach(x=>x.onclick=()=>{if(!busy)dlg.close();});
dlg.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
async function save(values){
 const payload=new URLSearchParams(values);payload.set('csrf',token);
 const r=await fetch('/clasificaciones',{method:'POST',headers:{Accept:'application/json'},body:payload,cache:'no-store'});
 const result=await r.json().catch(()=>({error:'Sesión vencida o respuesta inválida.'}));
 if(!r.ok)throw new Error(result.error||'No se pudo guardar.');
 data=result;configure();$('#cls-status').textContent='Catálogo actualizado.';
}
async function retire(c){
 if(busy||!confirm('Desactivar '+c.name+'? Se conservará el historial.'))return;busy=true;
 try{await save({action:'hierarchy_archive',code:c.code,revision:c.revision,confirm:'yes'});}catch(e){$('#cls-status').textContent=e.message;}finally{busy=false;}
}
$('#cls-seed').onclick=async()=>{if(busy)return;busy=true;try{await save({action:'hierarchy_seed'});}catch(e){$('#cls-status').textContent=e.message;}finally{busy=false;}};
form.addEventListener('submit',async e=>{e.preventDefault();if(busy)return;busy=true;form.querySelector('[type=submit]').disabled=true;try{await save(new FormData(form));dlg.close();}catch(e){$('#cls-error').textContent=e.message;}finally{busy=false;form.querySelector('[type=submit]').disabled=false;}});
configure();const params=new URLSearchParams(location.search);if(params.has('nueva'))open(null);else if(params.has('editar')){const record=data.records.find(c=>c.code===params.get('editar'));if(record)open(record);}
})();
