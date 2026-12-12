(() => {
  'use strict';
  const root = document.querySelector('#triage');
  if (!root) return;
  const $ = q => root.querySelector(q);
  const data = JSON.parse($('#triage-data').textContent);
  const tbody = $('tbody'), rows = [...tbody.querySelectorAll('tr[data-id]')];
  const filters = [...root.querySelectorAll('[data-filter]')];
  const dialog = $('#chooser'), save = $('#save'), feedback = $('#feedback');
  const labels = {solicitante:'Solicitante',area:'Área',responsable:'Responsable',estatus:'Estatus',prioridad:'Prioridad',kind:'Clasificación'};
  const compare = new Intl.Collator('es',{numeric:true,sensitivity:'base'}).compare;
  const normalize = s => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  let sortKey = '', direction = 1, editor = null;
  const stateLabel = value => data.state_labels?.[value] || value;
  function label(row,key) {
    if (key==='estatus') return stateLabel(row.dataset.estatus || '');
    if(key==='kind')return data.kind_names?.[row.dataset.kind]||row.dataset.kind||'Clasificar';
    if (key==='responsable') return data.names[row.dataset.responsable] || 'Sin asignar';
    return row.dataset[key] || (key==='area' ? 'Sin área' : '');
  }
  const filterModal=$('#filters-modal'), filterButton=document.querySelector('#open-filters');
  const filterSets=[...root.querySelectorAll('[data-filter-group]')];
  function readFields(){
    return {
      search:$('#search')?$('#search').value:'',
      group:$('#group')?$('#group').value:'',
      selected:filters.map(f=>f.tagName==='SELECT'?f.value:f.checked)
    };
  }
  let committed=readFields();
  function updateGroupCounts(){
    for(const set of filterSets){
      const choices=[...set.querySelectorAll('[data-filter]')];
      const count=choices.filter(f=>f.tagName==='SELECT'?f.value!=='__all__':f.checked).length;
      const badge=set.querySelector('.filter-group-count');
      if(badge) badge.textContent=count?String(count):'';
    }
  }
  function restoreFields(){
    if($('#search')) $('#search').value=committed.search;
    if($('#group')) $('#group').value=committed.group;
    filters.forEach((f,i)=>{
      if(f.tagName==='SELECT') f.value=committed.selected[i];
      else f.checked=committed.selected[i];
    });
    updateGroupCounts();
  }
  function clearFields(){
    if($('#search')) $('#search').value='';
    if($('#quick-search')) $('#quick-search').value='';
    if($('#group')) $('#group').value='';
    filters.forEach(f=>{
      if(f.tagName==='SELECT') f.value='__all__';
      else f.checked=false;
    });
    updateGroupCounts();
  }
  for(const set of filterSets){
    for(const [selector,checked] of [['[data-check-all]',true],['[data-check-none]',false]]){
      const btn=set.querySelector(selector);
      if(btn) btn.onclick=()=>{set.querySelectorAll('[data-filter]').forEach(f=>{if(f.tagName!=='SELECT')f.checked=checked;});updateGroupCounts();};
    }
    set.addEventListener('change',updateGroupCounts);
  }
  updateGroupCounts();
  function apply() {
    const q = normalize(committed.search), group = committed.group;
    const active = new Map();
    const viewName = root.dataset.ticketView || 'todas';
    let includeClosed = viewName === 'resueltas' || viewName === 'reasignadas';
    const terminalStates = ['Resuelta','Cerrada'];
    let activeCount = 0;
    filters.forEach((f,i)=>{
      const val = committed.selected[i];
      const key = f.dataset.filter;
      if(f.tagName==='SELECT'){
        if(val==='__all__') return;
        activeCount++;
        if(key==='estatus'){
          includeClosed = true;
          if(val==='__all_states__') return;
          if(val==='__active__'){ includeClosed = false; return; }
          if(val==='__closed__'){ active.set('estatus', new Set(['Resuelta','Cerrada'])); return; }
        }
        if(!active.has(key)) active.set(key,new Set());
        active.get(key).add(val);
      } else {
        if(!val) return;
        activeCount++;
        if(key==='estatus') includeClosed = true;
        if(!active.has(key)) active.set(key,new Set());
        active.get(key).add(f.value);
      }
    });
    tbody.querySelectorAll('.group-title').forEach(el => el.remove());
    const ordered = [...rows];
    if (sortKey) ordered.sort((a,b) => {
      if (sortKey==='prioridad') return direction*(a.dataset.priorityWeight-b.dataset.priorityWeight);
      if (sortKey==='elapsed') return direction*((Number(b.dataset.createdTs)||0)-(Number(a.dataset.createdTs)||0));
      return direction*compare(label(a,sortKey),label(b,sortKey));
    });
    const visible = ordered.filter(row => {
      const terminal = terminalStates.includes(row.dataset.estatus);
      const match = (includeClosed || !terminal) && (viewName !== 'resueltas' || terminal) && [...active].every(([key,values])=>values.has(row.dataset[key]??''));
      // Search on the server also matches historic folios and internal numeric IDs.
      const hit = match && (root.dataset.serverPaginated === '1' || ['ticket','asunto',...Object.keys(labels)].some(k=>normalize(label(row,k)).includes(q))||normalize(row.dataset.historicFolio||'').includes(q));
      row.hidden = !hit;
      return hit;
    });
    const groups = new Map();
    for (const row of visible) {
      const name = group ? label(row,group) : '';
      if (!groups.has(name)) groups.set(name,[]);
      groups.get(name).push(row);
    }
    for (const [name,members] of groups) {
      if (group) {
        const header = tbody.insertRow(); header.className='group-title';
        const cell = header.insertCell(); cell.colSpan=root.querySelectorAll('thead th').length; cell.textContent=name+' ('+members.length+')';
      }
      tbody.append(...members);
    }
    const isServerPaginated = root.dataset.serverPaginated === '1';
    if (!isServerPaginated) {
      $('#count').textContent='Mostrando '+visible.length+' de '+rows.length+' incidencias';
      $('#empty').hidden=!!visible.length;
      const count=activeCount+Number(!!q)+Number(!!group);
      $('#reset').hidden=!count;
      filterButton.querySelector('#filter-count').hidden=!count;
      filterButton.querySelector('#filter-count').textContent=String(count);
      filterButton.setAttribute('aria-label',count?'Filtros ('+count+' activos)':'Filtros');
    }
    syncSelection();
    root.dispatchEvent(new Event('triage:filtered'));
  }
  filterButton.onclick=()=>{
    restoreFields();
    root.dispatchEvent(new Event('triage:filtered'));
    filterModal.showModal();filterButton.setAttribute('aria-expanded','true');
    const firstCtrl = filterModal.querySelector('select, input:not([type=hidden])');
    if (firstCtrl) firstCtrl.focus();
  };
  function dismissFilters(){restoreFields();filterModal.close();}
  $('#close-filters').onclick=dismissFilters;
  $('#cancel-filters').onclick=dismissFilters;
  filterModal.addEventListener('cancel',e=>{e.preventDefault();dismissFilters();});
  filterModal.addEventListener('close',()=>{filterButton.setAttribute('aria-expanded','false');filterButton.focus({preventScroll:true});});
  const serverPaginated = root.dataset.serverPaginated === '1';
  const view = root.dataset.ticketView || 'todas';
  function currentViewParams() {
    const params = new URLSearchParams();
    if (view !== 'todas') params.set('vista', view);
    return params;
  }
  function navigateWithFilters() {
    const params = currentViewParams();
    const qVal = (quickSearch ? quickSearch.value : ($('#search')?.value || '')).trim();
    if (qVal) params.set('q', qVal);
    filters.forEach(f => {
      if (f.tagName === 'SELECT' && f.name && f.value !== '__all__') {
        params.set(f.name, f.value);
      }
    });
    const grp = $('#group')?.value || '';
    if (grp) params.set('group', grp);
    const qs = params.toString();
    window.location.href = qs ? ('/incidencias?' + qs) : '/incidencias';
  }
  const quickSearch = $('#quick-search');
  let searchTimer = null;
  const viewForm = document.querySelector('#incident-view-form');
  if (viewForm) viewForm.querySelector('select').addEventListener('change', () => {
    clearTimeout(searchTimer);
    if (quickSearch) {
      let query = viewForm.querySelector('[name=q]');
      if (!query) {
        query = document.createElement('input');
        query.type = 'hidden';
        query.name = 'q';
        viewForm.append(query);
      }
      query.value = quickSearch.value.trim();
    }
    viewForm.requestSubmit();
  });
  const runSearch = () => {
    if ($('#search') && quickSearch) $('#search').value = quickSearch.value;
    if (quickSearch) committed.search = quickSearch.value;
    clearTimeout(searchTimer);
    if (serverPaginated) navigateWithFilters();
    else apply();
  };
  const clearSearchBtn = $('#clear-search');
  const syncClearSearch = () => {
    if (clearSearchBtn && quickSearch) clearSearchBtn.hidden = !quickSearch.value;
  };
  if (quickSearch) {
    syncClearSearch();
    quickSearch.addEventListener('input', () => {
      if ($('#search')) $('#search').value = quickSearch.value;
      committed.search = quickSearch.value;
      syncClearSearch();
      if (!serverPaginated) apply();
    });
    quickSearch.addEventListener('keydown', e => {
      if (e.key === 'Enter') {
        e.preventDefault();
        runSearch();
      }
    });
  }
  if (clearSearchBtn && quickSearch) {
    clearSearchBtn.addEventListener('click', () => {
      quickSearch.value = '';
      if ($('#search')) $('#search').value = '';
      committed.search = '';
      syncClearSearch();
      runSearch();
    });
  }
  $('#run-search')?.addEventListener('click', runSearch);
  $('#filters-form').addEventListener('submit',e=>{
    e.preventDefault();
    if (serverPaginated) {
      filterModal.close();
      navigateWithFilters();
      return;
    }
    committed=readFields();
    if(quickSearch) quickSearch.value=committed.search;
    filterModal.close();apply();
  });
  const eraseBtn = $('#erase');
  if (eraseBtn) eraseBtn.onclick=()=>{if($('#search'))$('#search').value='';if(quickSearch)quickSearch.value='';};
  $('#modal-reset').onclick=clearFields;
  $('#reset').onclick=()=>{
    if (serverPaginated) {
      const qs = currentViewParams().toString();
      window.location.href = '/incidencias' + (qs ? '?' + qs : '');
      return;
    }
    clearFields();if(quickSearch)quickSearch.value='';committed=readFields();apply();
  };
  root.querySelectorAll('[data-sort]').forEach(btn=>btn.onclick=()=>{
    direction=sortKey===btn.dataset.sort?-direction:1;
    sortKey=btn.dataset.sort;
    root.querySelectorAll('[data-sort]').forEach(b=>{
      const on=b===btn;
      b.parentNode.setAttribute('aria-sort',on?(direction===1?'ascending':'descending'):'none');
      const arrow=b.querySelector('span:not(.sort-ico)');
      if(!b.querySelector('.sort-ico') && arrow) arrow.textContent=on?(direction===1?'↑':'↓'):'↕';
    });
    apply();
  });
  const node=(tag,text,cls)=>{ const el=document.createElement(tag); el.textContent=text; if(cls) el.className=cls; return el; };
  function shortName(name) {
    const text=String(name||'').trim();
    const parts=text.split(/\s+/).filter(Boolean);
    if(text.length>22 && parts.length>=3) return parts.slice(0,-1).join(' ')+' '+parts[parts.length-1][0].toUpperCase()+'.';
    return text;
  }
  function userParts(id,name,status,withInitial=false) {
    const badge=node('small',data.directory.labels[status]); badge.dataset.presence=status;
    if(withInitial) {
      const labelEl=node('span',shortName(name),'cell-name');
      labelEl.title=name;
      return [node('i',name.trim().split(/\s+/).slice(0,2).map(w=>w[0]).join(''),'initial'),labelEl,badge];
    }
    return [node('span',name,'cell-name'),badge];
  }
  const statusIcons={'Nueva':'status-nueva','En atención':'status-en-atencion','En espera':'status-en-espera','Escalada':'status-escalada','Resuelta':'status-resuelta','Cerrada':'status-cerrada'};
  const priorityIcons={'Baja':'priority-baja','Media':'priority-media','Alta':'priority-alta','Crítica':'priority-critica'};
  const areaKey=s=>String(s||'').trim().toLowerCase().replace(/^atención a clientes \(cat\)$/,'cat');
  function cellArt(cell,k,name,statusCode) {
    if(k==='area'){
      const color=data.area_colors?.[areaKey(name)];
      if(typeof color==='string' && /^#[0-9a-f]{6}$/i.test(color))cell.style.setProperty('--department-color',color);
      else cell.style.removeProperty('--department-color');
    }
    const icon=k==='estatus'?statusIcons[statusCode]:k==='prioridad'?priorityIcons[name]:({kind:'tags',responsable:'asignar'})[k];
    if(icon){cell.classList.add('asit-action-art');if(cell.dataset.asitAction!==icon)cell.dataset.asitAction=icon;}
    else{cell.classList.remove('asit-action-art');delete cell.dataset.asitAction;}
  }
  for(const row of rows)for(const cell of row.querySelectorAll('[data-cell]'))cellArt(cell,cell.dataset.cell,label(row,cell.dataset.cell),row.dataset.estatus);
  function paint(row) {
    for (const cell of row.querySelectorAll('[data-cell]')) {
      const k=cell.dataset.cell, name=label(row,k);
      cellArt(cell,k,name,row.dataset.estatus);
      if(k==='responsable' && row.dataset.responsable!=='ninguno') {
        const id=row.dataset.responsable;
        cell.replaceChildren(...userParts(id,name,presence.get(id)||'offline',true));
      } else cell.replaceChildren(node('span',name,'cell-name'));
    }
  }
  let presence=new Map();
  function indexDirectory() {
    presence=new Map();
    for(const group of Object.values(data.directory.users)) for(const u of group) {
      presence.set(u.id,u.presence); data.names[u.id]=u.name;
    }
  }
  indexDirectory();
  function options({row,key}) {
    if(key==='responsable') {
      if(!row.dataset.area) return [];
      const people = Object.entries(data.directory.users).filter(([area])=>areaKey(area)===areaKey(row.dataset.area)).flatMap(([,users])=>users);
      return [{id:'ninguno',name:'Sin asignar'},...people.filter(u=>String(u.project)===row.dataset.project)];
    }
    if(key==='kind'){
      const norm=s=>String(s||'').toLowerCase().replace(/^atención a clientes \(cat\)$/,'cat');
      return [...(data.directory.initial_classifier===false?[]:[{id:'',name:'Sin clasificación'}]),...(data.closure?.classifications||[]).filter(c=>(c.project===null||String(c.project)===row.dataset.project)&&c.areas.some(a=>norm(a)===norm(row.dataset.area))).map(c=>({id:c.code,name:(c.subarea?c.subarea+' · ':'')+c.name}))];
    }
    const values=key==='area'?data.directory.areas:key==='estatus'?data.states:(data.active_priorities||data.priorities);
    return values.map(id=>({id,name:key==='estatus'?stateLabel(id):id}));
  }
  const terminal = s => ['Resuelta','Cerrada'].includes(s);
  function closureFields(ctx) {
    const list=$('#choices');
    list.querySelector('.quick-closure')?.remove();
    ctx.closure=null;
    if(ctx.key!=='estatus'||!terminal(ctx.staged)||ctx.staged===ctx.row.dataset.estatus)return;
    const row=ctx.row, catalog=data.closure||{}, box=node('div','','quick-closure');
    const norm=s=>String(s||'').trim().toLowerCase().replace(/^atención a clientes \(cat\)$/,'cat');
    const kinds=(catalog.classifications||[]).filter(c=>(c.project===null||String(c.project)===row.dataset.project)&&c.areas.some(a=>norm(a)===norm(row.dataset.area)));
    const people=options({row,key:'responsable'}).filter(p=>p.id!=='ninguno');
    const assigned=people.find(p=>p.id===row.dataset.responsable);
    const kind=kinds.find(c=>c.code===row.dataset.kind);
    const clients=Object.entries(catalog.clients||{}).filter(([id])=>!row.dataset.closureClient||id===row.dataset.closureClient);
    const solutions=catalog.solutions||[];
    box.append(node('strong','Datos de resolución y cierre'));
    if(!row.dataset.area||!people.length||!kinds.length||!clients.length||!solutions.length){
      box.append(node('p','Completa primero el área, la clasificación y los responsables autorizados. No se guardará el cierre.'));
      list.append(box);save.disabled=true;position();return;
    }
    const fields={};
    const previous=data.closure_records?.[row.dataset.id]||{};
    function select(key,label,items,preset,locked=false){
      const wrap=node('label',label), el=node('select','');
      el.required=true;el.name=key;
      const blank=node('option','Selecciona…');blank.value='';el.append(blank);
      for(const [value,text] of items){const opt=node('option',text);opt.value=value;el.append(opt);}
      if(items.some(([id])=>id===preset))el.value=preset;
      el.disabled=locked;wrap.append(el);box.append(wrap);fields[key]=el;
    }
    select('closure_client','Cliente',clients,row.dataset.closureClient||previous.client||'',!!row.dataset.closureClient);
    select('closure_resolver','Resolvió',people.map(p=>[p.id,p.name]),assigned?.id||String(previous.resolver||''),!!assigned);
    select('closure_classification','Clasificación',kinds.map(c=>[c.code,(c.subarea?c.subarea+' · ':'')+c.name]),kind?.code||previous.classification||'',!!kind);
    select('closure_solution','Tipo de solución',solutions.map(s=>[s.code,s.name]),previous.solution_code||'');
    const wrap=node('label','Respuesta al solicitante'), body=node('textarea','');
    body.name='body';body.required=true;body.maxLength=4000;body.rows=3;wrap.append(body);box.append(wrap);fields.body=body;
    ctx.closure=fields;
    list.append(box);position();
  }
  function choose(ctx) {
    const list=$('#choices');
    list.replaceChildren();
    const choices=options(ctx);
    if(!choices.length) list.append(node('p','Selecciona primero el área de la incidencia.'));
    if(ctx.key==='responsable' && choices.length===1) {
      const msg=node('p','No hay responsables activos de esta área con permiso de gestión y acceso al proyecto de la incidencia.','assignment-empty');
      msg.setAttribute('role','status');
      list.append(msg);
      if(data.directory.admin) {
        const link=node('a','Revisar usuarios y acceso a proyectos');
        link.href='/usuarios';
        list.append(link);
      }
    }
    choices.forEach((opt, idx) => {
      const b=node('button',opt.name);
      if(ctx.key==='estatus'||ctx.key==='prioridad')cellArt(b,ctx.key,opt.name,opt.id);
      else if(opt.presence) b.replaceChildren(...userParts(opt.id,opt.name,opt.presence));
      else {
        const ico=document.createElementNS('http://www.w3.org/2000/svg','svg');
        ico.setAttribute('viewBox','0 0 24 24');
        ico.setAttribute('width','16');
        ico.setAttribute('height','16');
        ico.setAttribute('fill','none');
        ico.setAttribute('stroke','currentColor');
        ico.setAttribute('stroke-width','1.8');
        ico.setAttribute('stroke-linecap','round');
        ico.setAttribute('stroke-linejoin','round');
        ico.setAttribute('aria-hidden','true');
        ico.style.flexShrink='0';
        ico.style.color='#475569';
        ico.innerHTML=ctx.key==='area'
          ?'<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>'
          :'<circle cx="12" cy="8" r="4"/><path d="M5 20a7 7 0 0 1 14 0"/>';
        b.prepend(ico);
      }
      b.setAttribute('aria-pressed',String(ctx.staged===opt.id));
      b.onclick=()=>{
        list.querySelectorAll('button').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
        ctx.staged=opt.id; $('#pending').textContent=opt.name;
        save.disabled=ctx.staged===ctx.row.dataset[ctx.key];
        closureFields(ctx);
        
      };
      list.append(b);
      if(idx===0 && (opt.id==='ninguno' || opt.id==='') && choices.length>1) {
        const hr=document.createElement('hr');
        hr.setAttribute('aria-hidden','true');
        list.append(hr);
      }
    });
  }
  function position() {
    if(!editor || !dialog.open) return;
    const r=editor.button.getBoundingClientRect(), box=dialog.getBoundingClientRect();
    dialog.style.left=Math.max(8,Math.min(innerWidth-box.width-8,r.left))+'px';
    dialog.style.top=Math.max(8,Math.min(innerHeight-box.height-8,r.bottom+box.height+8<=innerHeight?r.bottom+4:r.top-box.height-4))+'px';
  }
  function close() {
    if(!editor) return;
    const {button}=editor; editor=null; dialog.close(); button.setAttribute('aria-expanded','false'); button.focus({preventScroll:true});
  }
  let lastRefresh=0;
  async function refresh() {
    const request=++lastRefresh;
    try {
      const res=await fetch('/api/incidencias/presencia-areas',{headers:{Accept:'application/json'},cache:'no-store'});
      if(!res.ok) return;
      const directory=await res.json();
      if(request!==lastRefresh) return;
      data.directory=directory; indexDirectory(); rows.forEach(paint);
      if(editor?.key==='responsable' && !editor.saving) {
        choose(editor); position();
      }
    } catch { /* Se conserva la última lectura disponible. */ }
  }
  tbody.addEventListener('click',e=>{
    const button=e.target.closest('button[data-cell]');
    if(!button || (button.dataset.cell==='estatus'&&!data.directory.admin) || editor?.saving) return;
    if(editor) close();
    const row=button.closest('tr'),key=button.dataset.cell;
    editor={row,key,button,staged:row.dataset[key],saving:false};
    button.setAttribute('aria-expanded','true'); $('#chooser-title').textContent=labels[key]+' · '+row.dataset.ticket;
    $('#pending').textContent=label(row,key); save.disabled=true;
    choose(editor); dialog.showModal(); position(); ($('#choices button[aria-pressed=true]')||$('#dismiss')).focus({preventScroll:true});
    if(key==='responsable') refresh();
  });
  $('#dismiss').onclick=()=>{if(!editor?.saving) close();};
  document.addEventListener('pointerdown',e=>{if(editor && !editor.saving && !dialog.contains(e.target) && !e.target.closest('button[data-cell]')) close();});
  window.addEventListener('resize',position);
  document.addEventListener('scroll',position,true);
  dialog.addEventListener('cancel',e=>{e.preventDefault();if(!editor?.saving) close();});
  dialog.addEventListener('click',e=>{
    if(e.target!==dialog || editor?.saving) return;
    const r=dialog.getBoundingClientRect();
    if(e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) close();
  });
  dialog.addEventListener('keydown',e=>{
    if(e.key==='Escape' && !editor?.saving) {e.preventDefault();close();}
    if(e.key==='Enter' && !save.disabled && (e.target===save || e.target.getAttribute('aria-pressed')==='true')) {e.preventDefault();save.click();}
  });
  save.onclick=async()=>{
    const ctx=editor;
    if(!ctx || ctx.saving || save.disabled) return;
    const {row,key,staged}=ctx;
    const extra={};
    if(key==='estatus'&&terminal(staged)){
      if(!ctx.closure)return;
      for(const [name,el] of Object.entries(ctx.closure)){
        if(!el.value.trim()){el.reportValidity();el.focus();return;}
        extra[name]=el.value;
      }
    }
    ctx.saving=true; save.disabled=true; row.setAttribute('aria-busy','true');
    $('#choices').inert=true; $('#pending').textContent='Guardando…';
    try {
      const r=await fetch('/incidencias/'+row.dataset.id+'/quick-update',{method:'POST',
        headers:{'Content-Type':'application/json','X-CSRFToken':data.csrf,Accept:'application/json'},
        body:JSON.stringify({campo:key,valor:staged==='ninguno'?'':staged,version:Number(row.dataset.version),...extra})});
      const result=await r.json();
      if(!r.ok) throw new Error(result.error||'Error al guardar.');
      const {closure: savedClosure,sla,...rowResult}=result;
      if(sla)window.AsitSla?.update(row.querySelector('[data-sla]'),sla,result.area,result.estatus);
      Object.assign(row.dataset,rowResult,{responsable:result.responsable||'ninguno',priorityWeight:data.priorities.indexOf(result.prioridad)+1});
      if(result.closure) data.closure_records[row.dataset.id]=result.closure;
      paint(row); close(); apply(); row.classList.remove('saved'); void row.offsetWidth; row.classList.add('saved');
      feedback.textContent=row.dataset.ticket+' · Cambio guardado.';
      if (serverPaginated && view !== 'todas' && ['responsable','estatus','area'].includes(key)) window.location.reload();
    } catch(err) {
      close(); feedback.textContent=err.message||'No se pudo confirmar el guardado. Actualiza la bandeja.';
    } finally {row.removeAttribute('aria-busy'); $('#choices').inert=false;}
  };
  const selectAll=$('#select-visible-incidents');
  const selectionTools=$('#incident-selection-tools');
  const deleteDialog=$('#incident-delete-dialog');
  let deletionSnapshot=[], deleting=false, deletionUncertain=false;
  function checkedRows(){return rows.filter(r=>!r.hidden&&r.querySelector('.incident-row-check')?.checked);}
  function syncSelection(){
    if(!selectAll)return;
    const visible=rows.filter(r=>!r.hidden);
    for(const row of rows){
      const check=row.querySelector('.incident-row-check');
      if(row.hidden)check.checked=false;
      row.classList.toggle('incident-selected',check.checked);
    }
    const n=checkedRows().length;
    selectAll.checked=visible.length>0&&n===visible.length;
    selectAll.indeterminate=n>0&&n<visible.length;
    selectAll.disabled=!visible.length||deletionUncertain;
    selectionTools.hidden=!n;
    $('#incident-selected-count').textContent=n+' seleccionadas';
    const mergeBtn=$('#merge-incident-selection');
    if(mergeBtn) mergeBtn.disabled=n<2||n>50||deletionUncertain;
    const delBtn=$('#delete-incident-selection');
    if(delBtn){
      delBtn.disabled=n>2000||deletionUncertain;
      delBtn.title=n>2000?'Filtra hasta 2000 incidencias por operación':'Eliminar solo las incidencias marcadas';
    }
  }
  const toastEl = $('#sdesk-toast'), toastMsg = $('#sdesk-toast-msg'), toastClose = $('#sdesk-toast-close');
  let toastTimer = null;
  function hideToast() {
    if (!toastEl) return;
    toastEl.classList.remove('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 180);
  }
  function showToast(message) {
    if (!toastEl || !toastMsg) return;
    clearTimeout(toastTimer);
    toastMsg.textContent = message;
    toastEl.hidden = false;
    void toastEl.offsetWidth;
    toastEl.classList.add('is-visible');
    toastTimer = setTimeout(hideToast, 4500);
  }
  if (toastClose) toastClose.onclick = hideToast;
  const deletedParam = Number(new URLSearchParams(window.location.search).get('eliminadas') || 0);
  if (deletedParam > 0) {
    showToast(deletedParam === 1 ? 'Se eliminó 1 incidencia correctamente.' : 'Se eliminaron ' + deletedParam + ' incidencias correctamente.');
    const cleanUrl = new URL(window.location.href);
    cleanUrl.searchParams.delete('eliminadas');
    window.history.replaceState({}, '', cleanUrl.pathname + cleanUrl.search + cleanUrl.hash);
  }
  if(selectAll){
    selectAll.addEventListener('change',()=>{
      for(const row of rows)row.querySelector('.incident-row-check').checked=!row.hidden&&selectAll.checked;
      syncSelection();
    });
    tbody.addEventListener('change',event=>{if(event.target.matches('.incident-row-check'))syncSelection();});
    $('#clear-incident-selection').onclick=()=>{for(const row of rows)row.querySelector('.incident-row-check').checked=false;syncSelection();};
    const mergeBtn=$('#merge-incident-selection'), mergeDlg=$('#incident-merge-dialog');
    if(mergeBtn && mergeDlg){
      const form=$('#incident-merge-form'), principal=$('#incident-merge-principal');
      const confirm=$('#incident-merge-confirmation'), submit=$('#confirm-incident-merge');
      const error=$('#incident-merge-error'), cancel=$('#cancel-incident-merge');
      let snapshot=[], sending=false, refreshRequired=false;
      mergeBtn.onclick=()=>{
        const selected=checkedRows();
        if(selected.length<2||selected.length>50)return;
        form.reset(); error.textContent=''; refreshRequired=false; submit.disabled=false;
        principal.replaceChildren(new Option('Selecciona el folio que se conservará',''));
        for(const row of selected){
          principal.append(new Option(row.dataset.ticket+' · '+row.dataset.asunto,row.dataset.id));
        }
        snapshot=selected.map(row=>({id:Number(row.dataset.id),version:Number(row.dataset.version)}));
        mergeDlg.showModal();
      };
      cancel.onclick=()=>mergeDlg.close();
      mergeDlg.addEventListener('cancel',event=>{if(sending)event.preventDefault();});
      form.onsubmit=async event=>{
        event.preventDefault();
        if(sending||refreshRequired||!confirm.checked||!principal.value)return;
        sending=true; submit.disabled=true; cancel.disabled=true; error.textContent='';
        try{
          const res=await fetch('/api/admin/incidencias/unir-seleccion',{
            method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':data.csrf},
            body:JSON.stringify({selection:snapshot,principal:Number(principal.value),confirmed:true})
          });
          const payload=await res.json();
          if(!res.ok){error.textContent=payload.error||'No se pudieron unir las incidencias.';return;}
          if(!Number.isInteger(payload.principal))throw new Error();
          window.location.assign('/incidencias/'+payload.principal+'?resultado=unida');
          refreshRequired=true;
        }catch{
          refreshRequired=true;
          error.textContent='No se pudo confirmar el resultado. Actualiza el listado antes de repetir.';
        }finally{
          sending=false; submit.disabled=refreshRequired; cancel.disabled=false;
        }
      };
    }
    if (deleteDialog && $('#delete-incident-selection')) {
      const submit=$('#confirm-incident-delete'), error=$('#incident-delete-error');
      function validateDeletion(){
        submit.disabled=deleting||deletionUncertain||!deletionSnapshot.length;
      }
      $('#delete-incident-selection').onclick=()=>{
        if(deleting||deletionUncertain)return;
        deletionSnapshot=checkedRows().map(r=>({id:Number(r.dataset.id),version:Number(r.dataset.version),folio:r.dataset.ticket,state:r.dataset.estatus}));
        if(!deletionSnapshot.length||deletionSnapshot.length>2000)return;
        $('#incident-delete-summary').textContent='Incidencias seleccionadas: '+deletionSnapshot.length;
        $('#incident-delete-list').replaceChildren(...deletionSnapshot.map(e=>node('li','#'+e.folio.replace(/^#+/,'')+' · '+stateLabel(e.state))));
        error.textContent='';validateDeletion();deleteDialog.showModal();
      };
      const cancel=()=>{if(!deleting)deleteDialog.close();};
      $('#cancel-incident-delete').onclick=cancel;$('#cancel-incident-delete-bottom').onclick=cancel;
      deleteDialog.addEventListener('cancel',event=>{event.preventDefault();cancel();});
      $('#incident-delete-form').addEventListener('submit',async event=>{
        event.preventDefault();validateDeletion();if(submit.disabled)return;
        deleting=true;validateDeletion();error.textContent='Eliminando…';
        try{
          const response=await fetch('/api/admin/incidencias/eliminar-seleccion',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':data.csrf,Accept:'application/json'},body:JSON.stringify({selection:deletionSnapshot,reason:'Eliminación desde bandeja',confirmation:'ELIMINAR '+deletionSnapshot.length})});
          const result=await response.json();
          if(!response.ok){
            if(response.status>=500)throw new Error('No se pudo verificar el resultado.');
            error.textContent=result.error||'No se realizó la eliminación.';return;
          }
          if(result.deleted!==deletionSnapshot.length)throw new Error('Resultado inesperado.');
          const ids=new Set(deletionSnapshot.map(e=>e.id));
          for(let i=rows.length-1;i>=0;i--)if(ids.has(Number(rows[i].dataset.id))){rows[i].remove();rows.splice(i,1);}
          deleteDialog.close();deletionSnapshot=[];apply();
          const msg = result.deleted===1 ? 'Se eliminó 1 incidencia correctamente.' : 'Se eliminaron '+result.deleted+' incidencias correctamente.';
          feedback.textContent='';
          showToast(msg);
        }catch(err){
          deletionUncertain=true;
          error.textContent='No se pudo verificar el resultado. Recarga la bandeja antes de volver a intentar.';
        }finally{deleting=false;validateDeletion();syncSelection();}
      });
    }

    const bulkStateDialog=$('#incident-bulk-state-dialog');
    const resolveBtn=$('#resolve-incident-selection'), closeBtn=$('#close-incident-selection');
    if (bulkStateDialog && (resolveBtn || closeBtn)) {
      const bsTitle=$('#bulk-state-title'), bsSummary=$('#bulk-state-summary'), bsList=$('#bulk-state-list');
      const bsNote=$('#bulk-state-note'), bsError=$('#bulk-state-error'), bsSubmit=$('#confirm-bulk-state');
      let bsSnapshot=[], bsTarget='Resuelta', bsBusy=false;
      function openBulkState(target) {
        if (bsBusy) return;
        bsSnapshot=checkedRows().map(r=>({id:Number(r.dataset.id),folio:r.dataset.ticket}));
        if (!bsSnapshot.length || bsSnapshot.length>2000) return;
        bsTarget=target;
        const isRes = target==='Resuelta';
        bsTitle.textContent = isRes ? 'Resolver incidencias' : 'Cerrar incidencias';
        bsSummary.textContent = bsSnapshot.length + (bsSnapshot.length===1 ? ' incidencia seleccionada → ' : ' incidencias seleccionadas → ') + target;
        bsList.replaceChildren(...bsSnapshot.map(e=>node('li','#'+e.folio.replace(/^#+/,''))));
        bsNote.value='';
        bsError.textContent='';
        bsSubmit.textContent = isRes ? 'Resolver' : 'Cerrar';
        bsSubmit.disabled=false;
        bulkStateDialog.showModal();
        bsNote.focus();
      }
      if (resolveBtn) resolveBtn.onclick=()=>openBulkState('Resuelta');
      if (closeBtn) closeBtn.onclick=()=>openBulkState('Cerrada');
      const cancelBulk=()=>{if(!bsBusy)bulkStateDialog.close();};
      $('#cancel-bulk-state').onclick=cancelBulk;
      $('#cancel-bulk-state-bottom').onclick=cancelBulk;
      bulkStateDialog.addEventListener('cancel',e=>{e.preventDefault();cancelBulk();});
      $('#incident-bulk-state-form').addEventListener('submit',async e=>{
        e.preventDefault();
        if (bsBusy || !bsSnapshot.length) return;
        bsBusy=true; bsSubmit.disabled=true; bsError.textContent='Actualizando…';
        try {
          const response=await fetch('/api/admin/incidencias/estado-seleccion',{
            method:'POST',
            headers:{'Content-Type':'application/json','X-CSRFToken':data.csrf,Accept:'application/json'},
            body:JSON.stringify({selection:bsSnapshot,target:bsTarget,note:bsNote.value.trim()})
          });
          const result=await response.json();
          if (!response.ok) {
            bsError.textContent=result.error||'No se pudieron actualizar las incidencias.';
            return;
          }
          const updatedSet=new Set(result.ids||bsSnapshot.map(x=>x.id));
          const estadoFilter=root.querySelector('select[data-filter="estatus"]')?.value||'__all__';
          const hideClosed = estadoFilter==='__all__' || estadoFilter==='';
          for (let i=rows.length-1; i>=0; i--) {
            const r=rows[i];
            if (!updatedSet.has(Number(r.dataset.id))) continue;
            r.querySelector('.incident-row-check').checked=false;
            if (hideClosed) {
              r.remove();
              rows.splice(i,1);
            } else {
              r.dataset.estatus=bsTarget;
              paint(r);
            }
          }
          bulkStateDialog.close();
          bsSnapshot=[];
          apply();
          updateElapsed();
          const n=result.updated||updatedSet.size;
          const msg = bsTarget==='Resuelta'
            ? (n===1 ? 'Se marcó 1 incidencia como resuelta.' : 'Se marcaron '+n+' incidencias como resueltas.')
            : (n===1 ? 'Se cerró 1 incidencia correctamente.' : 'Se cerraron '+n+' incidencias correctamente.');
          feedback.textContent='';
          showToast(msg);
        } catch (err) {
          bsError.textContent='Error de conexión. Recarga la bandeja e intenta de nuevo.';
        } finally {
          bsBusy=false; bsSubmit.disabled=false; syncSelection();
        }
      });
    }

    const bulkClassifyDialog=$('#incident-bulk-classify-dialog');
    const classifyBtn=$('#classify-incident-selection');
    if (bulkClassifyDialog && classifyBtn) {
      const bcSummary=$('#bulk-classify-summary'), bcList=$('#bulk-classify-list');
      const bcSelect=$('#bulk-classify-kind'), bcError=$('#bulk-classify-error'), bcSubmit=$('#confirm-bulk-classify');
      let bcSnapshot=[], bcBusy=false;
      classifyBtn.onclick=()=>{
        if (bcBusy) return;
        const selected=checkedRows();
        bcSnapshot=selected.map(r=>({id:Number(r.dataset.id),folio:r.dataset.ticket,area:r.dataset.area||'',project:r.dataset.project||''}));
        if (!bcSnapshot.length || bcSnapshot.length>2000) return;
        bcList.replaceChildren(...bcSnapshot.map(e=>node('li','#'+e.folio)));
        bcSelect.replaceChildren();
        bcError.textContent='';
        const missingArea=bcSnapshot.filter(e=>!e.area.trim());
        if (missingArea.length) {
          bcSummary.textContent=bcSnapshot.length+(bcSnapshot.length===1?' incidencia seleccionada':' incidencias seleccionadas');
          bcSelect.disabled=true; bcSubmit.disabled=true;
          bcError.textContent='Todas las incidencias seleccionadas deben tener un área asignada antes de clasificar.';
          bulkClassifyDialog.showModal();
          return;
        }
        const uniqueAreas=[...new Set(bcSnapshot.map(e=>areaKey(e.area)))];
        const areaNames=[...new Set(bcSnapshot.map(e=>e.area))];
        bcSummary.textContent=bcSnapshot.length+(bcSnapshot.length===1?' incidencia seleccionada':' incidencias seleccionadas')+' · Área: '+areaNames.join(', ');
        const catalog=(data.closure?.classifications)||[];
        const common=catalog.filter(c=>bcSnapshot.every(e=>(c.project===null||String(c.project)===String(e.project))&&c.areas.some(a=>areaKey(a)===areaKey(e.area))));
        if (!common.length) {
          bcSelect.disabled=true; bcSubmit.disabled=true;
          bcError.textContent=uniqueAreas.length>1
            ? 'Seleccionaste incidencias de distintas áreas sin clasificaciones en común. Filtra o selecciona incidencias de una misma área.'
            : 'No hay clasificaciones activas disponibles para el área seleccionada.';
          bulkClassifyDialog.showModal();
          return;
        }
        bcSelect.append(new Option('Selecciona una clasificación…',''));
        for (const c of common) bcSelect.append(new Option((c.subarea?c.subarea+' · ':'')+c.name, c.code));
        bcSelect.disabled=false; bcSubmit.disabled=false;
        bulkClassifyDialog.showModal();
        bcSelect.focus();
      };
      const cancelClassify=()=>{if(!bcBusy)bulkClassifyDialog.close();};
      $('#cancel-bulk-classify').onclick=cancelClassify;
      $('#cancel-bulk-classify-bottom').onclick=cancelClassify;
      bulkClassifyDialog.addEventListener('cancel',e=>{e.preventDefault();cancelClassify();});
      $('#incident-bulk-classify-form').addEventListener('submit',async e=>{
        e.preventDefault();
        if (bcBusy || !bcSnapshot.length) return;
        const kind=bcSelect.value.trim();
        if (!kind) { bcError.textContent='Selecciona una clasificación.'; bcSelect.focus(); return; }
        bcBusy=true; bcSubmit.disabled=true; bcError.textContent='Actualizando clasificación…';
        try {
          const response=await fetch('/api/admin/incidencias/clasificacion-seleccion',{
            method:'POST',
            headers:{'Content-Type':'application/json','X-CSRFToken':data.csrf,Accept:'application/json'},
            body:JSON.stringify({selection:bcSnapshot.map(x=>({id:x.id})),kind})
          });
          const result=await response.json();
          if (!response.ok) {
            bcError.textContent=result.error||'No se pudieron clasificar las incidencias.';
            return;
          }
          if (result.kind && result.kind_name) data.kind_names[result.kind]=result.kind_name;
          const updatedSet=new Set(result.ids||bcSnapshot.map(x=>x.id));
          for (const r of rows) {
            const rid=Number(r.dataset.id);
            if (!updatedSet.has(rid)) continue;
            r.dataset.kind=result.kind||kind;
            const check=r.querySelector('.incident-row-check');
            if (check) check.checked=false;
            paint(r);
            const slaInfo=result.slas?.[String(rid)];
            if (slaInfo) window.AsitSla?.update(r.querySelector('[data-sla]'),slaInfo,r.dataset.area,r.dataset.estatus);
          }
          bulkClassifyDialog.close();
          bcSnapshot=[];
          apply();
          const n=result.updated||updatedSet.size;
          feedback.textContent='';
          showToast(n===1 ? 'Se clasificó 1 incidencia correctamente.' : 'Se clasificaron '+n+' incidencias correctamente.');
        } catch (err) {
          bcError.textContent='Error de conexión. Recarga la bandeja e intenta de nuevo.';
        } finally {
          bcBusy=false; bcSubmit.disabled=false; syncSelection();
        }
      });
    }
  }
  function formatElapsed(sec) {
    const s = Math.max(0, Math.floor(sec));
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (d > 0) return d + 'd ' + h + 'h';
    if (h > 0) return h + 'h ' + m + 'm';
    return m > 0 ? (m + 'm') : '<1m';
  }
  function updateElapsed() {
    const nowSec = Date.now() / 1000;
    for (const row of rows) {
      const el = row.querySelector('[data-elapsed-ts]');
      if (!el) continue;
      const ts = Number(el.dataset.elapsedTs);
      if (!ts) continue;
      const diff = Math.max(0, nowSec - ts);
      el.textContent = formatElapsed(diff);
      const closed = ['Resuelta', 'Cerrada'].includes(row.dataset.estatus);
      el.classList.remove('is-fresh', 'is-warn', 'is-old', 'is-closed');
      if (closed) el.classList.add('is-closed');
      else if (diff >= 3 * 86400) el.classList.add('is-old');
      else if (diff >= 86400) el.classList.add('is-warn');
      else el.classList.add('is-fresh');
    }
  }
  updateElapsed();
  setInterval(()=>{if(!document.hidden){ refresh(); updateElapsed(); }},30000);
  apply();
})();
