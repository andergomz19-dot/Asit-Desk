(() => {
'use strict';
const root=document.querySelector('#iam'); if(!root)return;
const $=s=>root.querySelector(s), all=s=>[...root.querySelectorAll(s)];
let refreshGeneration=0;
let state=JSON.parse($('#iam-data').textContent), target=null, mode='edit', busy=false, relogin=false, sort='name', direction=1, toastTimer, wasGlobal=false, explicitProjects=[];
const csrf=$('#iam-csrf').value, drawer=$('#iam-drawer'), pwd=$('#iam-password'), cred=$('#iam-credentials'), form=$('#iam-user-form'), pf=$('#iam-password-form');
const norm=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const cmp=new Intl.Collator('es',{numeric:true,sensitivity:'base'}).compare;
const byId=id=>state.users.find(u=>u.id===Number(id));
const names=u=>u.global_access?'Acceso global '+state.projects.map(p=>p.name).join(' '):state.projects.filter(p=>u.projects.includes(p.id)).map(p=>p.name).join(' ');
const dept=u=>u.department_name||u.department||(u.role==='Administrador'?'Global · Todas las áreas':'Sin departamento');
const toast=(message,error=false)=>{const el=$('#iam-toast');el.textContent=message;el.classList.toggle('error',error);el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,6500);};
async function api(path,method,data) {
 const r=await fetch(path,{method,credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':csrf,Accept:'application/json'},body:JSON.stringify(data)});
 const result=await r.json().catch(()=>({error:'Sesión vencida o respuesta no disponible.'}));
 if(!r.ok){const e=new Error(result.error||'No se pudo completar la operación.');e.data=result;throw e;}
 return result;
}
let directoryPage=0;
const selected=new Set();let matchingRows=[];
const eligible=u=>!!u&&state.can_manage_permissions===true&&!u.protected&&u.role!=='Superusuario'&&u.id!==state.actor&&u.manageable!==false;
function selectionUI(){if(!$('#iam-select-page'))return;for(const id of [...selected])if(!eligible(byId(id)))selected.delete(id);const boxes=all('.iam-row-check');for(const cb of boxes){const id=Number(cb.closest('tr').dataset.id);cb.disabled=!eligible(byId(id));cb.checked=selected.has(id);}const visible=boxes.filter(cb=>!cb.disabled&&!cb.closest('tr').hidden);const n=visible.filter(cb=>cb.checked).length;const master=$('#iam-select-page');master.disabled=!visible.length;master.checked=!!visible.length&&n===visible.length;master.indeterminate=n>0&&n<visible.length;$('#iam-selected').textContent=selected.size+' seleccionados';$('#iam-bulk-open').disabled=!selected.size||busy;$('#iam-clear-selection').disabled=!selected.size;$('#iam-select-filtered').disabled=!matchingRows.some(row=>eligible(byId(row.dataset.id)));}
function selectRows(rows){const ids=rows.map(row=>Number(row.dataset.id)).filter(id=>eligible(byId(id)));if(new Set([...selected,...ids]).size>100){toast('Selecciona hasta 100 usuarios por operación.',true);return;}ids.forEach(id=>selected.add(id));selectionUI();}
const filterDialog=$('#iam-filter-dialog'),filterButton=document.querySelector('#iam-nav-filter'),filterBadge=document.querySelector('#iam-filter-badge');
function apply(reset=false){
 if(reset)directoryPage=0;
 const q=norm($('#iam-search').value),d=$('#iam-filter-dept').value,r=$('#iam-filter-role').value,c=$('#iam-filter-client').value,s=$('#iam-filter-status').value;
 const rows=all('#iam-rows tr'),value=u=>sort==='projects'?names(u):sort==='department'?dept(u):u[sort];
 rows.sort((a,b)=>direction*cmp(value(byId(a.dataset.id)),value(byId(b.dataset.id))));
 const matching=[];
 for(const row of rows){
  const u=byId(row.dataset.id);if(!u){row.hidden=true;continue;}
  const match=norm([u.name,u.rfc,u.email,dept(u),names(u)].join(' ')).includes(q)&&(!d||(d==='global'?u.global_access&&u.department_id==null:String(u.department_id)===d))&&(!r||u.role===r)&&(!c||u.global_access||u.projects.includes(Number(c)))&&(!s||u.status===s);
  if(match)matching.push(row);row.hidden=true;$('#iam-rows').append(row);
 }
 const wrap=$('#iam-directory .iam-table-wrap');
 const available=Math.max(160,window.innerHeight-wrap.getBoundingClientRect().top-24);
 const size=Math.max(1,Math.min(40,Math.floor((available-36)/78)));
 const pages=Math.max(1,Math.ceil(matching.length/size));directoryPage=Math.min(Math.max(0,directoryPage),pages-1);
 for(const row of matching.slice(directoryPage*size,(directoryPage+1)*size))row.hidden=false;
 $('#iam-count').textContent=matching.length+' de '+state.users.length+' usuarios';$('#iam-empty').hidden=matching.length>0;
 $('#iam-page-count').textContent=(directoryPage+1)+' / '+pages;$('#iam-prev').disabled=directoryPage===0;$('#iam-next').disabled=directoryPage>=pages-1;
 matchingRows=matching;selectionUI();
 const active=[q,d,r,c,s].filter(Boolean).length;if(filterBadge){filterBadge.hidden=!active;filterBadge.textContent=active;}if(filterButton)filterButton.title=active?'Filtrar usuarios · '+active+' activos':'Filtrar usuarios';
}
async function refresh(){
 const generation=++refreshGeneration;
 const r=await fetch('/usuarios?tab=usuarios',{cache:'no-store',credentials:'same-origin'});
 if(!r.ok||r.redirected)throw new Error('No se pudo actualizar el directorio. Vuelve a iniciar sesión si es necesario.');
 const doc=new DOMParser().parseFromString(await r.text(),'text/html'), data=doc.querySelector('#iam-data');
 if(!data)throw new Error('No se pudo actualizar el directorio.');
 if(generation!==refreshGeneration)return;
 state=JSON.parse(data.textContent);
 for(const id of ['iam-rows'])$( '#'+id).replaceChildren(...doc.querySelector('#'+id).childNodes);
 for(const id of ['iam-filter-dept','iam-filter-role','iam-filter-client']){
  const el=$('#'+id),v=el.value;el.replaceChildren(...doc.querySelector('#'+id).childNodes);el.value=v;if(el.selectedIndex<0)el.selectedIndex=0;
 }
 form.elements.rol.replaceChildren(...Object.entries(state.roles).map(([k,v])=>new Option(v,k)));
 apply();
}
if($('#iam-select-page')){
 const dialog=$('#iam-bulk-dialog'),bf=$('#iam-bulk-form');
 root.addEventListener('change',e=>{if(!e.target.matches('.iam-row-check'))return;const id=Number(e.target.closest('tr').dataset.id);if(e.target.checked&&eligible(byId(id))){if(selected.size>=100){toast('Selecciona hasta 100 usuarios por operación.',true);}else selected.add(id);}else selected.delete(id);selectionUI();});
 $('#iam-select-page').onchange=e=>{const rows=all('#iam-rows tr').filter(row=>!row.hidden);if(e.target.checked)selectRows(rows);else{rows.forEach(row=>selected.delete(Number(row.dataset.id)));selectionUI();}};
 $('#iam-select-filtered').onclick=()=>selectRows(matchingRows);$('#iam-clear-selection').onclick=()=>{selected.clear();selectionUI();};
 const action=$('#iam-bulk-action'),confirmField=$('#iam-bulk-confirm');
 const phrase=()=>({suspend:'SUSPENDER',activate:'REACTIVAR',department:'CAMBIAR',delete:'ELIMINAR'}[action.value]||'CONFIRMAR')+' '+selected.size;
 function configure(){const dep=action.value==='department';$('#iam-bulk-department-label').hidden=!dep;$('#iam-bulk-department').required=dep;$('#iam-bulk-confirm-text').textContent=phrase();confirmField.value='';$('#iam-bulk-warning').textContent=action.value==='delete'?'La eliminación es permanente. Si alguna cuenta conserva historial, se cancela todo el lote. Usa Suspender para conservarlo.':action.value==='department'?'Se cerrarán las sesiones de las cuentas cuyo departamento cambie.':'Suspender cierra las sesiones activas; reactivar conserva la contraseña.';}
 action.onchange=configure;
 $('#iam-bulk-open').onclick=()=>{if(busy||!selected.size)return;bf.reset();$('#iam-bulk-error').textContent='';$('#iam-bulk-summary').textContent=selected.size+' cuentas seleccionadas (incluidas otras páginas o filtros).';const list=$('#iam-bulk-list');list.replaceChildren();for(const id of selected){const u=byId(id),li=document.createElement('li');li.textContent=u.name+' · '+u.rfc;list.append(li);}$('#iam-bulk-department').replaceChildren(new Option('Seleccionar…',''),...state.departments.filter(d=>d.active).map(d=>new Option(d.name,d.id)));configure();dialog.showModal();};
 $('#iam-bulk-close').onclick=$('#iam-bulk-cancel').onclick=()=>{if(!busy)dialog.close();};dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
 bf.onsubmit=async e=>{e.preventDefault();if(busy)return;const error=$('#iam-bulk-error');error.textContent='';if(confirmField.value.trim()!==phrase()){error.textContent='La confirmación no coincide.';return;}const ids=[...selected];saving(bf,true);try{const result=await api('/api/admin/usuarios/gestion-masiva','POST',{selection:ids.map(id=>({id,rfc:byId(id).rfc,status:byId(id).status,role:byId(id).role,department_id:byId(id).department_id})),action:action.value,department_id:Number($('#iam-bulk-department').value)||null,reason:$('#iam-bulk-reason').value.trim(),confirmation:phrase()});selected.clear();dialog.close();toast(result.updated+' cuentas procesadas.');await refresh();}catch(e){if(dialog.open)error.textContent=e.message;else toast(e.message,true);}finally{saving(bf,false);selectionUI();}};
}
const inputs=['#iam-search','#iam-filter-dept','#iam-filter-role','#iam-filter-client','#iam-filter-status'];
inputs.forEach(s=>$(s).addEventListener(s==='#iam-search'?'input':'change',()=>apply(true)));
filterButton?.addEventListener('click',()=>{filterDialog.showModal();$('#iam-search').focus();});
$('#iam-filter-close').onclick=$('#iam-filter-done').onclick=()=>filterDialog.close();
$('#iam-prev').onclick=()=>{directoryPage--;apply();};$('#iam-next').onclick=()=>{directoryPage++;apply();};
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(!$('#iam-directory').hidden)apply();},100);});
root.addEventListener('iam:directory-visible',()=>requestAnimationFrame(()=>apply()));
$('#iam-reset').onclick=()=>{inputs.forEach(s=>$(s).value='');apply(true);};
all('[data-sort]').forEach(b=>b.onclick=()=>{direction=sort===b.dataset.sort?-direction:1;sort=b.dataset.sort;all('[data-sort]').forEach(x=>x.parentElement.setAttribute('aria-sort',x===b?(direction===1?'ascending':'descending'):'none'));apply();});
function passwordMode(f){
 const manual=f.elements.modo_password.value==='manual', block=f.querySelector('[data-manual]'), force=f.elements.must_change_password;
 block.hidden=!manual;for(const x of block.querySelectorAll('input')){x.disabled=!manual;x.required=manual;}
 if(!manual){force.checked=true;force.disabled=true;}else force.disabled=false;
 if(f.elements.revoke_sessions){f.elements.revoke_sessions.disabled=true;f.elements.revoke_sessions.checked=true;}
}
function passwordValue(f){
 const m=f.elements.modo_password.value;return {modo_password:m,password:m==='manual'?f.elements.password.value:'',password_confirm:m==='manual'?f.elements.password_confirm.value:'',must_change_password:m==='temporal'||f.elements.must_change_password.checked,revoke_sessions:f.elements.revoke_sessions?.checked??true};
}
function strength(f){
 const v=f.elements.password.value,score=v.length>=15?4:Math.min(3,Math.floor(v.length/5));
 f.querySelector('meter').value=score;f.querySelector('[data-strength]').textContent=score===4?'Longitud suficiente; se comprobará en el servidor':'Usa al menos 15 caracteres; una frase larga y única es preferible.';
}
for(const f of [form,pf]){
 f.querySelectorAll('[name=modo_password]').forEach(x=>x.onchange=()=>passwordMode(f));
 f.elements.password.oninput=()=>strength(f);
 f.querySelector('[data-reveal]').onclick=e=>{const show=f.elements.password.type==='password';f.elements.password.type=f.elements.password_confirm.type=show?'text':'password';e.currentTarget.textContent=show?'Ocultar contraseñas':'Mostrar contraseñas';};
}
function resetPasswords(f){for(const k of ['password','password_confirm']){f.elements[k].value='';f.elements[k].type='password';}f.querySelector('[data-reveal]').textContent='Mostrar contraseñas';strength(f);passwordMode(f);}
function projects(selected){
 const host=$('#iam-projects');host.replaceChildren();wasGlobal=false;explicitProjects=[...selected];
 for(const p of state.projects){const label=document.createElement('label'),input=document.createElement('input'),span=document.createElement('span');input.type='checkbox';input.value=p.id;input.checked=selected.includes(p.id);span.textContent=p.name;label.append(input,span);host.append(label);}
 globalAccess();
}
function mfaControls(){
 const p=form.elements.mfa_policy.value, active=p==='enabled';
 const visible=mode!=='clients'&&state.can_manage_permissions!==false, changed=visible&&p!==(target?.mfa_policy||'role'), actor=byId(state.actor);
 $('#iam-mfa').hidden=!visible;form.elements.mfa_policy.disabled=!visible;
 $('#iam-mfa-status').textContent=active?(target?.mfa_enrolled?'Autenticador registrado':'Se configurará al iniciar sesión'):'Solo contraseña';
 $('#iam-mfa-confirm').hidden=!changed;$('#iam-mfa-code-label').hidden=!actor?.mfa_enabled;
 for(const n of ['mfa_admin_password','mfa_admin_code']){const e=form.elements[n];e.required=changed&&(n==='mfa_admin_password'||!!actor?.mfa_enabled);e.disabled=!e.required;if(e.disabled)e.value='';}
}
function globalAccess(){
 mfaControls();
 const admin=form.elements.rol.value==='Administrador';
 const dep=form.elements.departamento_id;
 dep.required=!admin;
 if(dep.options.length)dep.options[0].textContent=admin?'Sin departamento · Todas las áreas':'Seleccionar…';
 $('#iam-dept-label').textContent=admin?'Departamento (opcional)':'Departamento *';
 $('#iam-dept-hint').hidden=!admin;
 $('#iam-global').textContent=admin?'Acceso global por rol. No requiere asignaciones individuales.':'Selecciona los clientes a los que tendrá acceso.';
 if(admin&&!wasGlobal)explicitProjects=all('#iam-projects input:checked').map(x=>Number(x.value));
 for(const x of all('#iam-projects input')){if(admin)x.checked=true;else if(wasGlobal)x.checked=explicitProjects.includes(Number(x.value));x.disabled=admin;}
 wasGlobal=admin;
 $('#iam-select-all').disabled=$('#iam-clear-all').disabled=admin;
 $('#iam-permission-hint').textContent='Heredar conserva el permiso predeterminado del rol.';
 for(const e of all('[data-permission]')){e.disabled=mode==='clients'||state.can_manage_permissions===false;}
}
function departments(id){
 const select=form.elements.departamento_id;select.replaceChildren(new Option('Seleccionar…',''),...state.departments.filter(d=>d.active).map(d=>new Option(d.name,d.id)));select.value=String(id??'');
}
function openUser(u,kind='edit'){
 target=u||null;mode=kind;form.reset();form.querySelector('.iam-error').textContent='';
 $('#iam-drawer-title').textContent=kind==='clients'?'Asignar clientes · '+u.name:u?'Editar usuario · '+u.name:'Registrar usuario';
 form.elements.mfa_policy.value=u?.mfa_policy||'role';
 const values={nombre_completo:u?.name||'',rfc:u?.rfc||'',email:u?.email||'',rol:u?.role||'Usuario',estatus_cuenta:u?.status||'activo'};
 for(const [k,v] of Object.entries(values))form.elements[k].value=v;
 departments(u?.department_id);projects(u?.projects||[]);$('#iam-project-search').value='';
 const profile=$('#iam-profile-fields');profile.hidden=kind==='clients';for(const e of profile.querySelectorAll('input,select'))e.disabled=kind==='clients';
 $('#iam-overrides').hidden=kind==='clients'||state.can_manage_permissions===false;for(const e of all('[data-permission]')){delete e.dataset.previousValue;e.value=String(u?.overrides[e.dataset.permission]??'inherit');e.disabled=kind==='clients';}globalAccess();
 const initial=$('#iam-initial');initial.hidden=!!u;for(const e of initial.querySelectorAll('input,button'))e.disabled=!!u;resetPasswords(form);
 if(u)for(const e of initial.querySelectorAll('input,button')){e.disabled=true;if(e.required)e.required=false;}
 if(u?.id===state.actor&&kind!=='clients'){form.elements.rol.disabled=true;form.elements.estatus_cuenta.disabled=true;}
 drawer.showModal();if(kind==='clients')$('#iam-project-search').focus();
}
$('#iam-new').onclick=()=>openUser(null);document.querySelector('#iam-nav-new')?.addEventListener('click',()=>openUser(null));form.elements.rfc.oninput=()=>form.elements.rfc.value=form.elements.rfc.value.toUpperCase();form.elements.rol.onchange=globalAccess;form.elements.mfa_policy.onchange=mfaControls;
$('#iam-project-search').oninput=e=>{for(const label of all('#iam-projects label'))label.hidden=!norm(label.textContent).includes(norm(e.target.value));};
$('#iam-select-all').onclick=()=>all('#iam-projects input:not(:disabled)').forEach(e=>e.checked=true);
$('#iam-clear-all').onclick=()=>all('#iam-projects input:not(:disabled)').forEach(e=>e.checked=false);
$('#iam-add-dept').onclick=async()=>{const nombre=prompt('Nombre del nuevo departamento');if(!nombre?.trim()||busy)return;busy=true;try{const r=await api('/api/admin/departamentos','POST',{nombre});state.departments.push(r.department);departments(r.department.id);globalAccess();toast('Departamento creado.');}catch(e){form.querySelector('.iam-error').textContent=e.message;}finally{busy=false;}};
function showCredentials(result){
 relogin=!!result.relogin;$('#iam-secret').textContent='RFC: '+result.rfc+'\nContraseña temporal: '+result.temp_password;$('#iam-copy-status').textContent='';cred.showModal();
}
function closeCredentials(){cred.close();$('#iam-secret').textContent='';$('#iam-copy-status').textContent='';if(relogin)location.assign('/login');relogin=false;}
$('#iam-cred-close').onclick=closeCredentials;cred.addEventListener('cancel',e=>{e.preventDefault();closeCredentials();});
$('#iam-copy').onclick=async()=>{try{await navigator.clipboard.writeText($('#iam-secret').textContent);$('#iam-copy-status').textContent='Credenciales copiadas.';}catch{const selection=getSelection();const range=document.createRange();range.selectNodeContents($('#iam-secret'));selection.removeAllRanges();selection.addRange(range);$('#iam-copy-status').textContent='Seleccionadas. Copia con Ctrl+C o Cmd+C.';}};
function saving(f,on){if(on)refreshGeneration++;busy=on;f.querySelector('[type=submit]').disabled=on;f.setAttribute('aria-busy',String(on));}
function checkedProjects(){return wasGlobal?explicitProjects:all('#iam-projects input:checked').map(e=>Number(e.value));}
form.addEventListener('submit',async e=>{
 e.preventDefault();if(busy)return;saving(form,true);const error=form.querySelector('.iam-error');error.textContent='';
 try{
  const id=target?.id, projects=checkedProjects();
  let payload={proyectos_ids:projects};
  if(mode!=='clients'){
   payload={...payload,nombre_completo:form.elements.nombre_completo.value,rfc:form.elements.rfc.value,email:form.elements.email.value,departamento_id:form.elements.departamento_id.value?Number(form.elements.departamento_id.value):null,rol:form.elements.rol.value,estatus_cuenta:form.elements.estatus_cuenta.value,permisos:state.can_manage_permissions===false?{}:Object.fromEntries(all('[data-permission]').map(x=>[x.dataset.permission,x.value]))};
   payload.mfa_policy=form.elements.mfa_policy.value;
   if(payload.mfa_policy!==(target?.mfa_policy||'role'))Object.assign(payload,{mfa_admin_password:form.elements.mfa_admin_password.value,mfa_admin_code:form.elements.mfa_admin_code.value});
   if(!id)Object.assign(payload,passwordValue(form));
  }
  const r=await api('/api/admin/usuarios'+(id?'/'+id:'')+(mode==='clients'?'/clientes':''),id?'PUT':'POST',payload);
  drawer.close();form.reset();resetPasswords(form);toast(id?'Cambios guardados.':'Usuario registrado.');
  if(r.temp_password)showCredentials(r);else if(r.relogin){location.assign('/login');return;}
  if(!r.relogin)await refresh();
 }catch(e){if(drawer.open)error.textContent=e.message;else toast(e.message,true);}finally{saving(form,false);}
});
function openPassword(u){target=u;pf.reset();resetPasswords(pf);pf.querySelector('.iam-error').textContent='';$('#iam-password-user').textContent=u.name+' · '+u.rfc;pwd.showModal();}
pf.addEventListener('submit',async e=>{e.preventDefault();if(busy)return;saving(pf,true);const error=pf.querySelector('.iam-error');error.textContent='';try{
 const r=await api('/api/admin/usuarios/'+target.id+'/password','POST',passwordValue(pf));
 pwd.close();pf.reset();resetPasswords(pf);toast('Contraseña actualizada.');
 if(r.temp_password)showCredentials(r);else if(r.relogin){location.assign('/login');return;}
 if(!r.relogin)await refresh();
}catch(e){if(pwd.open)error.textContent=e.message;else toast(e.message,true);}finally{saving(pf,false);}});
for(const dialog of [drawer,pwd]){
 dialog.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>{if(!busy){dialog.close();dialog.querySelector('form').reset();resetPasswords(dialog.querySelector('form'));}});
 dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();else{dialog.querySelector('form').reset();resetPasswords(dialog.querySelector('form'));}});
}
async function suspend(u){const status=u.status==='baja'?'activo':'baja';if(!confirm((status==='baja'?'Suspender y cerrar todas las sesiones de ':'Reactivar ')+u.name+'?'))return;await api('/api/admin/usuarios/'+u.id+'/status','PATCH',{estatus_cuenta:status});toast(status==='baja'?'Cuenta suspendida.':'Cuenta reactivada.');await refresh();}
root.addEventListener('click',async e=>{
 const b=e.target.closest('[data-action]');if(!b||busy||b.disabled)return;const u=byId(b.closest('tr').dataset.id);if(!u)return;
 const a=b.dataset.action;if(a==='edit'||a==='clients'){openUser(u,a);return;}if(a==='password'){openPassword(u);return;}
 busy=true;try{
  if(a==='status')await suspend(u);
  if(a==='delete'){
   const confirmation=prompt('Eliminar '+u.name+' de forma permanente solo si no tiene historial. Escribe su RFC para confirmar: '+u.rfc);
   if(confirmation===null)return;
   try{await api('/api/admin/usuarios/'+u.id,'DELETE',{confirm:confirmation.trim().toUpperCase()});toast('Usuario eliminado.');await refresh();}
   catch(err){if(err.data?.suggest_soft_delete){if(u.status==='baja'){toast('El usuario ya está suspendido y conserva su historial.');return;}await suspend(u);}else throw err;}
  }
 }catch(err){toast(err.message,true);}finally{busy=false;}
});
const url=new URL(location.href);if(!url.searchParams.has('tab')){url.searchParams.set('tab','usuarios');history.replaceState(null,'',url);}
const edit=url.searchParams.get('editar');if(edit&&byId(edit))openUser(byId(edit));apply();
root.addEventListener('iam:refresh',()=>refresh().catch(e=>toast(e.message,true)));
setInterval(()=>{if(!busy&&!drawer.open&&!pwd.open&&!cred.open&&!$('#iam-bulk-dialog')?.open&&!document.hidden)refresh().catch(()=>{});},30000);
})();
