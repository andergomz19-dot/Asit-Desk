(() => {
  'use strict';
  const tabs=[...document.querySelectorAll('[data-tab-target]')],panels=[...document.querySelectorAll('[data-tab-panel]')];
  if(!tabs.length)return;
  const stateClass=value=>'state-'+value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,'-');
  let calendarDate=new Date();calendarDate.setDate(1);
  let availabilityDate=new Date();availabilityDate.setDate(1);
  function activate(name,update=true){
    if(!panels.some(panel=>panel.dataset.tabPanel===name))name='panel';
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
  document.querySelector('[data-dashboard-project]')?.addEventListener('change',event=>document.querySelectorAll('.compact-issue-table tr[data-project]').forEach(row=>row.hidden=Boolean(event.target.value&&row.dataset.project!==event.target.value)));
  document.querySelector('[data-fullscreen]')?.addEventListener('click',()=>document.fullscreenElement?document.exitFullscreen?.():document.querySelector('.layout main')?.requestFullscreen?.());

  const scheduler=document.querySelector('[data-scheduler]');
  function renderCalendar(){
    if(!scheduler)return;
    const grid=scheduler.querySelector('[data-calendar-grid]');grid.replaceChildren();
    const year=calendarDate.getFullYear(),month=calendarDate.getMonth(),offset=new Date(year,month,1).getDay(),days=new Date(year,month+1,0).getDate();
    scheduler.querySelector('[data-calendar-month]').textContent=calendarDate.toLocaleDateString('es-MX',{month:'long',year:'numeric'});
    const kind=scheduler.querySelector('[data-calendar-kind]').value,user=scheduler.querySelector('[data-calendar-user]').value,state=scheduler.querySelector('[data-calendar-state]').value;
    const events=[...scheduler.querySelectorAll('[data-event]')].filter(item=>(!kind||item.dataset.kind===kind)&&(!user||item.dataset.user===user)&&(!state||item.dataset.state===state));
    for(let index=0;index<offset+days;index++){
      const article=document.createElement('article');article.className='calendar-day';
      if(index<offset){article.classList.add('is-empty');grid.append(article);continue;}
      const day=index-offset+1,date=new Date(year,month,day),label=document.createElement('strong');label.textContent=day;article.append(label);
      if(date.toDateString()===new Date().toDateString())article.classList.add('is-today');
      if([0,6].includes(date.getDay()))article.classList.add('is-weekend');
      events.filter(item=>{const d=new Date(Number(item.dataset.stamp)*1000);return d.getFullYear()===year&&d.getMonth()===month&&d.getDate()===day;}).slice(0,4).forEach(item=>{const link=item.cloneNode(true);link.hidden=false;link.classList.add('calendar-event',stateClass(item.dataset.state));if(item.dataset.priority==='Crítica')link.classList.add('priority-critical');if(item.dataset.priority==='Alta')link.classList.add('priority-high');link.textContent=(item.dataset.folio?item.dataset.folio+' · ':'')+item.textContent;article.append(link);});
      grid.append(article);
    }
  }
  scheduler?.querySelector('[data-calendar-prev]')?.addEventListener('click',()=>{calendarDate.setMonth(calendarDate.getMonth()-1);renderCalendar();});
  scheduler?.querySelector('[data-calendar-next]')?.addEventListener('click',()=>{calendarDate.setMonth(calendarDate.getMonth()+1);renderCalendar();});
  scheduler?.querySelector('[data-calendar-today]')?.addEventListener('click',()=>{calendarDate=new Date();calendarDate.setDate(1);renderCalendar();});
  scheduler?.querySelectorAll('select').forEach(select=>select.addEventListener('change',renderCalendar));

  const availability=document.querySelector('[data-availability]');
  function renderAvailability(){
    if(!availability)return;
    const year=availabilityDate.getFullYear(),month=availabilityDate.getMonth(),days=new Date(year,month+1,0).getDate(),head=availability.querySelector('[data-availability-head]'),body=availability.querySelector('[data-availability-body]');head.replaceChildren();body.replaceChildren();
    availability.querySelector('[data-availability-month]').textContent=availabilityDate.toLocaleDateString('es-MX',{month:'long',year:'numeric'});
    const hr=document.createElement('tr'),first=document.createElement('th');first.textContent='Técnico';hr.append(first);
    for(let day=1;day<=days;day++){const cell=document.createElement('th'),d=new Date(year,month,day);cell.innerHTML='<small>'+'DLMMJVS'[d.getDay()]+'</small>'+day;if([0,6].includes(d.getDay()))cell.classList.add('is-weekend');if(d.toDateString()===new Date().toDateString())cell.classList.add('is-today');hr.append(cell);}head.append(hr);
    const user=availability.querySelector('[data-availability-user]').value,project=availability.querySelector('[data-availability-project]').value,loads=[...availability.querySelectorAll('[data-load]')].filter(load=>!project||load.dataset.project===project);
    [...availability.querySelectorAll('[data-person]')].filter(person=>!user||person.dataset.id===user).forEach(person=>{const row=document.createElement('tr'),name=document.createElement('th');const dot=document.createElement('span');dot.className='presence '+(person.dataset.active==='1'?'is-online':'');name.append(dot,document.createTextNode(person.dataset.name));row.append(name);for(let day=1;day<=days;day++){const cell=document.createElement('td'),d=new Date(year,month,day);if([0,6].includes(d.getDay()))cell.classList.add('is-weekend');if(d.toDateString()===new Date().toDateString())cell.classList.add('is-today');const count=loads.filter(load=>{const stamp=new Date(Number(load.dataset.stamp)*1000);return load.dataset.user===person.dataset.id&&stamp.getFullYear()===year&&stamp.getMonth()===month&&stamp.getDate()===day;}).length;if(count){cell.classList.add('is-busy');cell.textContent=count;cell.title=count+' solicitud(es) activa(s)';}row.append(cell);}body.append(row);});
  }
  availability?.querySelector('[data-availability-prev]')?.addEventListener('click',()=>{availabilityDate.setMonth(availabilityDate.getMonth()-1);renderAvailability();});
  availability?.querySelector('[data-availability-next]')?.addEventListener('click',()=>{availabilityDate.setMonth(availabilityDate.getMonth()+1);renderAvailability();});
  availability?.querySelector('[data-availability-today]')?.addEventListener('click',()=>{availabilityDate=new Date();availabilityDate.setDate(1);renderAvailability();});
  availability?.querySelectorAll('select').forEach(select=>select.addEventListener('change',renderAvailability));
  activate(new URL(location.href).searchParams.get('tab')||'panel',false);
})();
