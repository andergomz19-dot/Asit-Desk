(() => {
'use strict';
const form=document.querySelector('#new-incident'),source=document.querySelector('#new-assignment-data');
if(!form||!source)return;
const {directory,kinds,allowAssign=true}=JSON.parse(source.textContent);
const project=form.elements.project,area=form.elements.area,assignee=form.elements.assignee,kind=form.elements.kind;
const status=document.querySelector('#new-assignment-status'),sla=document.querySelector('#new-sla-status');
const normal=s=>String(s||'').trim().toLowerCase().replace(/^atención a clientes \(cat\)$/,'cat');
function describe(){
 const c=kinds.find(x=>x.code===kind.value);
 sla.textContent=c?(c.duration>0?'SLA objetivo: '+c.duration+' '+c.unit+'. Inicia al registrar.':'Clasificación documental, sin SLA.'):(area.value?'Sin clasificación inicial. Se aplicará SLA de área solo cuando su política sea inequívoca.':'');
}
function update(){
 const oldAssignee=assignee.value,oldKind=kind.value;
 const people=allowAssign?(directory.users[area.value]||[]).filter(u=>u.project===project.value):[];
 assignee.replaceChildren(new Option('Sin asignar',''),...people.map(u=>new Option(u.name+' · '+(directory.labels[u.presence]||'Desconectado'),u.id)));
 assignee.disabled=!allowAssign||!area.value||!people.length;
 if(people.some(u=>u.id===oldAssignee))assignee.value=oldAssignee;
 status.textContent=!area.value?'Selecciona un área para consultar responsables.':!people.length?'No hay usuarios activos de esta área con acceso al proyecto. Puedes registrar sin responsable.':people.length+' responsables disponibles. Los usuarios desconectados también pueden recibir incidencias.';
 const options=kinds.filter(c=>(c.project===null||String(c.project)===project.value)&&c.areas.some(a=>normal(a)===normal(area.value)));
 kind.replaceChildren(new Option('Sin clasificación',''),...options.map(c=>new Option((c.subarea?c.subarea+' · ':'')+c.name,c.code)));
 kind.disabled=!area.value||!options.length;
 if(options.some(c=>c.code===oldKind))kind.value=oldKind;
 describe();
}
project.addEventListener('change',update);area.addEventListener('change',update);kind.addEventListener('change',describe);
update();
})();
