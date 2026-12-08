(() => {
'use strict';
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;};
const button=(text,fn,cls)=>{const b=node('button',text,cls);b.type='button';b.addEventListener('click',fn);return b;};
const norm=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const fmt=n=>n==null?'—':new Intl.NumberFormat('es-MX',{maximumFractionDigits:2}).format(n);
const msg=(err,fallback)=>err instanceof Error?err.message:fallback;
const academy=document.querySelector('#academy');
if(academy){
 const canProgress=academy.dataset.canProgress!=='0',canDownload=academy.dataset.canDownload!=='0';
 const $=s=>academy.querySelector(s),all=s=>[...academy.querySelectorAll(s)];
 let data=JSON.parse($('#acad-data').textContent),active=null,lesson=null,video=null,study=0,last=performance.now(),queue=Promise.resolve(),publishing=false;
 const room=$('#acad-classroom'),pub=$('#acad-publish'),csrf=$('#acad-csrf').value;
 function stats(){
  const s=data.summary;
  $('#acad-global').value=s.percent;$('#acad-global-label').textContent=s.percent+'% completado';
  $('#acad-completed').textContent=s.completed;$('#acad-started').textContent=s.started;$('#acad-minutes').textContent=s.minutes+' min';$('#acad-resume').disabled=!s.resume;
 }
 function render(){
  stats();
  const sel=$('#acad-area'),old=sel.value,areas=[...new Set(data.courses.map(c=>c.area))].sort((a,b)=>a.localeCompare(b,'es'));
  sel.replaceChildren(new Option('Todas',''),...areas.map(x=>new Option(x,x)));sel.value=old;if(sel.selectedIndex<0)sel.selectedIndex=0;
  const q=norm($('#acad-search').value),a=sel.value,f=$('#acad-format').value,s=$('#acad-state').value;
  const courses=data.courses.filter(c=>(!a||c.area===a)&&(!f||c.formats.includes(f))&&(!s||s==='mandatory'&&c.mandatory||s==='new'&&!c.started||s==='started'&&c.started&&c.done<c.total||s==='done'&&c.done===c.total)&&norm([c.title,c.area,...c.lessons.map(l=>l.title+' '+l.module)].join(' ')).includes(q));
  const grid=$('#acad-courses');grid.replaceChildren();
  for(const c of courses){
   const card=node('article',null,'acad-course'),top=node('div',null,'acad-course-top');
   top.append(node('span',c.area,'ab-chip'));if(c.mandatory)top.append(node('span','Obligatorio','ab-chip ab-mandatory'));
   const progress=node('progress');progress.max=100;progress.value=c.percent;progress.setAttribute('aria-label','Avance de '+c.title);
   const actions=node('div',null,'ab-actions');
   actions.append(button(c.done===c.total?'Repasar lecciones':c.started?'Continuar aprendiendo':'Iniciar curso',()=>openCourse(c.id), 'ab-primary'));
   if(pub)actions.append(button('Administrar',()=>publish('edit',c)));
   card.append(top,node('h3',c.title),node('p',c.total+' lecciones · '+(c.minutes?c.minutes+' min estimados':'Sin estimación')),progress,node('p',c.done+'/'+c.total+' completadas · '+c.percent+'%'),actions);
   grid.append(card);
  }
  if(!courses.length)grid.append(node('p','No hay cursos que coincidan con los filtros.'));
  $('#acad-count').textContent=courses.length+' cursos';
 }
 for(const id of ['#acad-search','#acad-area','#acad-format','#acad-state'])$(id).addEventListener(id==='#acad-search'?'input':'change',render);
 function syncRoom(){
  if(!active||!lesson)return;
  active=data.courses.find(c=>c.id===active.id)||active;
  lesson=active.lessons.find(l=>l.id===lesson.id)||lesson;
  $('#acad-room-progress').value=active.percent;
  $('#acad-done').disabled=!canProgress||lesson.completed;
  $('#acad-done').textContent=lesson.completed?'Lección completada':'Marcar lección como completada';
  const list=$('#acad-lessons');list.replaceChildren();
  const groups=new Map();
  for(const l of active.lessons){if(!groups.has(l.module))groups.set(l.module,[]);groups.get(l.module).push(l);}
  for(const [module,ls] of groups){
   list.append(node('h4',module));
   for(const l of ls){const b=button((l.completed?'✓ ':l.id===lesson.id?'▶ ':'○ ')+l.title,()=>choose(l.id));b.setAttribute('aria-current',String(l.id===lesson.id));list.append(b);}
  }
 }
 function tick(){
  const now=performance.now(),elapsed=Math.min(2,Math.max(0,(now-last)/1000));last=now;
  if(room.open&&lesson&&!document.hidden&&document.hasFocus()&&(!video||!video.paused&&!video.ended))study+=elapsed;
 }
 function persist(complete=false,keepalive=false){
  if(!lesson||!canProgress)return Promise.resolve();
  tick();
  const id=lesson.id,payload={completed:complete||lesson.completed,seconds_seen:video&&Number.isFinite(video.currentTime)?Math.floor(video.currentTime):lesson.seconds_seen,study_seconds:Math.min(30,Math.floor(study))};
  study=0;
  const send=async()=>{
   const r=await fetch('/api/academia/lecciones/'+id+'/progreso',{method:'POST',credentials:'same-origin',cache:'no-store',keepalive,headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify(payload)});
   const result=await r.json().catch(()=>({error:'No se pudo guardar el avance.'}));
   if(!r.ok)throw Error(result.error||'No se pudo guardar el avance.');
   data=result;render();syncRoom();$('#acad-room-status').textContent=complete?'Lección completada y avance guardado.':'Avance guardado.';
  };
  queue=queue.catch(()=>{}).then(send).catch(e=>{$('#acad-room-status').textContent=e.message;$('#acad-status').textContent=e.message;});
  return queue;
 }
 function choose(id){
  if(lesson){persist();if(video)video.pause();}
  lesson=active.lessons.find(l=>l.id===id);if(!lesson)return;
  study=0;last=performance.now();video=null;const host=$('#acad-media');host.replaceChildren();
  const url='/manuales/'+lesson.id+'/ver',download='/manuales/'+lesson.id+'/descargar';
  if(lesson.format==='video'){
   video=node('video');video.controls=true;video.preload='metadata';video.src=url;video.setAttribute('playsinline','');
   const resume=lesson.seconds_seen,player=video;player.addEventListener('loadedmetadata',()=>{if(video===player&&Number.isFinite(player.duration)&&resume>0&&resume<player.duration)player.currentTime=resume;},{once:true});
   video.addEventListener('pause',()=>{if(room.open&&lesson?.id===id)persist();});host.append(video);
  }else if(lesson.format==='pdf'){
   const frame=node('iframe');frame.title=lesson.title;frame.src=url;host.append(frame);
  }else{
   const card=node('div',null,'office');card.append(node('h3',lesson.title),node('p','Material Office de trabajo. Consulta la vista previa PDF o descarga el original.'));
   const link=node('a','Descargar material','ab-primary');link.href=download;
   const preview=node('a','Ver vista previa');preview.href=url;preview.target='_blank';preview.rel='noopener';
   const a=node('div',null,'ab-actions');if(canDownload)a.append(link);a.append(preview);card.append(a);host.append(card);
  }
  $('#acad-lesson-title').textContent=lesson.title;$('#acad-room-area').textContent=active.area;$('#acad-room-title').textContent=active.title;
  $('#acad-room-status').textContent='';syncRoom();persist();
 }
 function openCourse(id,preferred){
  active=data.courses.find(c=>c.id===id);if(!active)return;
  room.showModal();choose(preferred||active.lessons.find(l=>!l.completed)?.id||active.lessons[0].id);
 }
 function close(){
  if(lesson)persist();if(video)video.pause();
  room.close();$('#acad-media').replaceChildren();active=lesson=video=null;study=0;
 }
 $('#acad-close').onclick=close;room.addEventListener('cancel',e=>{e.preventDefault();close();});
 $('#acad-done').onclick=async()=>{const id=lesson?.id;$('#acad-done').disabled=true;await persist(true);if(lesson?.id===id)$('#acad-done').disabled=lesson.completed;};
 $('#acad-resume').onclick=()=>{const id=data.summary.resume,c=data.courses.find(c=>c.lessons.some(l=>l.id===id));if(c)openCourse(c.id,id);};
 setInterval(tick,1000);setInterval(()=>{if(room.open&&lesson&&!document.hidden)persist();},15000);
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&room.open)persist(false,true);last=performance.now();});
 window.addEventListener('pagehide',()=>{if(room.open&&lesson)persist(false,true);});
 for(const b of all('[data-acad-tab]'))b.onclick=()=>{for(const x of all('[data-acad-tab]'))x.setAttribute('aria-pressed',String(x===b));$('#acad-learning').hidden=b.dataset.acadTab!=='learning';if($('#acad-compliance'))$('#acad-compliance').hidden=b.dataset.acadTab!=='compliance';};
 function publish(kind,c){
  if(!pub)return;
  for(const f of all('[data-publish-form]')){f.hidden=f.dataset.publishForm!==kind;f.reset();}
  const f=$('[data-publish-form="'+kind+'"]');$('#acad-publish-error').textContent='';
  $('#acad-publish-title').textContent=kind==='edit'?'Administrar · '+c.title:kind==='folder'?'Cargar carpeta de curso':'Publicar manual';
  if(kind==='edit'){
   f.action='/manuales/acceso/'+c.id;f.elements.academy_area.value=c.area;if(f.elements.academy_area.selectedIndex<0)f.elements.academy_area.value='Operación general';
   f.elements.academy_minutes.value=c.minutes||10;f.elements.academy_mandatory.checked=c.mandatory;
   f.elements.audience.value=c.shared?'all':'selected';for(const b of f.querySelectorAll('[name^=reader_]'))b.checked=c.readers.includes(Number(b.name.slice(7)));
  }
  pub.showModal();
 }
 if(pub){
  for(const b of all('[data-publish]'))b.onclick=()=>publish(b.dataset.publish);
  $('#acad-publish-close').onclick=()=>{if(!publishing)pub.close();};
  pub.addEventListener('cancel',e=>{if(publishing)e.preventDefault();});
  for(const f of all('[data-publish-form]'))f.addEventListener('submit',async e=>{
   e.preventDefault();if(publishing)return;
   const submit=f.querySelector('[type=submit]'),err=$('#acad-publish-error');err.textContent='';
   if(f.elements.files){
    const files=[...f.elements.files.files];
    if(!files.length||files.length>100||files.reduce((n,x)=>n+x.size,0)>32*1024*1024){err.textContent='Selecciona hasta 100 archivos y 32 MB en total.';return;}
    if(f.elements.paths)f.elements.paths.value=JSON.stringify(files.map(x=>x.webkitRelativePath));
   }
   publishing=true;submit.disabled=true;err.textContent='Guardando material…';
   try{
    const fields=new FormData(f),body=f.enctype==='multipart/form-data'?fields:new URLSearchParams(fields);
    const r=await fetch(f.action,{method:'POST',body,credentials:'same-origin',cache:'no-store'});
    const doc=new DOMParser().parseFromString(await r.text(),'text/html'),fresh=doc.querySelector('#acad-data');
    if(!r.ok||!fresh)throw Error(doc.querySelector('main')?.textContent?.trim().slice(0,280)||'No se pudo publicar; revisa el archivo y tu sesión.');
    data=JSON.parse(fresh.textContent);
    const compliance=doc.querySelector('#acad-compliance-rows');if(compliance&&$('#acad-compliance-rows'))$('#acad-compliance-rows').replaceChildren(...compliance.childNodes);
    render();pub.close();$('#acad-status').textContent='Material y permisos guardados correctamente.';
   }catch(e){err.textContent=msg(e,'No se pudo guardar.');}finally{publishing=false;submit.disabled=false;}
  });
 }
 render();
}
const bi=document.querySelector('#bi');
if(bi){
 const $=s=>bi.querySelector(s),all=s=>[...bi.querySelectorAll(s)];
 let data=JSON.parse($('#bi-data').textContent),filters={...data.filters},page=0,request=0,controller=null,charts={},printTheme=false;
 const fields=all('[data-bi-filter]'),size=50,multi=new Set(['cliente','area','responsable','prioridad','estado','sla','cliente_operativo','clasificacion','solucion','canal','tipo','resolutor','antiguedad','proyecto','asignado','resolutor_id']);
 const filterDialog=$('#bi-filter-dialog'),filterForm=$('#bi-filter-form'),filterOpen=$('#bi-filter-open');
 const values=v=>Array.isArray(v)?v:v?[v]:[];
 function queryParams(){const q=new URLSearchParams();for(const [k,v] of Object.entries(filters))for(const x of values(v))q.append(k,x);return q;}
 const base='/api/reportes/bi-data',exportPath='/reportes/exportar-excel-bi';
 const toneClass=t=>({green:'good',yellow:'warn',red:'bad'})[t]||'';
 const titles={estado:'Estado',cliente:'Cliente al cierre',area:'Área',sla:'Semáforo SLA',drill_date:'Fecha',cliente_operativo:'Cliente operativo',clasificacion:'Clasificación',solucion:'Solución',canal:'Canal',tipo:'Tipo de solicitud',resolutor:'Resolutor',antiguedad:'Antigüedad',proyecto:'Proyecto',asignado:'Responsable actual',resolutor_id:'Resolutor'};
 const clone=x=>JSON.parse(JSON.stringify(x));
 let preferences=clone(data.dashboard.settings),editing=null,expandedChart=null;
 const widgetCatalog=data.dashboard.catalog;
 const friendlyKpis={total:'Incidencias totales',open:'Incidencias activas',resolution:'Resueltas / cerradas (%)',sla:'SLA en verde',mttr:'Tiempo medio de resolución',risk:'Críticas / sin asignar',compliance:'Cumplimiento SLA al cierre',overdue:'Activas vencidas',unassigned:'Activas sin asignar',median:'Mediana de resolución'};
 const kpiLabels=Object.fromEntries([...data.kpis,...(data.visual_kpis||[])].map(k=>[k.key,friendlyKpis[k.key]||k.label]));
 const reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
 const palettes={ocean:['#1677ff','#06b6d4','#8b5cf6','#f59e0b','#10b981','#f43f5e','#64748b'],aurora:['#7c3aed','#14b8a6','#3b82f6','#f472b6','#f59e0b','#22c55e','#64748b'],sunset:['#ea580c','#0ea5e9','#d946ef','#f59e0b','#10b981','#6366f1','#64748b']};
 function palette(){return palettes[preferences.palette]||palettes.ocean;}
 function animations(){return preferences.motion&&!reduced.matches&&!printTheme;}
 function applyLayout(){
   bi.dataset.biTheme=preferences.theme;bi.dataset.biPalette=preferences.palette;bi.dataset.biDensity=preferences.density;bi.dataset.biMotion=animations()?'on':'off';
   for(const w of preferences.widgets){const el=$('[data-bi-widget="'+w.key+'"]');if(!el)continue;el.hidden=!w.visible;el.dataset.biWidth=w.width;$('#bi-widget-grid').append(el);}
 }
 function openDetail(){const d=$('#bi-detail-panel');if(d)d.open=true;}
 const names={green:'Verde',yellow:'Amarillo',red:'Rojo',neutral:'Sin SLA evaluable'};
 function syncFields(){
  for(const field of fields){const key=field.dataset.biFilter;if(field.type==='checkbox')field.checked=values(filters[key]).includes(field.value);else field.value=filters[key]||'';}
 }
 function sync(){
  syncFields();syncQuick();
  const count=[...multi].reduce((n,k)=>n+values(filters[k]).length,0);
  const countLabel=$('#bi-filter-count');countLabel.hidden=!count;countLabel.textContent=String(count);
  $('#bi-period-label').textContent=({created:'Creación',resolved:'Resolución',updated:'Actualización'}[filters.date_basis]||'Creación')+' · '+filters.date_from+' — '+filters.date_to;
  const q=queryParams();
  if($('#bi-export'))$('#bi-export').href=exportPath+'?'+q.toString();
  for(const link of all('[data-bi-delivery]')){const params=new URLSearchParams(q);params.set('entrega',link.dataset.biDelivery);link.href=exportPath+'?'+params.toString();link.removeAttribute('aria-disabled');}
  const url=new URL(location.href);for(const k of Object.keys(filters))url.searchParams.delete(k);for(const [k,v] of q)url.searchParams.append(k,v);history.replaceState(null,'',url);
  const drill=$('#bi-drill');drill.replaceChildren();
  for(const k of [...multi,'drill_date'])for(const v of values(filters[k])){
   const label=k==='cliente'?data.options.clientes.find(x=>x[0]===v)?.[1]||v:k==='responsable'?data.options.responsables.find(x=>x[0]===v)?.[1]||v:k==='sla'?names[v]:k==='resolutor_id'?(data.options.resolver_labels?.[v]||v):v;
   drill.append(button('Filtro: '+(titles[k]||({responsable:'Responsable',prioridad:'Prioridad'})[k])+' · '+label+' ×',()=>{filters[k]=multi.has(k)?values(filters[k]).filter(x=>x!==v):'';if(k==='drill_date')filters.drill_type='';filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();}));
  }
 }
 function kpis(){
  const host=$('#bi-kpis');host.replaceChildren();
  const metrics=[...data.kpis,...(data.visual_kpis||[])];
  for(const key of ['total',...preferences.kpis.filter(k=>k!=='total')]){
   const k=metrics.find(x=>x.key===key);if(!k)continue;
   const card=node('article',null,'ab-card bi-kpi');card.dataset.biKpi=k.key;
   const value=k.value==null?'Sin datos':fmt(k.value)+(['mttr','median'].includes(k.key)?' h':['resolution','sla','compliance'].includes(k.key)?'%':'');
   let label='Sin comparación',tone='';
   if(k.delta!=null){
    const sign=k.delta>0?'+':'',unit=['resolution','sla','compliance'].includes(k.key)?' pp':['mttr','median'].includes(k.key)?' h':'';
    label=sign+fmt(k.delta)+unit+(k.relative!=null?' · '+(k.relative>0?'+':'')+fmt(k.relative)+'%':'')+' vs. anterior';
    if(['resolution','sla','compliance','open','mttr','median','risk','overdue','unassigned'].includes(k.key)&&k.delta!==0){const good=['resolution','sla','compliance'].includes(k.key)?k.delta>0:k.delta<0;tone=good?'good':'bad';}
   }
   const strong=node('strong',value);card.append(node('span',kpiLabels[k.key]||k.label),strong,node('small',label,tone));host.append(card);
   if(animations()&&k.value!=null&&typeof k.value==='number'&&typeof requestAnimationFrame==='function'){
    const start=performance.now(),suffix=value.slice(fmt(k.value).length);
    function frame(now){if(!strong.isConnected)return;const t=Math.min(1,(now-start)/450);strong.textContent=fmt(k.value*(1-Math.pow(1-t,3)))+suffix;if(t<1)requestAnimationFrame(frame);else strong.textContent=value;}requestAnimationFrame(frame);
   }
  }
 }
 function cell(tr,text,cls){const td=tr.insertCell();td.textContent=text;if(cls)td.className=cls;return td;}
 function ranking(){
  const tbody=$('#bi-ranking');tbody.replaceChildren();
  for(const r of data.ranking){const tr=tbody.insertRow(),t=cell(tr,r.name);if(r.area)t.append(node('small',r.area));cell(tr,fmt(r.assigned));cell(tr,fmt(r.resolved));cell(tr,fmt(r.mttr));cell(tr,r.sla==null?'—':fmt(r.sla)+'%',r.sla==null?'':r.sla>=90?'good':r.sla>=70?'warn':'bad');}
  if(!data.ranking.length){const td=tbody.insertRow().insertCell();td.colSpan=5;td.textContent='Sin actividad atribuida en el periodo.';}
 }
 function tickets(){
  const q=norm($('#bi-ticket-search').value),visible=data.tickets.filter(r=>norm(Object.values(r).join(' ')).includes(q));
  const total=visible.length,host=$('#bi-tickets');page=Math.max(0,Math.min(page,Math.ceil(total/size)-1));host.replaceChildren();
  for(const r of visible.slice(page*size,(page+1)*size)){
   const tr=host.insertRow(),first=cell(tr,'');const a=node('a',r.folio);a.href='/incidencias/'+r.id;first.append(a,node('small',r.title));cell(tr,r.operational_client||r.client).append(node('small',r.area));cell(tr,r.state).append(node('small',r.priority));cell(tr,r.sla,toneClass(r.tone));cell(tr,r.assigned).append(node('small',r.resolved_by||'—'));cell(tr,r.classification||'—').append(node('small',r.channel||'—'));cell(tr,r.created||'—').append(node('small',r.resolved?'Resuelto: '+r.resolved+' · '+fmt(r.mttr)+' h':'Antigüedad: '+fmt(r.age_hours)+' h'));
  }
  if(!total){const td=host.insertRow().insertCell();td.colSpan=7;td.textContent='No hay solicitudes con estos filtros.';}
  $('#bi-ticket-count').textContent=total+' de '+data.tickets.length+' tickets · '+data.measured+' con SLA evaluable en la selección';
  $('#bi-detail-scope').textContent=(filters.pivot_selected||filters.pivot_a||filters.pivot_b?'Selección de cruce: '+([filters.pivot_a,filters.pivot_b].filter(Boolean).join(' × ')||'Total del indicador'):'Todas las incidencias de la consulta')+(q?' · Búsqueda visual; Excel conserva la selección completa.':'');
  $('#bi-page').textContent=(total?page+1:0)+' / '+Math.ceil(total/size);
  $('#bi-prev').disabled=page===0;$('#bi-next').disabled=(page+1)*size>=total;
 }
 $('#bi-ticket-search').addEventListener('input',()=>{page=0;tickets();});
 $('#bi-prev').onclick=()=>{page--;tickets();};$('#bi-next').onclick=()=>{page++;tickets();};
 function chartSource(key){return data.charts[key]||data.visual_charts?.[key]||{labels:[],values:[]};}
 function selectChart(key,i,j=0){
  const c=chartSource(key);if(i<0||i>=c.labels.length)return;
  filters.pivot_a=filters.pivot_b=filters.pivot_selected='';
  if(key==='states')filters.estado=[c.labels[i]];
  else if(key==='clients'){filters.cliente=[c.ids[i]];filters.date_basis='resolved';filters.drill_date=filters.drill_type='';}
  else if(key==='sla'){filters.area=[c.labels[i]];filters.sla=[['green','yellow','red','neutral'][j]];}
  else if(key==='trend'){filters.drill_date=c.labels[i];filters.drill_type=j===1?'resolved':'created';}
  else if(key==='agents'){filters.resolutor_id=[c.ids[i]];const terminal=['Resuelta','Cerrada'];const existing=values(filters.estado);filters.estado=existing.length?existing.filter(s=>terminal.includes(s)):terminal;if(!filters.estado.length)filters.estado=terminal;}
  else if(key==='areas'){filters.area=[c.labels[i]];const chosen=j===0?['Resuelta','Cerrada']:['Nueva','En atención','En espera','Escalada'];const existing=values(filters.estado);filters.estado=existing.length?existing.filter(s=>chosen.includes(s)):chosen;if(!filters.estado.length)filters.estado=chosen;}
  else {
    const field={priorities:'prioridad',operational:'cliente_operativo',classifications:'clasificacion',channels:'canal',aging:'antiguedad',workload:'asignado'}[key];
    if(!field)return;
    filters[field]=[c.labels[i]];
    if(key==='workload'||key==='aging'){
      const active=['Nueva','En atención','En espera','Escalada'];
      const selected=values(filters.estado);
      filters.estado=selected.length?selected.filter(x=>active.includes(x)):active;
      if(!filters.estado.length)filters.estado=active;
    }
  }
  if($('#bi-expanded-dialog').open)$('#bi-expanded-dialog').close();openDetail();load();
 }
 function graphData(key,kind){
   const c=chartSource(key),colors=palette(),type=kind,datasets=[];
   if(key==='trend'){
     for(const [i,label,vals] of [[0,'Creadas',c.created],[1,'Resueltas',c.resolved]])datasets.push({label,data:vals,borderColor:colors[i===0?0:4],backgroundColor:ctx=>{
       if(type!=='line')return colors[i===0?0:4];const chart=ctx.chart,area=chart.chartArea;if(!area)return colors[i===0?0:4]+'30';
       const g=chart.ctx.createLinearGradient(0,area.top,0,area.bottom);g.addColorStop(0,colors[i===0?0:4]+'65');g.addColorStop(1,colors[i===0?0:4]+'05');return g;},fill:type==='line',tension:.36,borderWidth:2.7,pointRadius:2,pointHoverRadius:6,borderRadius:6});
   }else if(key==='areas'){
     datasets.push({label:'Resueltas / cerradas',data:c.closed||[],backgroundColor:'#059669',borderRadius:4},{label:'Activas',data:c.active||[],backgroundColor:'#f59e0b',borderRadius:4});
   }else if(key==='sla')for(const [i,t] of ['green','yellow','red','neutral'].entries())datasets.push({label:names[t],data:c[t],backgroundColor:['#16a34a','#eab308','#e11d48','#64748b'][i],borderRadius:4});
   else {
     const semantic=key==='operational'||key==='clients'?c.labels.map(l=>data.options.colors?.clients?.[l]||'#64748b'):key==='priorities'?c.labels.map(l=>({'Crítica':'#e11d48','Alta':'#f59e0b','Media':'#2563eb','Baja':'#10b981'}[l]||'#64748b')):c.labels.map((_,i)=>colors[i%colors.length]);
     datasets.push({label:'Incidencias',data:c.values,backgroundColor:semantic,borderWidth:0,borderRadius:type==='bar'?7:0,hoverOffset:7});
   }
   return {type,data:{labels:c.labels,datasets}};
 }
 function chartOptions(key,type,animate){
   const light=printTheme||preferences.theme==='light',fg=light?'#334155':'#dbeafe',grid=light?'#e2e8f0':'#29415d',radial=['pie','doughnut'].includes(type);
   const horizontal=type==='bar'&&['clients','operational','classifications','workload','aging','agents','areas'].includes(key);
   const options={responsive:true,maintainAspectRatio:false,animation:animate&&animations()?{duration:650,easing:'easeOutQuart'}:false,color:fg,
     interaction:{mode:'nearest',intersect:true},
     plugins:{legend:{position:radial?'bottom':'top',labels:{color:fg,boxWidth:9,boxHeight:9,usePointStyle:true,padding:12},display:radial||['trend','sla','areas'].includes(key)},tooltip:{backgroundColor:'#142a47',padding:12,cornerRadius:8}},
     onHover:(e,items)=>{if(e.native?.target)e.native.target.style.cursor=items.length?'pointer':'default';},
     onClick:(e,items)=>{if(items.length)selectChart(key,items[0].index,items[0].datasetIndex);}};
   if(radial){if(type==='doughnut')options.cutout='68%';options.plugins.legend.display=false;}
   else{const stacked=key==='sla'||key==='areas';options.indexAxis=horizontal?'y':'x';options.scales={x:{ticks:{color:fg,maxTicksLimit:key==='trend'?8:undefined,precision:0},grid:{color:horizontal?grid:'transparent'},stacked,beginAtZero:horizontal},y:{ticks:{color:fg,precision:0},grid:{color:horizontal?'transparent':grid},stacked,beginAtZero:!horizontal}};}
   options.layout={padding:{top:18,right:horizontal?38:10,left:8,bottom:5}};
   options.plugins.asitBIValueLabels={enabled:true,stacked:key==='sla'||key==='areas',foreground:light?'#142a47':'#f1f5f9',background:light?'#ffffffed':'#14253ded'};
   options.plugins.tooltip.callbacks={label:ctx=>{
     const v=Number(ctx.raw),label=radial?ctx.label:ctx.dataset.label;
     if(radial){const total=ctx.dataset.data.reduce((s,n)=>s+Number(n),0);return label+': '+fmt(v)+(total?' ('+fmt(v*100/total)+'%)':'');}
     return label+': '+fmt(v);
   }};
   if(!radial){const axis=horizontal?'x':'y';options.scales[axis].grace='15%';}
   return options;
 }
 function graphValues(key,config){
   const host=$('#bi-values-'+key);if(!host)return;
   host.replaceChildren();
   const radial=['pie','doughnut'].includes(config.type),source=chartSource(key);
   if(key==='areas'){
     for(const a of source.performance||[]){
       const card=node('div',null,'bi-area-performance'),heading=button(a.label,()=>{filters.area=[a.label];filters.pivot_a=filters.pivot_b=filters.pivot_selected='';openDetail();load();});
       heading.className='bi-area-link';const dot=node('span',null,'bi-filter-dot');dot.style.backgroundColor=data.options.colors?.areas?.[a.label]||'#64748b';heading.prepend(dot);
       card.append(heading,node('strong',fmt(a.total)+' incidencias'));
       for(const [label,value] of [['Resueltas / cerradas',a.closed],['Activas',a.active],['Vencidas',a.overdue],['Sin asignar',a.unassigned],['SLA de cierre',a.sla==null?'Sin datos':fmt(a.sla)+'% · '+a.evaluated+' evaluables'],['Tiempo medio',a.mttr==null?'Sin datos':fmt(a.mttr)+' h · '+a.time_sample+' casos']]){
         const line=node('div',null,'bi-area-line');line.append(node('span',label),node('b',String(value)));card.append(line);
       }
       if(a.overdue||a.unassigned)card.append(node('small','Oportunidad: revisar '+[a.overdue?'vencidas':'',a.unassigned?'sin asignar':''].filter(Boolean).join(' y ')+'.','bi-area-alert'));
       host.append(card);
     }
     return;
   }
   if(!radial&&key!=='sla')return;
   if(radial){
     const numbers=config.data.datasets[0].data,total=numbers.reduce((s,n)=>s+Number(n),0);
     config.data.labels.forEach((label,i)=>{
       const n=Number(numbers[i]);if(!n)return;
       const item=button('',()=>selectChart(key,i,0));item.className='bi-value-chip';
       const dot=node('span',null,'bi-value-dot');dot.dataset.biColor=String(i%7);
       if(key==='operational'||key==='clients')dot.style.backgroundColor=data.options.colors?.clients?.[label]||'#64748b';
       if(key==='priorities')dot.dataset.biPriority=({'Crítica':'critical','Alta':'high','Media':'medium','Baja':'low'}[label]||'other');
       item.append(dot,node('span',label),node('strong',fmt(n)+' · '+fmt(total?n*100/total:0)+'%'));host.append(item);
     });
     if(!total)host.append(node('small','Sin incidencias para mostrar.'));
   }else{
     source.labels.forEach((label,i)=>{
       const g=Number(source.green[i]||0),y=Number(source.yellow[i]||0),r=Number(source.red[i]||0),u=Number(source.neutral[i]||0),n=g+y+r;
       const item=node('div',null,'bi-sla-value');item.append(node('span',label),node('strong',n?fmt(g*100/n)+'% en verde':'Sin SLA evaluable'),node('small',n+' evaluables · '+u+' sin SLA'));host.append(item);
     });
   }
 }
 function graphs(animate=true){
   applyLayout();
   for(const w of preferences.widgets){
    const key=w.key,alt=$('#bi-alt-'+key),box=$('#bi-box-'+key);if(!alt||!box)continue;
    if(charts[key]){charts[key].destroy();delete charts[key];}
    if(!w.visible)continue;
    const config=graphData(key,w.type),source=chartSource(key);alt.replaceChildren();graphValues(key,config);
    const meta=$('#bi-meta-'+key);
    if(meta)meta.textContent=source.omitted?source.population+' incidencias · '+source.omitted+' grupos adicionales (ajusta filtros)':'';
    const table=node('table',null,'ab-table'),head=table.createTHead().insertRow();head.append(node('th','Grupo'));
    for(const d of config.data.datasets)head.append(node('th',d.label));
    const body=table.createTBody();
    config.data.labels.forEach((label,i)=>{const tr=body.insertRow();cell(tr,label);config.data.datasets.forEach((d,j)=>{const td=tr.insertCell();td.append(button(String(d.data[i]),()=>selectChart(key,i,j)));});});
    alt.append(table);
    if(!window.Chart){box.hidden=true;alt.parentElement.open=true;continue;}
    box.hidden=false;
    charts[key]=new Chart($('#bi-chart-'+key),{...config,plugins:window.ASITBIValueLabels?[window.ASITBIValueLabels]:[],options:chartOptions(key,w.type,animate)});
   }
 }
 function openExpanded(key){
   const w=preferences.widgets.find(x=>x.key===key);if(!w||!window.Chart)return;
   if(expandedChart)expandedChart.destroy();
   $('#bi-expanded-title').textContent=widgetCatalog[key].label;
   $('#bi-expanded-dialog').showModal();
   expandedChart=new Chart($('#bi-expanded-canvas'),{...graphData(key,w.type),plugins:window.ASITBIValueLabels?[window.ASITBIValueLabels]:[],options:chartOptions(key,w.type,true)});
 }
 for(const el of all('[data-bi-expand]'))el.onclick=()=>openExpanded(el.dataset.biExpand);
 $('#bi-expanded-close').onclick=()=>$('#bi-expanded-dialog').close();
 $('#bi-expanded-dialog').addEventListener('close',()=>{if(expandedChart){expandedChart.destroy();expandedChart=null;}});
 function explorerView(){
  const exp=data.explorer;if(!exp)return;
  const matrix=exp.matrix,host=$('#bi-pivot-table');
  for(const [id,k] of [['#bi-pivot-row','pivot_row'],['#bi-pivot-col','pivot_col'],['#bi-pivot-metric','pivot_metric']])$(id).value=filters[k];
  host.replaceChildren();
  $('#bi-pivot-status').textContent=matrix.limited?'El cruce supera 60 filas o 40 columnas. Reduce filtros o cambia dimensiones. No se han omitido grupos silenciosamente.':matrix.count+' incidencias · '+matrix.metric_label+' · Total: '+fmt(matrix.total);
  $('#bi-pivot-clear').hidden=!(filters.pivot_a||filters.pivot_b||filters.pivot_selected);
  if(!matrix.limited){
    const table=node('table',null,'ab-table bi-cross-table'),head=table.createTHead().insertRow();
    head.append(node('th',matrix.row_label+' / '+matrix.col_label));for(const y of matrix.columns)head.append(node('th',y));head.append(node('th','Total'));
    const body=table.createTBody();
    function drillCell(tr,value,count,a,b){
      const td=tr.insertCell();
      if(!count){td.textContent=fmt(value);return;}
      const btn=button(fmt(value),()=>{filters.pivot_a=a;filters.pivot_b=b;filters.pivot_selected='1';openDetail();load();});
      btn.setAttribute('aria-label',[a,b].filter(Boolean).join(' / ')+': '+fmt(value)+' · '+count+' incidencias');
      if(filters.pivot_selected&&filters.pivot_a===a&&filters.pivot_b===b)btn.setAttribute('aria-pressed','true');
      td.append(btn,node('small',count+' folios'));
    }
    for(const r of matrix.rows){const tr=body.insertRow();tr.append(node('th',r.label));r.cells.forEach((v,i)=>drillCell(tr,v.value,v.count,r.label,matrix.columns[i]));drillCell(tr,r.total,r.count,r.label,'');}
    const total=body.insertRow();total.append(node('th','Total'));matrix.column_totals.forEach((v,i)=>drillCell(total,v.value,v.count,'',matrix.columns[i]));drillCell(total,matrix.total,matrix.contributing_count??matrix.count,'','');
    host.append(table);
  }
  const summary=$('#bi-ops-summary');summary.replaceChildren();
  for(const item of exp.summary){const card=node('article',null,'bi-ops-item');card.append(node('span',item.label),node('strong',fmt(item.value)));summary.append(card);}
  const quality=exp.quality;$('#bi-quality').textContent='Calidad de datos: '+quality.without_client+' sin cliente identificado · '+quality.without_classification+' sin clasificación · '+quality.without_sla+' sin SLA evaluable · '+quality.without_resolution_date+' cierres sin fecha registrada.';
 }
 function applyPivot(a,b,m){
   if(a===b){$('#bi-pivot-status').textContent='Selecciona dimensiones diferentes para filas y columnas.';return;}
   Object.assign(filters,{pivot_row:a,pivot_col:b,pivot_metric:m,pivot_a:'',pivot_b:'',pivot_selected:''});load();
 }
 $('#bi-pivot-apply').onclick=()=>applyPivot($('#bi-pivot-row').value,$('#bi-pivot-col').value,$('#bi-pivot-metric').value);
 $('#bi-pivot-clear').onclick=()=>{filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();};
 for(const b of all('[data-bi-preset]'))b.onclick=()=>applyPivot(...b.dataset.biPreset.split(','));
 function insights(){
   const host=$('#bi-insights');host.replaceChildren();
   const allMetrics=[...data.kpis,...(data.visual_kpis||[])],metric=k=>allMetrics.find(x=>x.key===k);
   const active=metric('open'),overdue=metric('overdue'),sla=metric('compliance');
   const notes=[];
   const client=data.visual_charts?.operational,agents=data.visual_charts?.agents,areas=data.visual_charts?.areas?.performance||[];
   if(client?.values?.[0])notes.push('Mayor volumen: '+client.labels[0]+' ('+fmt(client.values[0])+').');
   if(agents?.values?.length){const i=agents.ids.findIndex(id=>id!=='0');if(i>=0)notes.push('Más resoluciones atribuidas: '+agents.labels[i]+' ('+fmt(agents.values[i])+').');}
   const opportunity=[...areas].sort((a,b)=>b.overdue-a.overdue||b.unassigned-a.unassigned||b.active-a.active)[0];
   if(opportunity&&(opportunity.overdue||opportunity.unassigned))notes.push('Revisar '+opportunity.label+': '+opportunity.overdue+' vencidas y '+opportunity.unassigned+' sin asignar.');
   if(active?.value!=null)notes.push(fmt(active.value)+' incidencias activas'+(active.delta!=null&&active.delta!==0?' ('+(active.delta>0?'+':'')+fmt(active.delta)+' vs. periodo anterior)':'')+'.');
   if(overdue?.value!=null)notes.push(fmt(overdue.value)+' activas con SLA vencido.');
   if(sla?.value!=null)notes.push('SLA de cierre: '+fmt(sla.value)+'% de los casos evaluables.');
   else if(sla)notes.push('No hay cierres con SLA evaluable.');
   if(notes.length){host.append(node('strong','Lectura rápida'),node('span',notes.join(' ')));}
   host.hidden=!notes.length;
 }
 for(const link of all('[data-bi-detail-link]'))link.addEventListener('click',openDetail);
 function render(){applyLayout();sync();kpis();ranking();tickets();graphs();explorerView();insights();$('#bi-status').textContent=(data.unknown_creation?data.unknown_creation+' solicitudes sin fecha de creación registrada. ':'')+(data.unknown_mttr?data.unknown_mttr+' resoluciones sin fechas suficientes para MTTR.':'');}
 async function load(){
  const id=++request;controller?.abort();controller=new AbortController();
  const q=queryParams();
  $('#bi-status').textContent='Actualizando indicadores…';$('#bi-export')?.setAttribute('aria-disabled','true');$('#bi-export')?.removeAttribute('href');for(const link of all('[data-bi-delivery]')){link.removeAttribute('href');link.setAttribute('aria-disabled','true');}
  try{
   const r=await fetch(base+'?'+q,{signal:controller.signal,credentials:'same-origin',cache:'no-store'});
   const result=await r.json().catch(()=>({error:'Sesión vencida o respuesta inválida.'}));
   if(id!==request)return;
   if(!r.ok)throw Error(result.error||'No se pudieron cargar los reportes.');
   data=result;filters={...data.filters};page=0;render();
  }catch(e){if(id===request&&e.name!=='AbortError'){filters={...data.filters};sync();$('#bi-status').textContent=e.message;}}
  finally{if(id===request)$('#bi-export')?.removeAttribute('aria-disabled');}
 }
 filterOpen.onclick=()=>{syncFields();filterDialog.showModal();filterOpen.setAttribute('aria-expanded','true');};
 filterDialog.addEventListener('close',()=>{filterOpen.setAttribute('aria-expanded','false');filterOpen.focus();});
 $('#bi-filter-close').onclick=$('#bi-filter-cancel').onclick=()=>filterDialog.close();
 for(const group of all('[data-bi-group]')){
  for(const action of group.querySelectorAll('[data-bi-all],[data-bi-none]'))action.onclick=()=>{for(const box of group.querySelectorAll('input[type=checkbox]'))box.checked=action.hasAttribute('data-bi-all');};
 }
 filterForm.addEventListener('submit',e=>{
  e.preventDefault();
  if(!filterForm.reportValidity())return;
  for(const k of multi)filters[k]=fields.filter(f=>f.dataset.biFilter===k&&f.checked).map(f=>f.value);
  for(const f of fields)if(!multi.has(f.dataset.biFilter))filters[f.dataset.biFilter]=f.value;
  filters.drill_date=filters.drill_type=filters.pivot_a=filters.pivot_b=filters.pivot_selected='';filterDialog.close();load();
 });
 const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
 function period(kind){
  const [y,m,d]=(data.today||data.filters.date_to).split('-').map(Number),end=new Date(y,m-1,d),start=new Date(end);
  if(kind==='7')start.setDate(start.getDate()-6);else if(kind==='month')start.setDate(1);else start.setMonth(Math.floor(start.getMonth()/3)*3,1);
  fields.find(f=>f.dataset.biFilter==='date_from').value=iso(start);fields.find(f=>f.dataset.biFilter==='date_to').value=iso(end);
 }
 for(const b of all('[data-period]'))b.onclick=()=>period(b.dataset.period);
 $('#bi-reset').onclick=()=>{for(const field of fields)if(field.type==='checkbox')field.checked=false;else if(field.dataset.biFilter==='date_basis')field.value='created';period('month');};
 if($('#bi-print'))$('#bi-print').onclick=()=>window.print();
 // One discreet calendar field with a single range; native date inputs are an accessible alternative.
 let calendarMonth=filters.date_from.slice(0,7),calendarPickingEnd=false;
 const displayDate=s=>s?s.split('-').reverse().join('/'):'';
 const calendar=$('#bi-date-popup'),dateStart=$('[data-bi-quick="date_from"]'),dateEnd=$('[data-bi-quick="date_to"]');
 function calendarRender(){
   const [year,month]=calendarMonth.split('-').map(Number),first=new Date(year,month-1,1),last=new Date(year,month,0).getDate();
   const grid=$('#bi-calendar-grid');grid.replaceChildren();$('#bi-month-name').textContent=first.toLocaleDateString('es-MX',{month:'long',year:'numeric'});
   for(const w of ['L','M','M','J','V','S','D'])grid.append(node('small',w));
   for(let i=0;i<(first.getDay()+6)%7;i++)grid.append(node('span',''));
   for(let d=1;d<=last;d++){
     const value=calendarMonth+'-'+String(d).padStart(2,'0'),el=button(String(d),()=>{
       if(!calendarPickingEnd){dateStart.value=value;dateEnd.value=value;calendarPickingEnd=true;}
       else{if(value<dateStart.value){dateEnd.value=dateStart.value;dateStart.value=value;}else dateEnd.value=value;calendarPickingEnd=false;}
       calendarRender();
     });
     el.dataset.date=value;el.disabled=value>data.today;el.setAttribute('aria-label',displayDate(value));
     if(value===dateStart.value||value===dateEnd.value)el.dataset.selected='true';
     else if(value>dateStart.value&&value<dateEnd.value)el.dataset.inRange='true';
     grid.append(el);
   }
   $('#bi-date-hint').textContent=calendarPickingEnd?'Selecciona la fecha final.':'Selecciona la fecha inicial y la final.';
   $('#bi-month-next').disabled=calendarMonth>=data.today.slice(0,7);
 }
 function moveMonth(delta){const [y,m]=calendarMonth.split('-').map(Number);calendarMonth=iso(new Date(y,m-1+delta,1)).slice(0,7);calendarRender();}
 $('#bi-month-prev').onclick=()=>moveMonth(-1);$('#bi-month-next').onclick=()=>moveMonth(1);
 for(const field of [dateStart,dateEnd])field.addEventListener('change',()=>{if(field.value){calendarMonth=field.value.slice(0,7);calendarPickingEnd=false;calendarRender();}});
 calendar.addEventListener('toggle',()=>{if(calendar.open){calendarPickingEnd=false;calendarRender();}});
 $('#bi-date-apply').onclick=()=>{if(dateStart.value&&dateEnd.value&&dateStart.value<=dateEnd.value&&dateEnd.value<=data.today){calendar.open=false;$('#bi-quick-apply').click();}else $('#bi-date-hint').textContent='Selecciona un rango válido.';};
 for(const popup of all('.bi-field-popup,.bi-export-menu')){
   popup.addEventListener('toggle',()=>{if(popup.open)for(const other of all('.bi-field-popup,.bi-export-menu'))if(other!==popup)other.open=false;});
   popup.addEventListener('keydown',e=>{if(e.key==='Escape'){popup.open=false;popup.querySelector('summary').focus();}});
 }
 document.addEventListener('click',e=>{for(const popup of all('.bi-field-popup,.bi-export-menu'))if(popup.open&&!popup.contains(e.target))popup.open=false;});
 // Quick filters retain all other advanced selections until explicitly cleared.
 function syncQuick(){
   const choices={cliente_operativo:(data.options.advanced?.cliente_operativo||[]).map(x=>[x,x]),area:data.options.areas.map(x=>[x,x]),prioridad:data.options.prioridades.map(x=>[x,x]),estado:data.charts.states.labels.map(x=>[x,x]),responsable:data.options.responsables};
   for(const el of all('[data-bi-quick]')){
     const key=el.dataset.biQuick;
     if(!multi.has(key)){el.value=filters[key]||'';continue;}
     const selected=values(filters[key]);
     el.replaceChildren(new Option('Todos',''),...choices[key].map(([v,l])=>new Option(l,v)));
     if(selected.length>1){const option=new Option(selected.length+' seleccionados','__multi__');option.disabled=true;el.append(option);el.value='__multi__';}
     else if(selected.length){if(!Array.from(el.options).some(o=>o.value===selected[0]))el.append(new Option(selected[0],selected[0]));el.value=selected[0];}
     const popup=$('[data-bi-color-popup="'+key+'"]');
     if(popup){
       const colors=data.options.colors?.[key==='area'?'areas':'clients']||{};
       const list=popup.querySelector('[data-bi-choices]'),selectedLabel=popup.querySelector('[data-bi-selected]'),selectedDot=popup.querySelector('.bi-field-selected .bi-filter-dot');
       selectedLabel.textContent=selected.length>1?selected.length+' seleccionados':selected[0]||'Todos';selectedDot.hidden=selected.length!==1;selectedDot.style.backgroundColor=colors[selected[0]]||'#64748b';
       list.replaceChildren();
       for(const [v,label] of [['','Todos'],...choices[key]]){
         const btn=button(label,()=>{el.value=v;popup.open=false;$('#bi-quick-apply').click();});btn.className='bi-color-choice';btn.setAttribute('aria-pressed',String(v===el.value));btn.dataset.biChoice=v;
         const dot=node('span',null,'bi-filter-dot');dot.style.backgroundColor=colors[v]||'#94a3b8';btn.prepend(dot);list.append(btn);
       }
     }
   }
   $('#bi-range-label').textContent=displayDate(filters.date_from)+' – '+displayDate(filters.date_to);
   calendarMonth=filters.date_from.slice(0,7);calendarPickingEnd=false;calendarRender();
 }
 $('#bi-quick-apply').onclick=()=>{
   const start=$('[data-bi-quick="date_from"]').value,end=$('[data-bi-quick="date_to"]').value;
   if(!start||!end||start>end||end>data.today||Date.parse(end)-Date.parse(start)>366*86400000){$('#bi-status').textContent='Selecciona un periodo válido de hasta 367 días, sin fechas futuras.';return;}
   for(const el of all('[data-bi-quick]')){
     const key=el.dataset.biQuick;
     if(multi.has(key)){if(el.value!=='__multi__')filters[key]=el.value?[el.value]:[];}
     else filters[key]=el.value;
   }
   filters.drill_date=filters.drill_type=filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();
 };
 for(const el of all('[data-bi-quick-period]'))el.onclick=()=>{period(el.dataset.biQuickPeriod);for(const k of ['date_from','date_to'])$('[data-bi-quick="'+k+'"]').value=fields.find(f=>f.dataset.biFilter===k).value;calendarMonth=dateStart.value.slice(0,7);calendarPickingEnd=false;calendarRender();};
 $('#bi-quick-reset').onclick=()=>{for(const k of multi)filters[k]=[];period('month');for(const k of ['date_from','date_to'])filters[k]=fields.find(f=>f.dataset.biFilter===k).value;filters.date_basis='created';filters.drill_date=filters.drill_type=filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();};
 $('#bi-refresh').onclick=()=>load();
 // Accessible controls for reordering are usable on touch and keyboard.
 const custom=$('#bi-custom-dialog'),error=$('#bi-custom-error');
 function customRender(){
   $('#bi-palette').value=editing.palette;$('#bi-theme').value=editing.theme;$('#bi-density').value=editing.density;$('#bi-motion').checked=editing.motion;
   const kh=$('#bi-custom-kpis');kh.replaceChildren();
   for(const [key,label] of Object.entries(kpiLabels)){
     const el=node('label',null,'bi-check'),check=node('input');check.type='checkbox';check.checked=key==='total'||editing.kpis.includes(key);check.disabled=key==='total';check.addEventListener('change',()=>{editing.kpis=check.checked?[...editing.kpis,key]:editing.kpis.filter(x=>x!==key);});el.append(check,node('span',label));kh.append(el);
   }
   const host=$('#bi-custom-widgets');host.replaceChildren();
   editing.widgets.forEach((w,i)=>{
     const row=node('div',null,'bi-custom-widget'),vis=node('label',null,'bi-check'),check=node('input');check.type='checkbox';check.checked=w.visible;check.onchange=()=>w.visible=check.checked;vis.append(check,node('span',widgetCatalog[w.key].label));
     const select=node('select');select.setAttribute('aria-label','Tipo de gráfica: '+widgetCatalog[w.key].label);for(const v of widgetCatalog[w.key].types)select.append(new Option({line:'Línea',bar:'Barras',doughnut:'Anillo',pie:'Circular'}[v],v));select.value=w.type;select.onchange=()=>w.type=select.value;
     const width=node('select');width.setAttribute('aria-label','Tamaño: '+widgetCatalog[w.key].label);for(const [v,l] of [['small','Compacta'],['normal','Normal'],['wide','Ancha'],['full','Completa']])width.append(new Option(l,v));width.value=w.width;width.onchange=()=>w.width=width.value;
     const reorder=node('div',null,'bi-custom-reorder');
     for(const [step,label,symbol] of [[-1,'Subir','↑'],[1,'Bajar','↓']]){
       const move=button(symbol,()=>{captureSettings();const next=i+step;[editing.widgets[i],editing.widgets[next]]=[editing.widgets[next],editing.widgets[i]];customRender();});move.setAttribute('aria-label',label+' '+widgetCatalog[w.key].label);move.disabled=i+step<0||i+step>=editing.widgets.length;reorder.append(move);
     }
     row.append(vis,select,width,reorder);host.append(row);
   });
 }
 function captureSettings(){editing.palette=$('#bi-palette').value;editing.theme=$('#bi-theme').value;editing.density=$('#bi-density').value;editing.motion=$('#bi-motion').checked;}
 $('#bi-customize').onclick=()=>{editing=clone(preferences);error.textContent='';customRender();custom.showModal();};
 $('#bi-custom-close').onclick=$('#bi-custom-cancel').onclick=()=>custom.close();
 $('#bi-custom-reset').onclick=()=>{editing=clone(data.dashboard.defaults);error.textContent='';customRender();};
 custom.querySelector('form').addEventListener('submit',async e=>{
   e.preventDefault();captureSettings();editing.kpis=['total',...editing.kpis.filter(k=>k!=='total')];error.textContent='';
   if(!editing.widgets.some(w=>w.visible)||!editing.kpis.length){error.textContent='Conserva al menos una gráfica y un indicador.';return;}
   const save=$('#bi-custom-save');save.disabled=true;
   try{
     const response=await fetch('/api/reportes/preferencias',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':$('#bi-dashboard-csrf').value},body:JSON.stringify({settings:editing})});
     const result=await response.json();if(!response.ok||!result.settings)throw Error(result.error||'No se pudo guardar el tablero.');
     preferences=clone(result.settings);data.dashboard.settings=clone(preferences);custom.close();render();
   }catch(e){error.textContent=e.message||'No se pudo guardar el tablero.';}finally{save.disabled=false;}
 });
 window.addEventListener('beforeprint',()=>{printTheme=true;graphs(false);});window.addEventListener('afterprint',()=>{printTheme=false;graphs(false);});
 reduced.addEventListener?.('change',()=>graphs(false));
 render();
}
})();
