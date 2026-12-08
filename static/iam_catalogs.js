(() => {
'use strict';
const root=document.querySelector('#iam');if(!root)return;
const $=s=>root.querySelector(s),subnav=document.querySelector('#access-subnav'),navToggle=document.querySelector('#access-nav-toggle'),navCreate=document.querySelector('#iam-nav-catalog-new'),navClient=document.querySelector('#iam-nav-client-new'),panel=$('#iam-catalog-panel');if(!panel)return;
const el=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n;};
const btn=(text,fn)=>{const b=el('button',text);b.type='button';b.onclick=fn;return b;};
const tabs={usuarios:'Directorio de usuarios',departamentos:'Grupos / departamentos',prioridades:'Prioridades y SLA',roles:'Roles y permisos',clientes:'Clientes y accesos'};
const descriptions={departamentos:'Los administradores pueden retirar cualquier departamento. Sus registros históricos se conservan. Crear de nuevo el mismo nombre recupera sus vínculos.',prioridades:'Orden, color, estado, prioridad predeterminada y SLA de respaldo cuando el área no tiene políticas de clasificación. Los relojes existentes no se reinician.',roles:'Permisos efectivos del servidor. La cuenta de control total está protegida; los demás roles admiten permisos editables. Administración de seguridad y catálogos reservada al administrador.',clientes:'Selecciona un cliente y modifica accesos explícitos en un solo lote.'};
const csrf=$('#iam-csrf').value, dialog=$('#catalog-dialog'),form=$('#catalog-form'),host=$('#catalog-content'),status=$('#catalog-status');
let data=null,tab='usuarios',role='',project='',changes=new Map(),busy=false,serial=0;
const directoryTab=subnav.querySelector('#iam-directory-tab');
function toggleSubnav(open){subnav.hidden=!open;navToggle?.setAttribute('aria-expanded',String(open));if(tab==='usuarios')root.dispatchEvent(new Event('iam:directory-visible'));else requestAnimationFrame(()=>resizeCatalog());}
navToggle?.addEventListener('click',e=>{e.preventDefault();toggleSubnav(subnav.hidden);});
function syncCreate(){const allowed=tab!=='usuarios'&&tab!=='clientes'&&!!data&&!$('#catalog-new').hidden;if(navCreate){navCreate.hidden=!allowed;navCreate.title=navCreate.getAttribute('aria-label');const title=({departamentos:'Nuevo departamento',roles:'Nuevo rol',prioridades:'Nueva prioridad'})[tab]||'Nuevo registro';navCreate.title=title;navCreate.setAttribute('aria-label',title);}if(navClient)navClient.hidden=tab!=='clientes';}
navCreate?.addEventListener('click',()=>{if(data&&!busy&&!$('#catalog-new').hidden)edit();});
let catalogPagers=[];
function paginate(wrap,body){const rows=[...body.rows],pager=el('div');pager.className='access-pager catalog-pager';let page=0;const label=el('span'),prev=btn('‹',()=>{page--;draw();}),next=btn('›',()=>{page++;draw();});prev.setAttribute('aria-label','Página anterior');next.setAttribute('aria-label','Página siguiente');label.setAttribute('aria-live','polite');pager.append(prev,label,next);wrap.after(pager);function draw(){const available=Math.max(100,window.innerHeight-wrap.getBoundingClientRect().top-100);const size=Math.max(1,Math.min(30,Math.floor((available-34)/48)));const pages=Math.max(1,Math.ceil(rows.length/size));page=Math.max(0,Math.min(page,pages-1));rows.forEach((row,i)=>row.hidden=i<page*size||i>=(page+1)*size);label.textContent=(page+1)+' / '+pages+' · '+rows.length+' registros';prev.disabled=page===0;next.disabled=page>=pages-1;}catalogPagers.push(draw);draw();}
function resizeCatalog(){catalogPagers.forEach(fn=>fn());}
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(resizeCatalog,120);});
function say(s,error=false){status.textContent=s;status.classList.toggle('error',error);}
async function api(path='',method='GET',payload){
 const r=await fetch('/api/admin/catalogos'+path,{method,credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':csrf,Accept:'application/json'},body:payload===undefined?undefined:JSON.stringify(payload)});
 const result=await r.json().catch(()=>({error:'Sesión vencida o respuesta inválida.'}));if(!r.ok)throw Error(result.error||'No se pudo guardar.');return result;
}
async function load(){const id=++serial;try{say('Consultando catálogos…');const next=await api();if(id!==serial)return;data=next;render();say('');}catch(e){say(e.message,true);}}
function table(headers){const wrap=el('div');wrap.className='iam-table-wrap';const t=el('table');t.className='iam-table';const h=t.createTHead().insertRow();headers.forEach(x=>h.append(el('th',x)));wrap.append(t);return [wrap,t.createTBody()];}
function row(body,values){const tr=body.insertRow();for(const v of values){const td=tr.insertCell();if(v instanceof Node)td.append(v);else td.textContent=v??'—';}return tr;}
function actions(...items){const d=el('div');d.className='iam-actions';d.append(...items);return d;}
function badge(v){const s=el('span',v?'Activo':'Inactivo');s.className=v?'catalog-active':'catalog-inactive';return s;}
function swatch(v){const s=el('span',v);s.className='catalog-color';const sample=el('input');sample.type='color';sample.value=v;sample.disabled=true;sample.setAttribute('aria-label','Muestra de color '+v);s.prepend(sample);return s;}
function remove(path,payload){if(confirm('¿Eliminar este registro? Se protegerán las referencias existentes.'))save(path,'DELETE',payload);}
async function save(path,method,payload){
 if(busy)return;busy=true;try{data=await api(path,method,payload);changes.clear();if(dialog.open)dialog.close();render();say('Cambios guardados.');root.dispatchEvent(new Event('iam:refresh'));}catch(e){say(e.message,true);if(dialog.open)$('#catalog-error').textContent=e.message;}finally{busy=false;}
}
function render(){
 if(!data||tab==='usuarios')return;
 host.replaceChildren();catalogPagers=[];$('#catalog-title').textContent=tabs[tab];$('#catalog-description').textContent=descriptions[tab];$('#catalog-new').hidden=tab==='clientes';$('#catalog-new').textContent=({departamentos:'＋ Nuevo departamento',prioridades:'＋ Nueva prioridad',roles:'＋ Nuevo rol'})[tab]||'Nuevo';
 if(tab==='departamentos'){
 const [wrap,b]=table(['Departamento','Descripción','Responsable','Color','Integrantes activos','Tickets abiertos','Estado','Acciones']);
 for(const d of data.departments)row(b,[d.name,d.description,d.leader_name,swatch(d.color),d.members,d.tickets,badge(d.active),actions(btn('Editar',()=>edit(d)),btn('Eliminar',()=>{if(confirm('¿Eliminar '+d.name+' del catálogo operativo? Dejará de ofrecerse para nuevas asignaciones. Se conservarán '+d.members+' integrantes activos y '+d.tickets+' tickets abiertos, así como los registros históricos. Reasigna las dependencias operativas cuando sea necesario.'))save('/departamentos/'+d.id,'DELETE',{confirm:d.name});}))]);
 host.append(wrap);paginate(wrap,b);
 }else if(tab==='prioridades'){
 const [wrap,b]=table(['Prioridad','Peso','Color','SLA objetivo','Predeterminada','Estado','Acciones']);
 for(const d of data.priorities)row(b,[d.name,d.weight,swatch(d.color),d.sla_value?d.sla_value+' '+d.sla_unit:'Sin objetivo',d.is_default?'Sí':'No',badge(d.active),actions(btn('Editar',()=>edit(d)),btn('Eliminar',()=>remove('/prioridades',{original:d.name})))]);
 host.append(wrap);paginate(wrap,b);
 }else if(tab==='roles'){
 const layout=el('div');layout.className='catalog-role-layout';const list=el('div');list.className='catalog-role-list';const detail=el('div');
 if(data.directory.can_manage_permissions){const matrixLink=el('a','Matriz avanzada de permisos');matrixLink.href='/roles?kind=all';matrixLink.className='access-client-directory';host.append(matrixLink);}
 const ordered=[...data.roles].sort((a,b)=>{const ranks=['Superusuario','Administrador','Supervisor','Agente','Usuario'];return (ranks.includes(a.name)?ranks.indexOf(a.name):9)-(ranks.includes(b.name)?ranks.indexOf(b.name):9)||a.name.localeCompare(b.name)});const current=ordered.find(r=>r.name===role)||ordered[0];if(!current)return;role=current.name;
 for(const r of ordered){const b=btn(r.name+' · '+r.members,()=>{role=r.name;render();});b.setAttribute('aria-current',String(r.name===role));list.append(b);}
 detail.append(el('h3',current.name),el('p',current.description||'Permisos operativos del perfil.'));
 const [wrap,b]=table(['Permiso operativo','Acceso']);
 for(const [k,label] of Object.entries(data.permissions))row(b,[label,current.permissions[k]?'Permitido':'Denegado']);
 row(b,['Administración de seguridad y catálogos',current.protected?'Permitido por rol protegido':'Reservado al administrador']);
 detail.append(wrap);
 const rootAccess=data.directory.can_manage_permissions;const operational=['Usuario','Agente','Supervisor'].includes(current.name)&&!Object.entries(current.permissions).some(([k,v])=>v&&(k.startsWith('admin_')||k==='audit'||k==='tasks_global'));if(!current.protected&&(rootAccess||operational)){detail.append(actions(btn('Editar permisos',()=>edit(current)),...(rootAccess?[btn('Eliminar rol',()=>remove('/roles',{nombre:current.name}))]:[])));}else detail.append(el('p','Perfil protegido. Los privilegios administrativos requieren Superusuario.'));$('#catalog-new').hidden=!rootAccess;
 layout.append(list,detail);host.append(layout);paginate(wrap,b);
 }else if(tab==='clientes'){const link=el('a','Directorio de clientes');link.href='/control-de-acceso/clientes';link.className='access-client-directory';host.append(link);matrix();}
 syncCreate();
}
function matrix(){
 const filters=el('div');filters.className='catalog-filter';const select=el('select'),query=el('input');query.type='search';query.placeholder='Nombre, departamento, RFC';
 select.append(new Option('Selecciona un cliente',''),...data.directory.projects.map(p=>new Option(p.name,String(p.id))));select.value=project;
 const l=el('label','Cliente');l.append(select);const q=el('label','Buscar usuario');q.append(query);filters.append(l,q);host.append(filters);
 const [wrap,b]=table(['Usuario','Departamento','Rol','Estatus','Acceso al cliente']);wrap.classList.add('access-assignment-table');let page=0;const pager=el('div');pager.className='access-pager';const previous=btn('‹',()=>{page--;fill();}),next=btn('›',()=>{page++;fill();}),pageLabel=el('span');previous.setAttribute('aria-label','Página anterior');next.setAttribute('aria-label','Página siguiente');pager.append(previous,pageLabel,next);const count=el('p');const submit=btn('Guardar cambios de asignación',()=>save('/asignaciones','PUT',{proyecto:Number(project),cambios:[...changes.values()]}));submit.className='iam-primary';
 function updateCount(){count.textContent=changes.size+' cambios pendientes';submit.disabled=!project||!changes.size||busy;}
 function fill(){b.replaceChildren();const term=query.value.toLocaleLowerCase('es');const users=data.directory.users.filter(u=>[u.name,u.rfc,u.department,u.role].join(' ').toLocaleLowerCase('es').includes(term));const size=Math.max(1,Math.min(20,Math.floor((window.innerHeight-wrap.getBoundingClientRect().top-145)/44)));const pages=Math.max(1,Math.ceil(users.length/size));page=Math.min(Math.max(0,page),pages-1);previous.disabled=page===0;next.disabled=page>=pages-1;pageLabel.textContent=(page+1)+' / '+pages+' · '+users.length+' usuarios';for(const u of users.slice(page*size,(page+1)*size)){
 const original=u.projects.includes(Number(project)),global=u.global_access,box=el('input');box.type='checkbox';box.checked=global||(changes.get(u.id)?.asignado??original);box.disabled=!project||global||!u.active||u.manageable===false;box.setAttribute('aria-label','Acceso de '+u.name);
 box.onchange=()=>{if(box.checked===original)changes.delete(u.id);else changes.set(u.id,{uid:u.id,asignado:box.checked,anterior:original});updateCount();};
 const label=el('label');label.append(box,el('span',global?'Acceso global por rol':u.active?'Asignado':'Cuenta suspendida'));
 row(b,[u.name,u.department_name||u.department||(global?'Todas las áreas':'Sin departamento'),u.role,u.active?'Activa':'Suspendida',label]);
 }updateCount();}
 select.onchange=()=>{if(changes.size&&!confirm('¿Descartar cambios sin guardar?')){select.value=project;return;}changes.clear();project=select.value;page=0;fill();};query.oninput=()=>{page=0;fill();};
 host.append(wrap,pager,actions(count,submit));catalogPagers.push(fill);fill();
 }
function edit(item=null){
 const fields=$('#catalog-fields');fields.replaceChildren();$('#catalog-error').textContent='';$('#catalog-dialog-title').textContent=(item?'Editar ':'Nuevo ')+tabs[tab];
 function field(label,key,value,type='text',options=null){
  const l=el('label',label),i=el(options?'select':'input');i.name=key;
  if(options){for(const [v,t] of options)i.append(new Option(t,String(v)));i.value=String(value??'');}
  else{i.type=type;if(type==='checkbox'){i.checked=Boolean(value);l.className='catalog-flag';}else i.value=value??'';}
  l.append(i);fields.append(l);return i;
 }
 const name=field('Nombre','nombre',item?.name);name.required=true;name.maxLength=tab==='departamentos'?100:60;
 field('Activo','activo',item?item.active:true,'checkbox');
 if(tab==='departamentos'){
 field('Descripción','descripcion',item?.description);
 field('Color','color',item?.color||'#2563eb','color');
 field('Responsable','responsable',item?.leader,'text',[['','Sin responsable'],...data.directory.users.filter(u=>u.active).map(u=>[u.id,u.name])]);
 }else if(tab==='prioridades'){
 field('Peso único','peso',item?.weight||Math.max(0,...data.priorities.map(p=>p.weight))+1,'number').required=true;
 field('Color','color',item?.color||'#2563eb','color');
 field('SLA objetivo (vacío = sin objetivo)','sla_valor',item?.sla_value,'number');
 field('Unidad','sla_unidad',item?.sla_unit||'horas','text',[['minutos','Minutos'],['horas','Horas'],['días','Días']]);
 field('Predeterminada','predeterminada',item?.is_default,'checkbox');
 }else{
 name.readOnly=!!item;field('Descripción','descripcion',item?.description);
 for(const [group,perms] of Object.entries(data.groups||{'Permisos':data.permissions})){const heading=el('h3',group);heading.className='catalog-permission-heading';fields.append(heading);for(const [key,label] of Object.entries(perms)){const input=field(label,'perm_'+key,item?.permissions[key]||false,'checkbox');if(!data.directory.can_manage_permissions&&(key.startsWith('admin_')||key==='audit'||key==='tasks_global'))input.disabled=true;}}
 }
 form.onsubmit=e=>{
 e.preventDefault();const x=form.elements,p={nombre:x.nombre.value,activo:x.activo.checked};
 if(tab==='departamentos')Object.assign(p,{descripcion:x.descripcion.value,color:x.color.value,responsable:x.responsable.value?Number(x.responsable.value):null});
 if(tab==='prioridades')Object.assign(p,{original:item?.name||'',peso:Number(x.peso.value),color:x.color.value,sla_valor:x.sla_valor.value?Number(x.sla_valor.value):null,sla_unidad:x.sla_unidad.value,predeterminada:x.predeterminada.checked});
 if(tab==='roles')Object.assign(p,{descripcion:x.descripcion.value,permisos:Object.fromEntries(Object.keys(data.permissions).map(k=>[k,x['perm_'+k].checked]))});
 save('/'+tab+(tab==='departamentos'&&item?'/'+item.id:''),item?'PUT':'POST',p);
 };dialog.showModal();
}
function activate(next){
 if(!tabs[next]||(next!=='usuarios'&&!subnav.querySelector('[data-catalog-tab="'+next+'"]')))next='usuarios';
 if(changes.size&&!confirm('¿Descartar cambios de asignación sin guardar?'))return;
 changes.clear();tab=next;serial++;catalogPagers=[];
 const dir=next==='usuarios';const navNew=document.querySelector('#iam-nav-new');if(navNew)navNew.hidden=!dir;const navFilter=document.querySelector('#iam-nav-filter');if(navFilter)navFilter.hidden=!dir;$('#iam-directory').hidden=!dir;panel.hidden=dir;$('#iam-new').hidden=!dir;const bulk=$('#bulk-users');if(bulk)bulk.hidden=!dir;
 directoryTab.setAttribute('aria-selected',String(dir));for(const b of subnav.querySelectorAll('[data-catalog-tab]'))b.setAttribute('aria-selected',String(b.dataset.catalogTab===next));
 const url=new URL(location.href);url.searchParams.set('tab',next);history.replaceState(null,'',url);
 if(!dir){data=null;host.replaceChildren();$('#catalog-new').hidden=true;syncCreate();load();}else{syncCreate();root.dispatchEvent(new Event('iam:directory-visible'));}
}
directoryTab.onclick=()=>activate('usuarios');for(const b of subnav.querySelectorAll('[data-catalog-tab]'))b.onclick=()=>activate(b.dataset.catalogTab);
$('#catalog-new').onclick=()=>{if(data&&!busy)edit();};$('#catalog-close').onclick=()=>{if(!busy)dialog.close();};dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
const initialTab=new URL(location.href).searchParams.get('tab');activate(initialTab||'usuarios');toggleSubnav(!!initialTab&&initialTab!=='usuarios');
})();