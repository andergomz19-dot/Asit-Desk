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
 const fields=all('[data-bi-filter]'),size=50,multi=new Set(['cliente','area','responsable','prioridad','estado','sla','cliente_operativo','clasificacion','solucion','canal','tipo','resolutor','antiguedad','proyecto']);
 const filterDialog=$('#bi-filter-dialog'),filterForm=$('#bi-filter-form'),filterOpen=$('#bi-filter-open');
 const values=v=>Array.isArray(v)?v:v?[v]:[];
 function queryParams(){const q=new URLSearchParams();for(const [k,v] of Object.entries(filters))for(const x of values(v))q.append(k,x);return q;}
 const base='/api/reportes/bi-data',exportPath='/reportes/exportar-excel-bi';
 const toneClass=t=>({green:'good',yellow:'warn',red:'bad'})[t]||'';
 const titles={estado:'Estado',cliente:'Cliente al cierre',area:'Área',sla:'Semáforo SLA',drill_date:'Fecha',cliente_operativo:'Cliente operativo',clasificacion:'Clasificación',solucion:'Solución',canal:'Canal',tipo:'Tipo de solicitud',resolutor:'Resolutor',antiguedad:'Antigüedad',proyecto:'Proyecto'};
 const names={green:'Verde',yellow:'Amarillo',red:'Rojo',neutral:'Sin SLA evaluable'};
 function syncFields(){
  for(const field of fields){const key=field.dataset.biFilter;if(field.type==='checkbox')field.checked=values(filters[key]).includes(field.value);else field.value=filters[key]||'';}
 }
 function sync(){
  syncFields();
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
  for(const k of data.kpis){
   const card=node('article',null,'ab-card bi-kpi'),value=k.value==null?'Sin datos':fmt(k.value)+(k.key==='mttr'?' h':['resolution','sla'].includes(k.key)?'%':'');
   let label='Sin comparación',tone='';
   if(k.delta!=null){
    const sign=k.delta>0?'+':'',unit=['resolution','sla'].includes(k.key)?' pp':k.key==='mttr'?' h':'';
    label=sign+fmt(k.delta)+unit+(k.relative!=null?' · '+(k.relative>0?'+':'')+fmt(k.relative)+'%':'')+' vs. anterior';
    if(['resolution','sla','open','mttr','risk'].includes(k.key)&&k.delta!==0){const good=['resolution','sla'].includes(k.key)?k.delta>0:k.delta<0;tone=good?'good':'bad';}
   }
   card.append(node('span',k.label),node('strong',value),node('small',label,tone));host.append(card);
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
 function selectChart(key,i,j=0){
  const c=data.charts[key];
  filters.pivot_a=filters.pivot_b=filters.pivot_selected='';
  if(key==='states')filters.estado=[c.labels[i]];
  else if(key==='clients'){filters.cliente=[c.ids[i]];filters.date_basis='resolved';filters.drill_date=filters.drill_type='';}
  else if(key==='sla'){filters.area=[c.labels[i]];filters.sla=[['green','yellow','red','neutral'][j]];}
  else if(key==='trend'){filters.drill_date=c.labels[i];filters.drill_type=j===1?'resolved':'created';}
  load();
 }
 const seriesColors=['#38bdf8','#a78bfa','#f59e0b','#f43f5e','#22c55e','#64748b'];
 function graphData(key){
  const c=data.charts[key];let type='bar',datasets=[];
  if(key==='trend'){type='line';datasets=[{label:'Creadas',data:c.created,borderColor:'#38bdf8',backgroundColor:'#38bdf833',fill:true,tension:.25},{label:'Resueltas',data:c.resolved,borderColor:'#22c55e',backgroundColor:'#22c55e22',fill:true,tension:.25}];}
  if(key==='states'){type='doughnut';datasets=[{label:'Solicitudes',data:c.values,backgroundColor:seriesColors,borderWidth:1}];}
  if(key==='clients')datasets=[{label:'Solicitudes',data:c.values,backgroundColor:'#2563eb',borderRadius:5}];
  if(key==='sla')datasets=['green','yellow','red','neutral'].map((t,i)=>({label:names[t],data:c[t],backgroundColor:['#16a34a','#eab308','#e11d48','#64748b'][i]}));
  return {type,data:{labels:c.labels,datasets}};
 }
 function graphs(){
  const light=printTheme||document.documentElement.dataset.theme==='light',fg=light?'#334155':'#cbd5e1',grid=light?'#dbe4ef':'#334155';
  for(const key of ['trend','states','clients','sla']){
   const config=graphData(key),alt=$('#bi-alt-'+key),box=$('#bi-box-'+key);alt.replaceChildren();
   const table=node('table',null,'ab-table'),head=table.createTHead().insertRow();head.append(node('th','Grupo'));
   for(const d of config.data.datasets)head.append(node('th',d.label));
   const body=table.createTBody();
   config.data.labels.forEach((label,i)=>{const tr=body.insertRow();cell(tr,label);config.data.datasets.forEach((d,j)=>{const td=tr.insertCell();td.append(button(String(d.data[i]),()=>selectChart(key,i,j)));});});
   alt.append(table);
   if(charts[key]){charts[key].destroy();delete charts[key];}
   if(!window.Chart){box.hidden=true;alt.parentElement.open=true;continue;}
   box.hidden=false;
   const options={responsive:true,maintainAspectRatio:false,animation:false,color:fg,
     plugins:{legend:{labels:{color:fg},display:key!=='clients'}},
     onClick:(e,items)=>{if(items.length)selectChart(key,items[0].index,items[0].datasetIndex);}};
   if(key!=='states')options.scales={x:{ticks:{color:fg,maxTicksLimit:key==='trend'?9:undefined,precision:0},grid:{color:grid},stacked:key==='sla',beginAtZero:key==='clients'},y:{ticks:{color:fg,precision:0},grid:{color:grid},stacked:key==='sla',beginAtZero:key!=='clients'}};
   if(key==='clients')options.indexAxis='y';
   charts[key]=new Chart($('#bi-chart-'+key),{...config,options});
  }
 }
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
      const btn=button(fmt(value),()=>{filters.pivot_a=a;filters.pivot_b=b;filters.pivot_selected='1';load();});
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
 function render(){sync();kpis();ranking();tickets();graphs();explorerView();$('#bi-status').textContent=(data.unknown_creation?data.unknown_creation+' solicitudes sin fecha de creación registrada. ':'')+(data.unknown_mttr?data.unknown_mttr+' resoluciones sin fechas suficientes para MTTR.':'');}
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
 window.addEventListener('beforeprint',()=>{printTheme=true;graphs();});window.addEventListener('afterprint',()=>{printTheme=false;graphs();});
 new MutationObserver(()=>graphs()).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
 render();
}
})();
