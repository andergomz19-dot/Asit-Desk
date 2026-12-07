(() => {
  'use strict';
  const tabs=[...document.querySelectorAll('[data-tab-target]')],panels=[...document.querySelectorAll('[data-tab-panel]')];
  if(!tabs.length)return;
  const stateClass=value=>'state-'+value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,'-');
  let calendarDate=new Date();calendarDate.setDate(1);
  let availabilityDate=new Date();availabilityDate.setDate(1);
  function activate(name,update=true){
    if(!panels.some(panel=>panel.dataset.tabPanel===name))name=panels[0]?.dataset.tabPanel||'panel';
    tabs.forEach(tab=>{const selected=tab.dataset.tabTarget===name;tab.classList.toggle('is-active',selected);tab.setAttribute('aria-selected',selected);tab.tabIndex=selected?0:-1;});
    panels.forEach(panel=>panel.hidden=panel.dataset.tabPanel!==name);
    document.querySelectorAll('.module-menu-main [data-menu-key]').forEach(link=>{
      const url=new URL(link.href,location.href);
      if(url.pathname!=='/')return;
      if((url.searchParams.get('tab')||'panel')===name)link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    });
    if(update){const url=new URL(location.href);name==='panel'?url.searchParams.delete('tab'):url.searchParams.set('tab',name);history.replaceState(null,'',url);}
    if(name==='programador')renderCalendar();
    if(name==='disponibilidad')renderAvailability();
  }
  tabs.forEach(tab=>tab.addEventListener('click',()=>activate(tab.dataset.tabTarget)));
  document.querySelector('[data-home-tabs]')?.addEventListener('keydown',event=>{if(!['ArrowLeft','ArrowRight'].includes(event.key))return;const index=tabs.indexOf(document.activeElement),next=(index+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;tabs[next].focus();activate(tabs[next].dataset.tabTarget);});
  const source=[...document.querySelectorAll('[data-dashboard-ticket]')];
  const kpis=[...document.querySelectorAll('[data-kpi]')],projectFilter=document.querySelector('[data-dashboard-project]'),drill=document.querySelector('#dashboard-drill');
  if(drill)document.body.append(drill);
  const active=t=>!['Resuelta','Cerrada'].includes(t.dataset.state);
  const predicates={total:()=>true,active,new:t=>t.dataset.state==='Nueva',working:t=>t.dataset.state==='En atención',waiting:t=>t.dataset.state==='En espera',escalated:t=>t.dataset.state==='Escalada',unassigned:t=>active(t)&&!t.dataset.assignee,high:t=>active(t)&&t.dataset.priority==='Alta',critical:t=>active(t)&&t.dataset.priority==='Crítica',overdue:t=>active(t)&&t.dataset.slaTone==='red',due:t=>active(t)&&t.dataset.slaTone==='yellow',nosla:t=>active(t)&&t.dataset.slaTone==='neutral',reopened:t=>active(t)&&t.dataset.reopened==='1',resolved:t=>t.dataset.state==='Resuelta',closed:t=>t.dataset.state==='Cerrada',ontime:t=>active(t)&&t.dataset.slaTone==='green'};
  function matching(key){return source.filter(t=>(!projectFilter?.value||t.dataset.project===projectFilter.value)&&predicates[key](t));}
  function refreshKpis(){for(const k of kpis)k.querySelector('[data-kpi-value]').textContent=matching(k.dataset.kpi).length;}
  projectFilter?.addEventListener('change',refreshKpis);
  let drillTickets=[];
  const drillSearch=drill?.querySelector('[data-dashboard-search]');
  function renderDrillRows(query=''){
    if(!drill)return;
    const q=query.trim().toLowerCase();
    const list=q?drillTickets.filter(t=>((t.dataset.folio||'')+' '+t.textContent+' '+(t.dataset.name||'')+' '+(t.dataset.state||'')).toLowerCase().includes(q)):drillTickets;
    const countEl=drill.querySelector('[data-dashboard-count]');
    if(countEl)countEl.textContent=list.length+(list.length===1?' incidencia':' incidencias');
    const results=drill.querySelector('[data-dashboard-results]');
    results.replaceChildren();
    for(const ticket of list){
      const row=document.createElement('a');
      row.href=ticket.getAttribute('href');
      row.className='sdesk-drill-row';
      const top=document.createElement('div');
      top.className='sdesk-drill-row-top';
      const folio=document.createElement('span');
      folio.className='sdesk-drill-folio';
      folio.textContent='#'+(ticket.dataset.folio||'');
      const title=document.createElement('strong');
      title.className='sdesk-drill-subject';
      title.textContent=ticket.textContent.trim();
      top.append(folio,title);
      const meta=document.createElement('div');
      meta.className='sdesk-drill-meta';
      const stateBadge=document.createElement('span');
      stateBadge.className='sdesk-drill-chip';
      stateBadge.textContent=ticket.dataset.state||'';
      const prio=document.createElement('span');
      prio.className='sdesk-drill-chip';
      prio.textContent=ticket.dataset.priority||'';
      const person=document.createElement('span');
      person.className='sdesk-drill-person';
      person.textContent=ticket.dataset.name||'Sin asignar';
      meta.append(stateBadge,prio,person);
      const arrow=document.createElement('span');
      arrow.className='sdesk-drill-arrow';
      arrow.setAttribute('aria-hidden','true');
      arrow.textContent='→';
      const main=document.createElement('div');
      main.className='sdesk-drill-row-main';
      main.append(top,meta);
      row.append(main,arrow);
      results.append(row);
    }
    if(!list.length){
      const p=document.createElement('p');
      p.className='sdesk-drill-empty';
      p.textContent=q?'Sin coincidencias para esa búsqueda.':'No hay incidencias para este indicador.';
      results.append(p);
    }
  }
  drillSearch?.addEventListener('input',()=>renderDrillRows(drillSearch.value));
  function showTickets(label,tickets){
    if(!drill)return;
    const heading=drill.querySelector('#dashboard-drill-title')||drill.querySelector('h2');
    if(heading)heading.textContent=label;
    drillTickets=tickets;
    if(drillSearch)drillSearch.value='';
    renderDrillRows('');
    if(!drill.open)drill.showModal();
  }
  for(const k of kpis)k.addEventListener('click',()=>showTickets(k.dataset.label,matching(k.dataset.kpi)));
  drill?.querySelectorAll('[data-dashboard-close]').forEach(b=>b.addEventListener('click',()=>drill.close()));
  if(drill&&!('closedBy' in HTMLDialogElement.prototype)){
    let out=false;
    const isOut=e=>{const r=drill.getBoundingClientRect();return e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom;};
    drill.addEventListener('pointerdown',e=>{out=isOut(e);});
    drill.addEventListener('pointerup',e=>{if(out&&isOut(e))drill.close();});
  }
  refreshKpis();
  document.querySelector('[data-fullscreen]')?.addEventListener('click',()=>document.fullscreenElement?document.exitFullscreen?.():document.querySelector('.layout main')?.requestFullscreen?.());

  const scheduler=document.querySelector('[data-scheduler]');
  function fitCalendar(){if(!scheduler||scheduler.closest('[hidden]'))return;const grid=scheduler.querySelector('[data-calendar-grid]');const weeks=Number(grid.dataset.weeks)||6;grid.style.removeProperty('height');const available=Math.floor(window.innerHeight-grid.getBoundingClientRect().top-14);if(window.innerWidth>=900&&available>=weeks*44)grid.style.height=available+'px';}
  window.addEventListener('resize',fitCalendar);scheduler?.querySelector('.reading-guide')?.addEventListener('toggle',fitCalendar);
  function renderCalendar(){
    if(!scheduler)return;
    const grid=scheduler.querySelector('[data-calendar-grid]');grid.replaceChildren();
    const year=calendarDate.getFullYear(),month=calendarDate.getMonth(),offset=new Date(year,month,1).getDay(),days=new Date(year,month+1,0).getDate();
    scheduler.querySelector('[data-calendar-month]').textContent=calendarDate.toLocaleDateString('es-MX',{month:'long',year:'numeric'});
    const kind=scheduler.querySelector('[data-calendar-kind]').value,user=scheduler.querySelector('[data-calendar-user]').value,state=scheduler.querySelector('[data-calendar-state]').value;
    const events=[...scheduler.querySelectorAll('[data-event]')].filter(item=>(!kind||item.dataset.kind===kind)&&(!user||item.dataset.user===user)&&(!state||item.dataset.state===state));
    const weeks=Math.ceil((offset+days)/7);
    grid.dataset.weeks=weeks;
    for(let index=0;index<weeks*7;index++){
      const article=document.createElement('article');article.className='calendar-day';
      if(index<offset||index>=offset+days){article.classList.add('is-empty');grid.append(article);continue;}
      const day=index-offset+1,date=new Date(year,month,day),label=document.createElement('strong');label.textContent=day;article.append(label);
      if(date.toDateString()===new Date().toDateString())article.classList.add('is-today');
      if([0,6].includes(date.getDay()))article.classList.add('is-weekend');
      const matches=events.filter(item=>{const d=new Date(Number(item.dataset.stamp)*1000);return d.getFullYear()===year&&d.getMonth()===month&&d.getDate()===day;});
      if(matches.length){const link=matches[0].cloneNode(true);link.hidden=false;link.classList.add('calendar-event',stateClass(matches[0].dataset.state));if(matches[0].dataset.priority==='Crítica')link.classList.add('priority-critical');if(matches[0].dataset.priority==='Alta')link.classList.add('priority-high');link.textContent=(matches[0].dataset.folio?matches[0].dataset.folio+' · ':'')+matches[0].textContent;article.append(link);}
      if(matches.length>1){const more=document.createElement('button');more.type='button';more.className='calendar-more';more.textContent='+'+(matches.length-1)+' más';more.addEventListener('click',()=>showTickets(date.toLocaleDateString('es-MX',{dateStyle:'long'}),matches));article.append(more);}
      grid.append(article);
    }
    fitCalendar();
  }
  scheduler?.querySelector('[data-calendar-prev]')?.addEventListener('click',()=>{calendarDate.setMonth(calendarDate.getMonth()-1);renderCalendar();});
  scheduler?.querySelector('[data-calendar-next]')?.addEventListener('click',()=>{calendarDate.setMonth(calendarDate.getMonth()+1);renderCalendar();});
  scheduler?.querySelector('[data-calendar-today]')?.addEventListener('click',()=>{calendarDate=new Date();calendarDate.setDate(1);renderCalendar();});
  scheduler?.querySelectorAll('select').forEach(select=>select.addEventListener('change',renderCalendar));

  const availability=document.querySelector('[data-availability]');
  let availabilityPage=0;const pageSize=()=>Math.max(4,Math.min(24,Math.floor((innerHeight-(availability?.querySelector('.availability-scroll')?.getBoundingClientRect().top||0)-85)/29)));
  availability?.querySelector('[data-availability-page-prev]')?.addEventListener('click',()=>{availabilityPage=Math.max(0,availabilityPage-1);renderAvailability();});
  availability?.querySelector('[data-availability-page-next]')?.addEventListener('click',()=>{availabilityPage++;renderAvailability();});
  window.addEventListener('resize',()=>{if(availability&&!availability.closest('[hidden]'))renderAvailability();});
  function renderAvailability(){
    if(!availability)return;
    const year=availabilityDate.getFullYear(),month=availabilityDate.getMonth(),days=new Date(year,month+1,0).getDate(),head=availability.querySelector('[data-availability-head]'),body=availability.querySelector('[data-availability-body]');head.replaceChildren();body.replaceChildren();
    availability.querySelector('[data-availability-month]').textContent=availabilityDate.toLocaleDateString('es-MX',{month:'long',year:'numeric'});
    const hr=document.createElement('tr'),first=document.createElement('th');first.textContent='Técnico';hr.append(first);
    for(let day=1;day<=days;day++){const cell=document.createElement('th'),d=new Date(year,month,day);cell.innerHTML='<small>'+'DLMMJVS'[d.getDay()]+'</small>'+day;if([0,6].includes(d.getDay()))cell.classList.add('is-weekend');if(d.toDateString()===new Date().toDateString())cell.classList.add('is-today');hr.append(cell);}head.append(hr);
    const user=availability.querySelector('[data-availability-user]').value,project=availability.querySelector('[data-availability-project]').value,loads=[...availability.querySelectorAll('[data-load]')].filter(load=>!project||load.dataset.project===project);
    const persons=[...availability.querySelectorAll('[data-person]')].filter(person=>!user||person.dataset.id===user),size=pageSize(),pages=Math.max(1,Math.ceil(persons.length/size));availabilityPage=Math.min(availabilityPage,pages-1);
    availability.querySelector('[data-availability-page-label]').textContent=persons.length?((availabilityPage*size+1)+'–'+Math.min((availabilityPage+1)*size,persons.length)+' de '+persons.length+' usuarios'):'Sin usuarios';
    availability.querySelector('[data-availability-page-prev]').disabled=availabilityPage===0;
    availability.querySelector('[data-availability-page-next]').disabled=availabilityPage>=pages-1;
    persons.slice(availabilityPage*size,(availabilityPage+1)*size).forEach(person=>{const row=document.createElement('tr'),name=document.createElement('th');const dot=document.createElement('span');dot.className='presence '+(person.dataset.active==='1'?'is-online':'');name.append(dot,document.createTextNode(person.dataset.name));row.append(name);for(let day=1;day<=days;day++){const cell=document.createElement('td'),d=new Date(year,month,day);if([0,6].includes(d.getDay()))cell.classList.add('is-weekend');if(d.toDateString()===new Date().toDateString())cell.classList.add('is-today');const count=loads.filter(load=>{const stamp=new Date(Number(load.dataset.stamp)*1000);return load.dataset.user===person.dataset.id&&stamp.getFullYear()===year&&stamp.getMonth()===month&&stamp.getDate()===day;}).length;if(count){cell.classList.add('is-busy');cell.textContent=count;cell.title=count+' solicitud(es) activa(s)';}row.append(cell);}body.append(row);});
  }
  availability?.querySelector('[data-availability-prev]')?.addEventListener('click',()=>{availabilityDate.setMonth(availabilityDate.getMonth()-1);renderAvailability();});
  availability?.querySelector('[data-availability-next]')?.addEventListener('click',()=>{availabilityDate.setMonth(availabilityDate.getMonth()+1);renderAvailability();});
  availability?.querySelector('[data-availability-today]')?.addEventListener('click',()=>{availabilityDate=new Date();availabilityDate.setDate(1);renderAvailability();});
  availability?.querySelectorAll('select').forEach(select=>select.addEventListener('change',()=>{availabilityPage=0;renderAvailability();}));
  activate(new URL(location.href).searchParams.get('tab')||'panel',false);
})();
