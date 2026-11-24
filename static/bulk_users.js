(() => {
'use strict';
const root=document.querySelector('#bulk-users');if(!root)return;
const $=q=>root.querySelector(q),csrf=document.querySelector('#iam-csrf').value;
let selected=null,payload=null,validated=null,reports={},busy=false;
const file=$('#bulk-file'),preview=$('#bulk-preview'),commit=$('#bulk-commit'),drop=$('#bulk-drop');
function status(message,error=false){const el=$('#bulk-status');el.textContent=message;el.classList.toggle('error',error);}
function forget(){reports={};$('#bulk-report').hidden=true;$('#bulk-report-message').textContent='';}
function setFile(f){if(busy)return;if(Object.keys(reports).length&&!confirm('Se descartará el reporte de credenciales no descargado. ¿Continuar?'))return;forget();selected=null;payload=validated=null;$('#bulk-result').hidden=true;preview.disabled=true;
 if(!f)return;if(f.size>512*1024||!/\.(xlsx|csv)$/i.test(f.name)){status('Selecciona un Excel o CSV de hasta 512 KB.',true);return;}
 selected=f;$('#bulk-filename').textContent=f.name;preview.disabled=false;status('Archivo seleccionado. La validación aún no guarda usuarios.');}
file.addEventListener('change',()=>setFile(file.files[0]));
for(const name of ['dragenter','dragover'])drop.addEventListener(name,e=>{e.preventDefault();drop.classList.add('drag');});
for(const name of ['dragleave','drop'])drop.addEventListener(name,e=>{e.preventDefault();drop.classList.remove('drag');if(name==='drop')setFile(e.dataTransfer.files[0]);});
function read(f){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=reject;reader.readAsDataURL(f);});}
async function call(action,data){const r=await fetch('/api/admin/usuarios/'+action,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':csrf,Accept:'application/json'},body:JSON.stringify(data)});const result=await r.json().catch(()=>({error:'La sesión venció o el servidor no respondió.'}));if(!r.ok)throw new Error(result.error||'Error de importación.');return result;}
function render(){
 const rows=validated.rows,summary=validated.summary;
 for(const key of ['total','ready','warnings','errors'])$('[data-'+key+']').textContent=summary[key];
 const host=$('#bulk-rows');host.replaceChildren();
 for(const row of rows){
  const tr=host.insertRow(),state=row.errors.length?'error':row.warnings.length?'warn':'ok';
  for(const value of [row.row,row.nombre_completo+' · '+row.rfc,row.departamento,row.role||row.rol,row.clientes_asignados||'Sin asignación'])tr.insertCell().textContent=value;
  const td=tr.insertCell();td.className='bulk-'+state;
  const label=document.createElement('strong');label.textContent=state==='error'?'Error':state==='warn'?'Revisar':'Listo';td.append(label);
  for(const message of [...row.errors,...row.warnings]){const p=document.createElement('small');p.textContent=message;td.append(p);}
 }
 $('#bulk-result').hidden=false;configureCommit();
}
function configureCommit(){
 const update=$('#bulk-policy').value==='update',eligible=validated?.rows.filter(r=>!r.errors.length&&(update||!r.existing_id))||[];
 const admin=eligible.some(r=>r.role==='Administrador');
 $('#bulk-admin-label').hidden=!admin;
 commit.disabled=busy||!eligible.length||(admin&&!$('#bulk-admin').checked);
}
$('#bulk-policy').onchange=configureCommit;$('#bulk-admin').onchange=configureCommit;
preview.onclick=async()=>{if(busy||!selected)return;busy=true;preview.disabled=true;$('#bulk-result').hidden=true;validated=null;
 try{status('Validando archivo…');payload={filename:selected.name,file:await read(selected)};validated=await call('bulk-preview',payload);$('#bulk-admin').checked=false;render();status('Validación finalizada. No se modificó la base de usuarios.');}
 catch(e){status(e.message,true);}finally{busy=false;preview.disabled=!selected;configureCommit();}};
commit.onclick=async()=>{if(busy||!validated||commit.disabled)return;if(!confirm('¿Confirmas la importación de los registros válidos?'))return;busy=true;commit.disabled=preview.disabled=true;
 try{
  const result=await call('bulk-commit',{...payload,fingerprint:validated.fingerprint,duplicate_policy:$('#bulk-policy').value,confirm_admin:$('#bulk-admin').checked});
  reports=result.reports||{};$('#bulk-report-message').textContent=result.created+' altas · '+result.updated+' actualizaciones · '+result.skipped+' omitidos';
  $('#bulk-report').hidden=false;for(const b of root.querySelectorAll('[data-report]'))b.hidden=!reports[b.dataset.report];
  $('#bulk-result').hidden=true;selected=payload=validated=null;file.value='';$('#bulk-filename').textContent='';status('Importación guardada.');root.dispatchEvent(new Event('iam:refresh',{bubbles:true}));
 }catch(e){status(e.message,true);}finally{busy=false;preview.disabled=!selected;configureCommit();}};
for(const b of root.querySelectorAll('[data-report]'))b.onclick=()=>{
 const fmt=b.dataset.report,encoded=reports[fmt];if(!encoded)return;
 const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0)),blob=new Blob([bytes],{type:fmt==='xlsx'?'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':'text/csv;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download='ASIT_DESK_Accesos_iniciales.'+fmt;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);forget();status('Reporte entregado. Las credenciales ya no se muestran.');
};
$('#bulk-forget').onclick=()=>{if(confirm('¿Descartar el reporte de accesos iniciales?'))forget();};
window.addEventListener('pagehide',()=>{reports={};payload=null;});
})();
