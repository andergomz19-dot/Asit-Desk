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
let selectedArea='',page=0;
const tones=['blue','violet','teal','amber','rose','indigo'];
const areaKey=n=>norm(n)==='atencion a clientes (cat)'?'cat':norm(n);
const canonical=n=>data.departments.find(d=>areaKey(d.name)===areaKey(n))?.name||n;
const areaNames=c=>c.areas.length?[...new Set(c.areas.map(canonical))]:['Sin área asignada'];
function configure(){
 const active=data.records.filter(x=>!x.archived),displayed=$('#cls-inactive').checked?data.records:active;
 select('#cls-area',distinct([...data.departments.map(d=>d.name),...displayed.flatMap(areaNames)]),'Todas');
 select('#cls-track',distinct(displayed.map(x=>x.subarea||'General')),'Todos');
 select('#cls-client',distinct(displayed.map(x=>x.client||'Todos los clientes')),'Todos');
 form.elements.area_id.replaceChildren(new Option('Seleccionar área…',''),...data.departments.map(d=>new Option(d.name,d.id)));
 $('#cls-tracks').replaceChildren(...distinct(active.map(x=>x.subarea)).map(x=>new Option(x,x)));
 draw();
}
function draw(){
 const q=norm($('#cls-search').value),area=$('#cls-area').value,track=$('#cls-track').value,client=$('#cls-client').value,mode=$('#cls-mode').value,show=$('#cls-inactive').checked;
 const records=data.records.filter(c=>(show||!c.archived)&&(!area||areaNames(c).includes(area))&&(!track||(c.subarea||'General')===track)&&(!client||(c.client||'Todos los clientes')===client)&&(!mode||(mode==='sla')===(c.duration>0))&&norm([c.name,c.description,c.subarea,c.client,...c.areas].join(' ')).includes(q));
 const host=$('#cls-groups');host.replaceChildren();$('#cls-back').hidden=!selectedArea;$('#cls-view-title').textContent=selectedArea||'Departamentos';
 if(!selectedArea){
  host.className='cls-department-grid';
  const names=distinct([...data.departments.map(d=>d.name),...records.flatMap(areaNames)]).filter(n=>!area||n===area);
  names.forEach((name,i)=>{const items=records.filter(c=>areaNames(c).includes(name)),b=el('button','','cls-department '+tones[i%tones.length]);b.type='button';b.append(el('span','▦','cls-dept-icon'),el('strong',name),el('b',String(items.length)),el('small','Clasificaciones · '+items.filter(c=>c.duration>0).length+' con SLA'));b.onclick=()=>{selectedArea=name;page=0;draw();};host.append(b);});$('#cls-count').textContent=names.length+' departamentos';return;
 }
 host.className='cls-detail-board';const items=records.filter(c=>areaNames(c).includes(selectedArea)).sort((a,b)=>(a.subarea||'').localeCompare(b.subarea||'','es')||a.name.localeCompare(b.name,'es'));
 $('#cls-count').textContent=items.length+' clasificaciones';
 const grid=el('div','','cls-detail-grid');host.append(grid);
 const columns=window.innerWidth<700?1:window.innerWidth<1150?2:3;
 const size=columns*Math.max(1,Math.floor((window.innerHeight-grid.getBoundingClientRect().top-65)/142));const pages=Math.max(1,Math.ceil(items.length/size));page=Math.min(Math.max(0,page),pages-1);
 for(const c of items.slice(page*size,(page+1)*size)){
  const card=el('article','','cls-record '+(c.archived?'archived':c.duration?'timed':'documental'));const meta=el('div','','cls-record-meta');meta.append(el('small',c.subarea||'General'),el('small',c.archived?'Inactiva':'Activa'));
  card.append(meta,el('strong',c.name),el('small',c.client||'Todos los clientes'));
  const bottom=el('div','','cls-record-bottom');bottom.append(el('span',c.duration?'SLA '+c.duration+' '+c.unit:'Documental',c.duration?'cls-sla-pill':'cls-doc'));
  const actions=el('div','','cls-actions'),edit=el('button','✎');edit.type='button';edit.title='Modificar';edit.setAttribute('aria-label','Modificar '+c.name);edit.onclick=()=>open(c);actions.append(edit);
  if(data.global&&!c.archived){const archive=el('button','−');archive.type='button';archive.title='Desactivar';archive.setAttribute('aria-label','Desactivar '+c.name);archive.onclick=()=>retire(c);actions.append(archive);}bottom.append(actions);card.append(bottom);grid.append(card);
 }
 if(!items.length)grid.append(el('p','No se encontraron clasificaciones.'));
 if(pages>1){const pager=el('div','','cls-pager'),prev=el('button','‹'),next=el('button','›');prev.disabled=page===0;next.disabled=page===pages-1;prev.setAttribute('aria-label','Página anterior');next.setAttribute('aria-label','Página siguiente');prev.onclick=()=>{page--;draw();};next.onclick=()=>{page++;draw();};pager.append(prev,el('span',(page+1)+' / '+pages),next);host.append(pager);}
}
$('#cls-back').onclick=()=>{selectedArea='';$('#cls-area').value='';page=0;draw();};
const filterDialog=$('#cls-filters-dialog');document.querySelector('#cls-filter').onclick=()=>filterDialog.showModal();
$('#cls-filter-close').onclick=$('#cls-filter-done').onclick=()=>filterDialog.close();
$('#cls-reset').onclick=()=>{for(const id of ['#cls-search','#cls-area','#cls-track','#cls-client','#cls-mode'])$(id).value='';$('#cls-inactive').checked=false;selectedArea='';page=0;configure();};
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(draw,100);});
for(const id of ['#cls-search','#cls-area','#cls-track','#cls-client','#cls-mode','#cls-inactive'])$(id).addEventListener(id==='#cls-search'?'input':'change',()=>{page=0;if(id==='#cls-area')selectedArea=$('#cls-area').value;if(id==='#cls-inactive')configure();else draw();});
function time(){const on=form.elements.sla.checked;$('#cls-time').hidden=!on;form.elements.duration.required=on;}
function open(c){
 form.reset();$('#cls-error').textContent='';$('#cls-editor-title').textContent=c?'Modificar clasificación':'Nueva clasificación';
 const values={code:c?.code||'',revision:c?.revision||'',area_id:c?.area_id||data.departments.find(d=>c?.areas?.includes(d.name)||(!c&&d.name===selectedArea))?.id||'',subarea:c?.subarea||'',name:c?.name||'',description:c?.description||'',project:c?.project||'',priority:c?.priority||'Media',duration:c?.duration||1,unit:c?.unit||'días',yellow_percent:c?.yellow_percent||35,minutes:c?.minutes||0};
 for(const [k,v] of Object.entries(values))form.elements[k].value=String(v);
 form.elements.sla.checked=!!c?.duration;time();dlg.showModal();
}
form.elements.sla.onchange=time;document.querySelector('#cls-new')?.addEventListener('click',()=>open(null));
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

form.addEventListener('submit',async e=>{e.preventDefault();if(busy)return;busy=true;form.querySelector('[type=submit]').disabled=true;try{await save(new FormData(form));dlg.close();}catch(e){$('#cls-error').textContent=e.message;}finally{busy=false;form.querySelector('[type=submit]').disabled=false;}});
configure();const params=new URLSearchParams(location.search);if(params.has('nueva')&&data.global)open(null);else if(params.has('editar')){const record=data.records.find(c=>c.code===params.get('editar'));if(record)open(record);}
})();
