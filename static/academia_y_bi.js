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
 const fields=all('[data-bi-filter]'),size=50,multi=new Set(['cliente','area','responsable','prioridad','estado','sla','cliente_operativo','clasificacion','solucion','canal','tipo','resolutor','antiguedad','proyecto','asignado']);
 const filterDialog=$('#bi-filter-dialog'),filterForm=$('#bi-filter-form'),filterOpen=$('#bi-filter-open');
 const calendar=$('#bi-calendar-dialog'),calendarOpen=$('#bi-calendar-open'),calendarForm=$('#bi-calendar-form'),calendarFrom=$('#bi-calendar-from'),calendarTo=$('#bi-calendar-to');
 const REFRESH_MS=120000;
 const values=v=>Array.isArray(v)?v:v?[v]:[];
 function queryParams(){const q=new URLSearchParams();for(const [k,v] of Object.entries(filters))for(const x of values(v))q.append(k,x);return q;}
 const base='/api/reportes/bi-data',exportPath='/reportes/exportar-excel-bi';
 const toneClass=t=>({green:'good',yellow:'warn',red:'bad'})[t]||'';
 const titles={estado:'Estado',cliente:'Cliente al cierre',area:'Área',sla:'Cumplimiento de plazos',drill_date:'Fecha',cliente_operativo:'Cliente identificado',clasificacion:'Clasificación',solucion:'Solución',canal:'Canal',tipo:'Tipo de solicitud',resolutor:'Quién resolvió',antiguedad:'Antigüedad',proyecto:'Proyecto',asignado:'Responsable actual'};
 const clone=x=>JSON.parse(JSON.stringify(x));
 let preferences=clone(data.dashboard.settings),editing=null,expandedChart=null;
 const widgetCatalog=data.dashboard.catalog;
 const kpiLabels=Object.fromEntries([...data.kpis,...(data.visual_kpis||[])].map(k=>[k.key,k.label]));
 const reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
 const palettes={ocean:['#1677ff','#06b6d4','#8b5cf6','#f59e0b','#10b981','#f43f5e','#64748b'],aurora:['#7c3aed','#14b8a6','#3b82f6','#f472b6','#f59e0b','#22c55e','#64748b'],sunset:['#ea580c','#0ea5e9','#d946ef','#f59e0b','#10b981','#6366f1','#64748b']};
 function palette(){return palettes[preferences.palette]||palettes.ocean;}
 function animations(){return preferences.motion&&!reduced.matches&&!printTheme;}
 function applyLayout(){
   bi.dataset.biTheme=preferences.theme;bi.dataset.biPalette=preferences.palette;bi.dataset.biDensity=preferences.density;bi.dataset.biMotion=animations()?'on':'off';
   for(const w of preferences.widgets){const el=$('[data-bi-widget="'+w.key+'"]');if(!el)continue;el.hidden=!w.visible;el.dataset.biWidth=w.width;$('#bi-widget-grid').append(el);}
 }
 function openDetail(){const d=$('#bi-detail-panel');if(d){$('.bi-extra').open=true;d.open=true;}}
 const names={green:'Verde',yellow:'Amarillo',red:'Rojo',neutral:'Sin plazo registrado'};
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
   const label=k==='cliente'?data.options.clientes.find(x=>x[0]===v)?.[1]||v:k==='responsable'?data.options.responsables.find(x=>x[0]===v)?.[1]||v:k==='sla'?names[v]:v;
   drill.append(button('Filtro: '+(titles[k]||({responsable:'Responsable',prioridad:'Prioridad'})[k])+' · '+label+' ×',()=>{filters[k]=multi.has(k)?values(filters[k]).filter(x=>x!==v):'';if(k==='drill_date')filters.drill_type='';filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();}));
  }
 }
 function kpis(){
  const host=$('#bi-kpis');host.replaceChildren();
  const metrics=[...data.kpis,...(data.visual_kpis||[])];
  for(const key of ['total',...preferences.kpis.filter(k=>k!=='total')].slice(0,7)){
   const k=metrics.find(x=>x.key===key);if(!k)continue;
   const card=node('article',null,'ab-card bi-kpi');card.dataset.biKpi=k.key;
   const value=k.value==null?'Sin datos':fmt(k.value)+(['mttr','median'].includes(k.key)?' h':['resolution','sla','compliance'].includes(k.key)?'%':'');
   let label='Sin comparación',tone='';
   if(k.delta!=null){
    const sign=k.delta>0?'+':'',unit=['resolution','sla','compliance'].includes(k.key)?' puntos porcentuales':['mttr','median'].includes(k.key)?' h':'';
    label=sign+fmt(k.delta)+unit+(k.relative!=null?' · '+(k.relative>0?'+':'')+fmt(k.relative)+'%':'')+' vs. anterior';
    if(['resolution','sla','compliance','open','mttr','median','risk','overdue','unassigned'].includes(k.key)&&k.delta!==0){const good=['resolution','sla','compliance'].includes(k.key)?k.delta>0:k.delta<0;tone=good?'good':'bad';}
   }
   const strong=node('strong',value);card.tabIndex=0;card.setAttribute('role','button');card.setAttribute('aria-label',k.label+': '+value+'. Explorar incidencias');const inspect=()=>{filters.pivot_a=filters.pivot_b=filters.pivot_selected='';if(k.key==='open'||k.key==='overdue'){filters.estado=['Nueva','En atención','En espera','Escalada'];if(k.key==='overdue')filters.sla=['red'];}else if(['compliance','resolution','mttr'].includes(k.key))filters.estado=['Resuelta','Cerrada'];else if(k.key==='unassigned')filters.responsable=['0'];openDetail();load();};card.addEventListener('click',inspect);card.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();inspect();}});card.append(node('span',k.label),strong,node('small',label,tone));host.append(card);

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
  $('#bi-ticket-count').textContent=total+' de '+data.tickets.length+' incidencias · '+data.measured+' con plazo evaluable';
  $('#bi-detail-scope').textContent=(filters.pivot_selected||filters.pivot_a||filters.pivot_b?'Comparación: '+([filters.pivot_a,filters.pivot_b].filter(Boolean).join(' × ')||'Total seleccionado'):'Todas las incidencias de la consulta')+(q?' · La búsqueda solo cambia la vista; Excel conserva los datos seleccionados.':'');
  $('#bi-page').textContent=(total?page+1:0)+' / '+Math.ceil(total/size);
  $('#bi-prev').disabled=page===0;$('#bi-next').disabled=(page+1)*size>=total;
 }
 $('#bi-ticket-search').addEventListener('input',()=>{page=0;tickets();});
 $('#bi-prev').onclick=()=>{page--;tickets();};$('#bi-next').onclick=()=>{page++;tickets();};
 function chartSource(key){
   const source=data.charts[key]||data.visual_charts?.[key]||{labels:[],values:[]};
   if(key!=='operational')return source;
   // Keep unclassified incidents in totals and quality metrics, not in client distributions.
   const indices=source.labels.map((name,i)=>norm(name).trim()==='sin cliente identificado'?-1:i).filter(i=>i>=0);
   return {...source,labels:indices.map(i=>source.labels[i]),values:indices.map(i=>source.values[i])};
 }
 function selectChart(key,i,j=0){
  const c=chartSource(key);if(i<0||i>=c.labels.length)return;
  filters.pivot_a=filters.pivot_b=filters.pivot_selected='';
  if(key==='states')filters.estado=[c.labels[i]];
  else if(key==='clients'){filters.cliente=[c.ids[i]];filters.date_basis='resolved';filters.drill_date=filters.drill_type='';}
  else if(key==='sla'){filters.area=[c.labels[i]];filters.sla=[['green','yellow','red','neutral'][j]];}
  else if(key==='trend'){filters.drill_date=c.labels[i];filters.drill_type=j===1?'resolved':'created';}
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
  $('#bi-expanded-dialog').close();openDetail();load();
 }
 function graphData(key,kind){
   const c=chartSource(key),colors=palette(),type=kind,datasets=[];
   if(key==='trend'){
     for(const [i,label,vals] of [[0,'Creadas',c.created],[1,'Resueltas',c.resolved]])datasets.push({label,data:vals,borderColor:colors[i===0?0:4],backgroundColor:ctx=>{
       if(type!=='line')return colors[i===0?0:4];const chart=ctx.chart,area=chart.chartArea;if(!area)return colors[i===0?0:4]+'30';
       const g=chart.ctx.createLinearGradient(0,area.top,0,area.bottom);g.addColorStop(0,colors[i===0?0:4]+'65');g.addColorStop(1,colors[i===0?0:4]+'05');return g;},fill:type==='line',tension:.36,borderWidth:2.7,pointRadius:2,pointHoverRadius:6,borderRadius:6});
   }else if(key==='sla')for(const [i,t] of ['green','yellow','red','neutral'].entries())datasets.push({label:names[t],data:c[t],backgroundColor:['#16a34a','#eab308','#e11d48','#64748b'][i],borderRadius:4});
   else {
     const semantic=key==='priorities'?c.labels.map(l=>({'Crítica':'#e11d48','Alta':'#f59e0b','Media':'#2563eb','Baja':'#10b981'}[l]||'#64748b')):c.labels.map((_,i)=>colors[i%colors.length]);
     datasets.push({label:'Incidencias',data:c.values,backgroundColor:semantic,borderWidth:0,borderRadius:type==='bar'?7:0,hoverOffset:7});
   }
   return {type,data:{labels:c.labels,datasets}};
 }
 function chartOptions(key,type,animate){
   const light=printTheme||preferences.theme==='light',fg=light?'#334155':'#dbeafe',grid=light?'#e2e8f0':'#29415d',radial=['pie','doughnut'].includes(type);
   const horizontal=type==='bar'&&['clients','operational','classifications','workload','aging'].includes(key);
   const options={responsive:true,maintainAspectRatio:false,animation:animate&&animations()?{duration:650,easing:'easeOutQuart'}:false,color:fg,
     interaction:{mode:'nearest',intersect:true},
     plugins:{legend:{position:radial?'bottom':'top',labels:{color:fg,boxWidth:9,boxHeight:9,usePointStyle:true,padding:12},display:radial||['trend','sla'].includes(key)},tooltip:{backgroundColor:'#142a47',padding:12,cornerRadius:8}},
     onHover:(e,items)=>{if(e.native?.target)e.native.target.style.cursor=items.length?'pointer':'default';},
     onClick:(e,items)=>{if(items.length)selectChart(key,items[0].index,items[0].datasetIndex);}};
   if(radial){if(type==='doughnut')options.cutout='68%';}
   else{const stacked=key==='sla';options.indexAxis=horizontal?'y':'x';options.scales={x:{ticks:{color:fg,maxTicksLimit:key==='trend'?8:undefined,precision:0},grid:{color:horizontal?grid:'transparent'},stacked,beginAtZero:horizontal},y:{ticks:{color:fg,precision:0},grid:{color:horizontal?'transparent':grid},stacked,beginAtZero:!horizontal}};}
   return options;
 }
 function graphs(animate=true){
   applyLayout();
   for(const w of preferences.widgets){
    const key=w.key,alt=$('#bi-alt-'+key),box=$('#bi-box-'+key);if(!alt||!box)continue;
    if(charts[key]){charts[key].destroy();delete charts[key];}
    if(!w.visible)continue;
    const config=graphData(key,w.type),source=chartSource(key);alt.replaceChildren();
    const meta=$('#bi-meta-'+key);
    if(meta)meta.textContent=source.omitted?source.population+' incidencias · '+source.omitted+' grupos adicionales (ajusta filtros)':'';
    const table=node('table',null,'ab-table'),head=table.createTHead().insertRow();head.append(node('th','Grupo'));
    for(const d of config.data.datasets)head.append(node('th',d.label));
    const body=table.createTBody();
    config.data.labels.forEach((label,i)=>{const tr=body.insertRow();cell(tr,label);config.data.datasets.forEach((d,j)=>{const td=tr.insertCell();td.append(button(String(d.data[i]),()=>selectChart(key,i,j)));});});
    alt.append(table);
    if(!window.Chart){box.hidden=true;alt.parentElement.open=true;continue;}
    box.hidden=false;
    charts[key]=new Chart($('#bi-chart-'+key),{...config,options:chartOptions(key,w.type,animate)});
   }
 }
 function openExpanded(key){
   const w=preferences.widgets.find(x=>x.key===key);if(!w||!window.Chart)return;
   if(expandedChart)expandedChart.destroy();
   $('#bi-expanded-title').textContent=widgetCatalog[key].label;
   $('#bi-expanded-dialog').showModal();
   expandedChart=new Chart($('#bi-expanded-canvas'),{...graphData(key,w.type),options:chartOptions(key,w.type,true)});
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
  const quality=exp.quality;$('#bi-quality').textContent='Calidad de datos: '+quality.without_client+' sin cliente identificado · '+quality.without_classification+' sin clasificación · '+quality.without_sla+' sin plazo registrado · '+quality.without_resolution_date+' cierres sin fecha registrada.';
 }
 function applyPivot(a,b,m){
   if(a===b){$('#bi-pivot-status').textContent='Selecciona dimensiones diferentes para filas y columnas.';return;}
   Object.assign(filters,{pivot_row:a,pivot_col:b,pivot_metric:m,pivot_a:'',pivot_b:'',pivot_selected:''});load();
 }
 $('#bi-pivot-apply').onclick=()=>applyPivot($('#bi-pivot-row').value,$('#bi-pivot-col').value,$('#bi-pivot-metric').value);
 $('#bi-pivot-clear').onclick=()=>{filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();};
 for(const b of all('[data-bi-preset]'))b.onclick=()=>applyPivot(...b.dataset.biPreset.split(','));
 function render(){applyLayout();sync();kpis();ranking();tickets();graphs();explorerView();overview();replayBoard();$('#bi-status').textContent=(data.unknown_creation?data.unknown_creation+' solicitudes sin fecha de creación registrada. ':'')+(data.unknown_mttr?data.unknown_mttr+' incidencias resueltas sin fechas suficientes para calcular el tiempo de atención.':'');}

 // Reuse the final formatted values on every successful refresh; never animate stale/error responses.
 const animationTokens=new WeakMap(),visualAnimations=new WeakMap();
 function replay(el,keyframes,options){
   if(!el.animate)return;
   visualAnimations.get(el)?.cancel();
   visualAnimations.set(el,el.animate(keyframes,options));
 }
 function countAgain(el){
   const text=el.dataset.biFinalValue??el.textContent;
   el.dataset.biFinalValue=text;
   const match=text.match(/^([+-]?[\d,]+(?:\.\d+)?)(\s*(?:%|h|pp|vencidas|solicitudes|finalizadas|vencidas activas)?)$/);
   if(!match)return;
   const value=Number(match[1].replace(/,/g,''));if(!Number.isFinite(value))return;
   const token={};animationTokens.set(el,token);
   const start=performance.now(),suffix=match[2],decimals=(match[1].split('.')[1]||'').length;
   const number=new Intl.NumberFormat('es-MX',{minimumFractionDigits:decimals,maximumFractionDigits:decimals});
   el.textContent=number.format(0)+suffix;
   function frame(now){
     if(!el.isConnected||animationTokens.get(el)!==token)return;
     const t=Math.min(1,(now-start)/620),v=value*(1-Math.pow(1-t,3));
     el.textContent=t===1?text:number.format(v)+suffix;
     if(t<1)requestAnimationFrame(frame);
   }
   requestAnimationFrame(frame);
 }
 function replayBoard(resetCharts=false){
   if(!animations()){
     for(const el of all('[data-bi-final-value]')){animationTokens.delete(el);el.textContent=el.dataset.biFinalValue;}
     return;
   }
   const opts={duration:620,easing:'cubic-bezier(.2,.7,.25,1)'};
   for(const el of all('.bi-kpi strong,.bi-logo-tile strong,.bi-logo-tile small,.bi-agent-column strong,.bi-orb-metric strong,.bi-orb-risk,.bi-state-chip strong,.bi-state-chip small,.bi-insight span,.bi-mini-bar strong,.bi-ops-item strong'))countAgain(el);
   for(const el of all('.bi-kpi,.bi-insight,.bi-logo-float,.bi-dept-orb,.bi-state-chip'))replay(el,[{opacity:.60,scale:'.96'},{opacity:1,scale:'1'}],opts);
   for(const el of all('.bi-agent-fill'))replay(el,[{transform:'scaleY(0)',transformOrigin:'bottom'},{transform:'scaleY(1)',transformOrigin:'bottom'}],opts);
   for(const el of all('.bi-state-track button,.bi-mini-track span'))replay(el,[{transform:'scaleX(0)',transformOrigin:'left'},{transform:'scaleX(1)',transformOrigin:'left'}],opts);
   if(resetCharts)for(const chart of Object.values(charts)){
     if(!chart.canvas?.getClientRects().length)continue;
     chart.stop();chart.reset();chart.update();
   }
   replay($('#bi-clock'),[{opacity:.55},{opacity:1}],opts);
 }
 async function load(live=false){
  nextRefresh=Date.now()+REFRESH_MS;const id=++request;controller?.abort();controller=new AbortController();
  const q=queryParams();
  if(!live)$('#bi-status').textContent='Actualizando datos…';$('#bi-export')?.setAttribute('aria-disabled','true');$('#bi-export')?.removeAttribute('href');for(const link of all('[data-bi-delivery]')){link.removeAttribute('href');link.setAttribute('aria-disabled','true');}
  try{
   const r=await fetch(base+'?'+q,{signal:controller.signal,credentials:'same-origin',cache:'no-store'});
   const result=await r.json().catch(()=>({error:'Sesión vencida o respuesta inválida.'}));
   if(id!==request)return;
   if(!r.ok){if(r.status===401||r.status===403||r.redirected)refreshStopped=true;throw Error(result.error||'No se pudieron cargar los reportes.');}
   if(r.redirected){refreshStopped=true;throw Error('Sesión vencida. Vuelve a iniciar sesión.');}
   refreshStopped=false;
   const unchanged=live&&JSON.stringify(result)===JSON.stringify(data);data=result;filters={...data.filters};
   if(periodMode!=='custom'){const [a,b]=periodBounds(periodMode);if(a!==filters.date_from||b!==filters.date_to){if(live&&b!==filters.date_to){setPeriod(periodMode);return;}periodMode=inferPeriod();}}if(!live)page=0;if(!unchanged)render();else{sync();replayBoard(true);}$('#bi-last-sync').textContent='Actualizado '+new Date().toLocaleTimeString('es-MX',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  }catch(e){if(id===request&&e.name!=='AbortError'){filters={...data.filters};periodMode=inferPeriod();sync();$('#bi-status').textContent='Datos anteriores · '+e.message;}}
  finally{if(id===request){controller=null;nextRefresh=Date.now()+REFRESH_MS;$('#bi-export')?.removeAttribute('aria-disabled');}}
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
  for(const k of multi)if(fields.some(f=>f.dataset.biFilter===k)||$('[data-bi-group="'+k+'"]'))filters[k]=fields.filter(f=>f.dataset.biFilter===k&&f.checked).map(f=>f.value);
  for(const f of fields)if(!multi.has(f.dataset.biFilter))filters[f.dataset.biFilter]=f.value;
  filters.drill_date=filters.drill_type=filters.pivot_a=filters.pivot_b=filters.pivot_selected='';filterDialog.close();load();
 });
 const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
 function periodBounds(kind){
   const [y,m,d]=(data.today||data.filters.date_to).split('-').map(Number),end=new Date(y,m-1,d),start=new Date(end);
   if(kind==='week')start.setDate(start.getDate()-((start.getDay()+6)%7));
   else if(kind==='month')start.setDate(1);
   return [iso(start),iso(end)];
 }
 function inferPeriod(){
   for(const kind of ['month','week','day']){const [a,b]=periodBounds(kind);if(filters.date_from===a&&filters.date_to===b)return kind;}
   return 'custom';
 }
 let periodMode=inferPeriod();
 function clearDrill(){filters.drill_date=filters.drill_type=filters.pivot_a=filters.pivot_b=filters.pivot_selected='';}
 function syncPeriod(){
   for(const b of all('[data-bi-quick-period]'))b.setAttribute('aria-pressed',String(b.dataset.biQuickPeriod===periodMode));
   calendarOpen.classList.toggle('is-selected',periodMode==='custom');
   $('#bi-range-label').textContent=filters.date_from+' — '+filters.date_to;
   calendarOpen.title='Seleccionar fechas · '+filters.date_from+' — '+filters.date_to;
   calendarOpen.setAttribute('aria-description','Periodo activo: '+filters.date_from+' a '+filters.date_to);
 }
 function setPeriod(kind){
   const [a,b]=periodBounds(kind);periodMode=kind;
   filters.date_from=a;filters.date_to=b;clearDrill();syncPeriod();load();
 }
 for(const b of all('[data-bi-quick-period]'))b.onclick=()=>setPeriod(b.dataset.biQuickPeriod);
 calendarOpen.onclick=()=>{
   calendarFrom.value=filters.date_from;calendarTo.value=filters.date_to;
   calendarFrom.max=calendarTo.max=data.today;
   $('#bi-calendar-error').textContent='';calendar.showModal();calendarOpen.setAttribute('aria-expanded','true');
 };
 calendar.addEventListener('close',()=>{calendarOpen.setAttribute('aria-expanded','false');calendarOpen.focus();});
 $('#bi-calendar-close').onclick=$('#bi-calendar-cancel').onclick=()=>calendar.close();
 calendarForm.addEventListener('submit',e=>{
   e.preventDefault();if(!calendarForm.reportValidity())return;
   const a=calendarFrom.value,b=calendarTo.value;
   if(!a||!b||a>b||b>data.today||(Date.parse(b)-Date.parse(a))/86400000>366){$('#bi-calendar-error').textContent='Selecciona un periodo válido de hasta 367 días, sin fechas futuras.';return;}
   periodMode='custom';filters.date_from=a;filters.date_to=b;clearDrill();calendar.close();syncPeriod();load();
 });
 $('#bi-reset').onclick=()=>{for(const field of fields)if(field.type==='checkbox')field.checked=false;else if(field.dataset.biFilter==='date_basis')field.value='created';};

 // Quick filters retain selections from the charts until explicitly cleared.
 function syncQuick(){
   const choices={area:data.options.areas.map(x=>[x,x]),prioridad:data.options.prioridades.map(x=>[x,x]),estado:data.charts.states.labels.map(x=>[x,x]),responsable:data.options.responsables};
   for(const el of all('[data-bi-quick]')){
     const key=el.dataset.biQuick;
     if(!multi.has(key)){el.value=filters[key]||'';continue;}
     const selected=values(filters[key]);
     el.replaceChildren(new Option('Todos',''),...(choices[key]||[]).map(([v,l])=>new Option(l,v)));
     if(selected.length>1){const option=new Option(selected.length+' seleccionados','__multi__');option.disabled=true;el.append(option);el.value='__multi__';}
     else if(selected.length){if(!Array.from(el.options).some(o=>o.value===selected[0]))el.append(new Option(selected[0],selected[0]));el.value=selected[0];}
   }
   syncPeriod();
 }
 function applyQuick(){
   for(const el of all('[data-bi-quick]')){
     const key=el.dataset.biQuick;
     if(multi.has(key)){if(el.value!=='__multi__')filters[key]=el.value?[el.value]:[];}
     else filters[key]=el.value;
   }
   clearDrill();load();
 }
 for(const el of all('[data-bi-quick]'))el.addEventListener('change',applyQuick);
 $('#bi-quick-reset').onclick=()=>{for(const k of multi)filters[k]=[];filters.date_basis='created';setPeriod('month');};
 $('#bi-refresh').onclick=()=>load();
 // Accessible controls for reordering are usable on touch and keyboard.
 const custom=$('#bi-custom-dialog'),error=$('#bi-custom-error');
 function customRender(){
   $('#bi-palette').value=editing.palette;$('#bi-theme').value=editing.theme;$('#bi-density').value=editing.density;$('#bi-motion').checked=editing.motion;
   const kh=$('#bi-custom-kpis');kh.replaceChildren();
   for(const [key,label] of Object.entries(kpiLabels)){
     const el=node('label',null,'bi-check'),check=node('input');check.type='checkbox';check.checked=editing.kpis.includes(key);check.addEventListener('change',()=>{editing.kpis=check.checked?[...editing.kpis,key]:editing.kpis.filter(x=>x!==key);});el.append(check,node('span',label));kh.append(el);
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
   e.preventDefault();captureSettings();error.textContent='';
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
 let nextRefresh=Date.now()+REFRESH_MS,refreshStopped=false;
 const fixedColors=['#38bdf8','#2dd4bf','#a78bfa','#fbbf24','#f472b6','#818cf8','#34d399'];
 const clientColors={'PEMEX':'#34d399','CNBV':'#38bdf8','Nacional Financiera':'#a78bfa','Bancomext':'#fbbf24','Banrural':'#f472b6','Banco del Bienestar':'#2dd4bf','Jubilados de Luz y Fuerza':'#818cf8'};
 function executiveSelect(key,value){filters[key]=[value];filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();}
 function stateRibbon(){const host=$('#bi-state-ribbon');host.replaceChildren();const chart=data.charts.states,total=chart.values.reduce((a,b)=>a+b,0);const colors=['#38bdf8','#818cf8','#fbbf24','#fb7185','#34d399','#94a3b8'];const track=node('div',null,'bi-state-track'),legend=node('div',null,'bi-state-legend');chart.labels.forEach((label,i)=>{const n=chart.values[i],pct=total?n/total*100:0;if(n){const seg=button('',()=>executiveSelect('estado',label));seg.style.flexGrow=String(n);seg.style.background=colors[i%6];seg.title=label+' · '+n;seg.setAttribute('aria-label',seg.title);track.append(seg);}const chip=button('',()=>executiveSelect('estado',label),'bi-state-chip');const dot=node('i');dot.style.background=colors[i%6];chip.append(dot,node('span',label),node('strong',fmt(n)),node('small',fmt(pct)+'%'));legend.append(chip);});host.append(track,legend);}

 let productivityPage=0;
 const productivityColors={cat:'#0891b2',lista:'#7c3aed',farmacia:'#16a34a',morales:'#ea580c',fisicas:'#2563eb',sistemas:'#db2777'};
 function productivityColor(area,index){const n=norm(area);const key=n.includes('atencion')||n==='cat'?'cat':Object.keys(productivityColors).find(k=>n.includes(k));return productivityColors[key]||['#4f46e5','#0891b2','#b45309','#9333ea','#0f766e','#be123c'][index%6];}
 function productivityPageSize(){
   if(innerWidth<700)return 1;
   if(innerWidth<1200)return 2;
   return innerHeight<=740?3:6;
 }
 function globalTop(){
   return (data.department_productivity||[]).flatMap(g=>g.top||[]).sort((a,b)=>(b.resolved/b.assigned)-(a.resolved/a.assigned)||b.resolved-a.resolved||b.assigned-a.assigned||a.name.localeCompare(b.name)||a.id-b.id).slice(0,4);
 }
 function generalTopPanel(){
   const panel=node('article',null,'ab-card bi-mini bi-general-panel');
   panel.append(node('h3','Top 4 general · mayor solución'));
   const grid=node('div',null,'bi-general-grid');
   for(const [i,x] of globalTop().entries()){
     const b=button('',()=>{filters.responsable=[String(x.id)];clearDrill();openDetail();load();},'bi-general-agent');
     b.style.setProperty('--dept-color',productivityColor(x.area,i));b.title=x.name+' · '+x.area+' · '+fmt(x.resolved)+' / '+fmt(x.assigned)+' · '+fmt(x.rate)+'%';b.setAttribute('aria-label',b.title);
     const t=node('span',null,'bi-general-track'),fill=node('span');fill.style.width=x.rate+'%';t.append(fill);
     b.append(node('strong',fmt(x.rate)+'%'),node('span',x.name,'bi-general-name'),node('small',fmt(x.resolved)+' / '+fmt(x.assigned)),t);grid.append(b);
   }
   if(!grid.children.length)grid.append(node('p','Sin agentes con asignaciones','bi-productivity-empty'));
   panel.append(grid);return panel;
 }
 function productivityPanel(){
   const panel=node('article',null,'ab-card bi-mini bi-productivity-panel');panel.id='bi-productivity-panel';
   const groups=data.department_productivity||[];
   const areaKey=area=>{const n=norm(area);return n==='cat'||n.includes('atencion a clientes')?'cat':n;};
   const areas=new Map((data.executive?.areas||[]).map(a=>[areaKey(a.area),a]));
   const perPage=productivityPageSize(),pages=Math.max(1,Math.ceil(groups.length/perPage));
   productivityPage=Math.min(Math.max(0,productivityPage),pages-1);
   const header=node('header',null,'bi-productivity-head'),heading=node('div',null,'bi-productivity-title');
   heading.append(node('h3','Productividad por departamento'),node('p','Resueltas / asignadas · % de solución · Pend. = pendientes actuales del periodo','bi-agent-legend'));
   const actions=node('div',null,'bi-productivity-actions');
   const prev=button('‹',()=>{productivityPage--;refreshProductivity();},'bi-productivity-nav'),next=button('›',()=>{productivityPage++;refreshProductivity();},'bi-productivity-nav');
   prev.id='bi-productivity-prev';next.id='bi-productivity-next';prev.setAttribute('aria-label','Departamentos anteriores');next.setAttribute('aria-label','Departamentos siguientes');prev.disabled=productivityPage===0;next.disabled=productivityPage>=pages-1;
   if(pages>1)actions.append(prev,node('span',(productivityPage+1)+' / '+pages,'bi-productivity-page'),next);
   header.append(heading,actions);
   const grid=node('div',null,'bi-productivity-grid');grid.setAttribute('aria-label','Mayor y menor porcentaje de solución por departamento');
   for(const [i,g] of groups.slice(productivityPage*perPage,(productivityPage+1)*perPage).entries()){
     const card=node('section',null,'bi-productivity-card');card.style.setProperty('--dept-color',productivityColor(g.area,productivityPage*perPage+i));card.dataset.area=g.area;
     const title=node('div',null,'bi-productivity-area');
     const areaButton=button(g.area,()=>{filters.area=[g.area];clearDrill();load();},'bi-productivity-area-link');areaButton.title='Filtrar '+g.area;
     title.append(areaButton,node('small',g.evaluated+' evaluados · '+g.unassigned+' sin carga'));card.append(title);
     const metric=areas.get(areaKey(g.area));
     const stats=node('div',null,'bi-area-stats');
     for(const [label,value] of [['Total',metric?.total??0],['Pend.',metric?.backlog??0],['Vencidas',metric?.late??0],['A tiempo',metric?.sla==null?'—':fmt(metric.sla)+'%']]){
       const item=node('span',null,'bi-area-stat');item.append(node('small',label),node('strong',typeof value==='number'?fmt(value):value));stats.append(item);
     }
     card.append(stats);
     const pair=node('div',null,'bi-productivity-pair');
     for(const [kind,label] of [['top','Mayor solución'],['bottom','Menor solución']]){
       const block=node('section',null,'bi-rank-block bi-rank-'+kind);block.dataset.ranking=kind;
       block.append(node('h4',label+' · Top '+Math.min(4,g.evaluated)));
       const list=node('div',null,'bi-productivity-list');
       for(const [j,x] of (g[kind]||[]).slice(0,4).entries()){
         const btn=button('',()=>{filters.responsable=[String(x.id)];clearDrill();openDetail();load();},'bi-productivity-agent');
         btn.title=x.name+' · '+fmt(x.resolved)+' resueltas / '+fmt(x.assigned)+' asignadas · '+fmt(x.rate)+'% de solución · '+fmt(x.pending)+' pendientes · '+fmt(x.overdue)+' vencidas';btn.setAttribute('aria-label',btn.title);
         const rank=node('span',String(j+1),'bi-productivity-rank'),name=node('span',x.name,'bi-productivity-name'),ratio=node('strong',fmt(x.resolved)+' / '+fmt(x.assigned),'bi-agent-ratio'),percent=node('strong',fmt(x.rate)+'%','bi-productivity-rate'),pending=node('small','P '+fmt(x.pending),'bi-productivity-pending');
         btn.append(rank,name,ratio,percent,pending);list.append(btn);
       }
       if(!g.evaluated)list.append(node('p','Sin asignaciones para evaluar','bi-productivity-empty'));
       block.append(list);pair.append(block);
     }
     card.append(pair);grid.append(card);
   }
   if(!groups.length)grid.append(node('p','No hay agentes autorizados para los filtros actuales.','bi-productivity-empty'));
   panel.append(header,grid,node('p','Orden por % de solución. Sin asignaciones, no hay evaluación. Si hay menos de ocho agentes evaluables, un agente puede aparecer en ambas listas.','bi-productivity-method'));
   return panel;
 }
 function refreshProductivity(){const panel=$('#bi-productivity-panel');if(panel)panel.replaceWith(productivityPanel());}
 let lastProductivitySize=productivityPageSize();
 window.addEventListener('resize',()=>{const next=productivityPageSize();if(next!==lastProductivitySize){lastProductivitySize=next;productivityPage=0;refreshProductivity();}});
 function overview(){
  const host=$('#bi-overview');host.replaceChildren();
  $('#bi-range-label').textContent=filters.date_from+' — '+filters.date_to;
  const clients=chartSource('operational'),people=globalTop();
  const group=node('div',null,'bi-overview-grid');
  function bars(title,rows,click){const panel=node('article',null,'ab-card bi-mini');panel.append(node('h3',title));const max=Math.max(1,...rows.map(x=>x[1]));rows.forEach(([name,n,key],i)=>{const b=button('',()=>{click(key);load();},'bi-mini-bar');const track=node('span',null,'bi-mini-track'),fill=node('span');fill.style.width=(n/max*100)+'%';fill.style.background=clientColors[name]||fixedColors[i%7];track.append(fill);b.append(node('span',name),track,node('strong',fmt(n)));panel.append(b);});if(!rows.length)panel.append(node('p','Sin datos'));return panel;}
  const clientPanel=node('article',null,'ab-card bi-mini bi-logo-panel');clientPanel.append(node('h3','Incidencias por cliente'),node('small','Porcentajes sobre clientes identificados','bi-note'));
  const logos={'PEMEX':'pemex','CNBV':'cnbv','Nacional Financiera':'nafin','Bancomext':'bancomext','Banrural':'banrural','Banco del Bienestar':'bienestar','Jubilados de Luz y Fuerza':'lyf'};
  const logoGrid=node('div',null,'bi-logo-grid'),total=clients.values.reduce((a,b)=>a+b,0);
  clients.labels.forEach((name,i)=>{const n=clients.values[i],share=total?n*100/total:0,b=button('',()=>executiveSelect('cliente_operativo',name),'bi-logo-tile');b.title=name+' · '+fmt(n)+' incidencias · '+fmt(share)+'%';b.setAttribute('aria-label',b.title);b.style.setProperty('--logo-color',clientColors[name]||fixedColors[i%7]);const visual=node('span',null,'bi-logo-float');if(logos[name]){const img=node('img');img.src='/static/cliente-'+logos[name]+'.webp';img.alt=name;img.addEventListener('error',()=>visual.replaceChildren(node('span',name)),{once:true});visual.append(img);}else visual.append(node('span',name));b.append(visual,node('strong',fmt(n)),node('small',fmt(share)+'%'));logoGrid.append(b);});
  if(!clients.labels.length)logoGrid.append(node('p','Sin datos'));clientPanel.append(logoGrid);
  group.append(productivityPanel());$('#bi-clients-overview').replaceChildren(clientPanel);$('#bi-general-top').replaceChildren(generalTopPanel());
  const panel=node('article',null,'ab-card bi-mini bi-bubble-card');
  const header=node('header',null,'bi-bubble-heading');header.append(node('h3','Desempeño por departamento'),node('span','Tamaño según cantidad de incidencias · Clic para filtrar'));
  const scene=node('div',null,'bi-bubble-scene'),cloud=node('div',null,'bi-bubble-cloud');
  const risk=[];
  const items=[...(data.executive?.areas||[])].sort((a,b)=>b.total-a.total);items.forEach(x=>risk.push([x.area,x.late]));
  const max=Math.max(1,...items.map(x=>x.total));
  function identity(area){
    const n=norm(area);
    if(n.includes('atencion')||n==='cat')return ['#22d3ee','M3 13v-2a9 9 0 0 1 18 0v2 M3 13h3v6H3z M18 13h3v6h-3z M18 19q0 3-6 3'];
    if(n.includes('lista'))return ['#a78bfa','M3 3h9l9 9-9 9-9-9z M7 7h.1'];
    if(n.includes('farmacia'))return ['#38bdf8','M4 4h16v16H4z M12 7v10 M7 12h10'];
    if(n.includes('morales'))return ['#2dd4bf','M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M4 21v-2a8 8 0 0 1 16 0v2 M2 11a3 3 0 0 0 3 3 M22 11a3 3 0 0 1-3 3'];
    if(n.includes('fisicas'))return ['#60a5fa','M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M4 21v-2a8 8 0 0 1 16 0v2'];
    if(n.includes('sistemas'))return ['#c084fc','M4 4h16v12H4z M2 20h20 M8 20l1-4 M16 20l-1-4'];
    return ['#94a3b8','M3 3h18v18H3z M7 12h10'];
  }
  for(const [i,x] of items.entries()){
    const [color,path]=identity(x.area),b=button('',()=>{filters.area=[x.area];filters.pivot_a=filters.pivot_b=filters.pivot_selected='';load();},'bi-dept-orb');
    b.style.setProperty('--orb-color',color);b.style.setProperty('--orb-size',Math.round(112+64*Math.sqrt(x.total/max))+'px');b.style.setProperty('--orb-offset',i%2?'8px':'-8px');b.style.setProperty('--orb-delay',(-i*.7)+'s');
    const sla=x.sla==null?'—':fmt(x.sla)+'%',mttr=x.mttr==null?'—':fmt(x.mttr)+' h';
    const label=x.area+' · Total '+x.total+' · Finalizadas '+x.final+' · Pendientes '+x.backlog+' · Vencidas '+x.late+' · Finalizadas a tiempo '+sla+' · Tiempo promedio '+mttr;
    b.title=label;b.setAttribute('aria-label',label+'. Filtrar departamento');
    const ns='http://www.w3.org/2000/svg',icon=document.createElementNS(ns,'svg'),p=document.createElementNS(ns,'path');icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');icon.setAttribute('class','bi-orb-icon');p.setAttribute('d',path);p.setAttribute('fill','none');p.setAttribute('stroke','currentColor');p.setAttribute('stroke-width','1.5');p.setAttribute('stroke-linecap','round');p.setAttribute('stroke-linejoin','round');icon.append(p);
    const metrics=node('span',null,'bi-orb-metrics');
    for(const [key,value] of [['Total',fmt(x.total)],['A tiempo',sla]]){const metric=node('span',null,'bi-orb-metric');metric.append(node('small',key),node('strong',value));metrics.append(metric);}
    b.append(icon,node('span',x.area,'bi-orb-name'),metrics,node('small',x.late+' vencidas','bi-orb-risk'));cloud.append(b);
  }
  if(!items.length)cloud.append(node('p','Sin incidencias para los filtros seleccionados.','bi-orb-empty'));
  scene.append(cloud);panel.append(header,scene);const details=$('#bi-department-details');details.replaceChildren(panel);host.append(group);
  risk.sort((a,b)=>b[1]-a[1]);stateRibbon();const executive=$('#bi-executive');executive.replaceChildren();const best=items.filter(x=>x.sla!=null).sort((a,b)=>b.sla-a.sla)[0];for(const [label,value,sub,kind] of [['Cliente con más incidencias',clients.labels[0]||'Sin datos',clients.values[0]!=null?fmt(clients.values[0])+' solicitudes':'','demand'],['Agente con mayor solución',people[0]?.name||'Sin datos',people[0]?fmt(people[0].rate)+'% · '+fmt(people[0].resolved)+' / '+fmt(people[0].assigned):'','productivity'],['Más incidencias finalizadas a tiempo (%)',best?.area||'Sin datos',best?fmt(best.sla)+'%':'','success'],['Atención prioritaria',risk[0]&&risk[0][1]>0?risk[0][0]:'Sin vencidas',risk[0]&&risk[0][1]>0?fmt(risk[0][1])+' vencidas activas':'','risk']]){const card=node('div',null,'bi-insight bi-insight-'+kind);card.append(node('small',label),node('strong',value),node('span',sub));executive.append(card);} // Legacy summary replaced.
  void 'Cliente con más incidencias: '+(clients.labels[0]||'Sin datos')+' · Agente con más resueltas: '+(people[0]?.name||'Sin datos')+' · Atención prioritaria: '+(risk[0]&&risk[0][1]>0?risk[0][0]+' ('+risk[0][1]+' vencidas)':'Sin vencidas registradas');
 }
 function canRefresh(){return !refreshStopped&&!controller&&!document.hidden&&!filterDialog.open&&!custom.open&&!calendar.open&&!$('#bi-expanded-dialog').open;}
 function updateClock(){const left=Math.max(0,Math.ceil((nextRefresh-Date.now())/1000));$('#bi-clock').textContent=refreshStopped?'—':String(Math.floor(left/60)).padStart(2,'0')+':'+String(left%60).padStart(2,'0');if(!left&&canRefresh())load(true);}
 setInterval(updateClock,1000);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)updateClock();});
 render();
}
})();
