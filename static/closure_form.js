(() => {
  'use strict';
  const dialog=document.querySelector('#closure-modal'), detail=document.querySelector('#closure-detail-data');
  if(!dialog||!detail) return;
  const data=JSON.parse(detail.textContent),follow=detail.closest('form');
  const state=follow.elements.namedItem('state'),body=follow.elements.namedItem('body'),send=follow.querySelector('button[value="send"]');
  const followError=follow.querySelector('#issue-follow-error');
  const summary=follow.querySelector('#closure-summary'),summaryText=follow.querySelector('#closure-summary-text');
  const openBtn=follow.querySelector('#open-closure-modal'),closeBtn=dialog.querySelector('#close-closure-modal');
  const cancelBtn=dialog.querySelector('#cancel-closure-modal'),saveBtn=dialog.querySelector('#save-closure-modal');
  const catalog=data.catalog;
  let saving=false, initialized=false, confirmed=false;
  let previousState=state.value;
  const terminal=s=>['Resuelta','Cerrada'].includes(s);
  const required=()=>terminal(state.value)&&state.value!==data.state;
  const norm=s=>String(s||'').trim().toLowerCase().replace(/^atención a clientes \(cat\)$/,'cat');
  function select(name,entries,current,lock=false){
    const el=follow.elements.namedItem('closure_'+name);
    el.replaceChildren(new Option('Seleccionar…',''),...entries.map(([v,label])=>new Option(label,String(v))));
    el.value=String(current||'');
    if(el.selectedIndex<0)el.selectedIndex=0;
    el.dataset.locked=lock&&!!el.value?'1':'0';
    if(el.dataset.locked==='1'){const option=el.selectedOptions[0];el.replaceChildren(option);}
    return el;
  }
  function initFields(){
    if(initialized)return;
    select('client',Object.entries(catalog.clients),data.client,true);
    select('resolver',catalog.people.map(x=>[x.id,x.name]),data.assignee,true);
    const areaMatch=catalog.areas.find(a=>norm(a.name)===norm(data.area));
    const areaField=select('area',catalog.areas.map(x=>[x.code,x.name]),areaMatch?.code,true);
    areaField.dataset.locked='1';
    select('solution',catalog.solutions.map(x=>[x.code,x.name]),'');
    const choices=(catalog.classifications||[]).filter(c=>(c.project===null||String(c.project)===String(data.project))&&c.areas.some(a=>norm(a)===norm(data.area)));
    select('classification',choices.map(c=>[c.code,(c.subarea?c.subarea+' · ':'')+c.name]),data.kind,true);
    initialized=true;
  }
  function syncSelectStates(active){
    dialog.querySelectorAll('select').forEach(el=>{
      el.disabled=!active||el.dataset.locked==='1';
      el.required=active&&!el.disabled;
    });
  }
  function updateSummary(){
    const active=required();
    if(summary){
      summary.hidden=!(active&&confirmed);
      if(active&&confirmed&&summaryText){
        const sol=follow.elements.namedItem('closure_solution');
        const solLabel=sol?.selectedOptions?.[0]?.textContent?.trim()||'';
        summaryText.textContent='Clasificación lista ('+state.value+(solLabel?' · '+solLabel:'')+')';
      }
    }
  }
  function openModal(){
    initFields();
    syncSelectStates(true);
    dialog.querySelector('#closure-target').textContent='Nuevo estado: '+state.value+' · Completa los datos y pulsa Guardar.';
    if(!dialog.open){
      dialog.showModal();
      const firstEditable=dialog.querySelector('select:not(:disabled)');
      if(firstEditable)firstEditable.focus();
    }
  }
  function showClassification(shouldOpen=false){
    const show=required();
    if(show){
      initFields();
      syncSelectStates(true);
      body.required=false;
      if(shouldOpen)openModal();
    }else{
      confirmed=false;
      syncSelectStates(false);
      body.required=false;
      body.removeAttribute('aria-invalid');
      followError.textContent='';
      if(dialog.open)dialog.close('reset');
    }
    updateSummary();
    send.disabled=saving;
  }
  const reassignment = follow.querySelector('#issue-reassign');
  const area = follow.elements.namedItem('reassignment_area');
  const isReassigning = () => state.value==='reasignar';
  const idleLabel = send.textContent;
  function showReassignment(){
    if(!reassignment||!area)return;
    const active=isReassigning();
    reassignment.hidden=!active;
    area.disabled=!active;
    area.required=active;
    send.textContent=active?'Confirmar reasignación':idleLabel;
  }
  if(saveBtn){
    saveBtn.addEventListener('click',()=>{
      const selects=[...dialog.querySelectorAll('select:not(:disabled)')];
      for(const el of selects){
        if(!el.reportValidity()){el.focus();return;}
      }
      confirmed=true;
      previousState=state.value;
      dialog.close('save');
      updateSummary();
    });
  }
  const dismissModal=()=>{if(dialog.open)dialog.close('cancel');};
  if(closeBtn)closeBtn.addEventListener('click',dismissModal);
  if(cancelBtn)cancelBtn.addEventListener('click',dismissModal);
  if(openBtn)openBtn.addEventListener('click',()=>{if(required())openModal();});
  dialog.addEventListener('close',()=>{
    const rv=dialog.returnValue;
    dialog.returnValue='';
    if(rv!=='save'&&rv!=='reset'&&required()&&!confirmed){
      state.value=previousState;
      showClassification(false);
      showReassignment();
    }
  });
  state.addEventListener('change',()=>{
    if(!required())previousState=state.value;
    showClassification(true);
    showReassignment();
  });
  showReassignment();
  body.addEventListener('input',()=>{if(body.value.trim()){body.removeAttribute('aria-invalid');followError.textContent='';}});
  showClassification(false);
  follow.addEventListener('submit',async e=>{
    if(e.submitter?.value==='draft')return;
    e.preventDefault();
    if(saving)return;
    followError.textContent='';
    if(required()&&!confirmed){
      openModal();
      return;
    }
    if(required()&&!body.value.trim()){
      followError.textContent='Escribe una respuesta para resolver o cerrar la incidencia.';
      body.setAttribute('aria-invalid','true');
      (follow.querySelector('#rich-reply-editor:not([hidden])')||body).focus();
      return;
    }
    if(!follow.reportValidity())return;
    const payload=new FormData(follow);
    payload.set('action','send');
    saving=true;send.disabled=true;follow.setAttribute('aria-busy','true');
    const controls=[...follow.querySelectorAll('button, input, textarea, select')].filter(el=>!el.disabled);
    controls.forEach(el=>el.disabled=true);
    send.textContent='Enviando…';
    try{
      const response=await fetch(location.pathname,{method:'POST',headers:{Accept:'application/json'},body:payload,credentials:'same-origin'});
      if(!response.headers.get('content-type')?.includes('application/json')){
        throw new Error('No se pudo confirmar el guardado. Verifica la sesión y el estado del ticket antes de reenviar.');
      }
      const result=await response.json();
      if(!response.ok||!result.ok)throw new Error(result.error||'No se pudo guardar la incidencia.');
      if(typeof result.location!=='string'||!/^\/incidencias(?:\/\d+(?:\?resultado=reasignada)?|\?resultado=reasignada|\?resultado=(?:resuelta|cerrada)&folio=\d+)$/.test(result.location)){
        throw new Error('La respuesta del servidor no pudo verificarse. Consulta la bandeja antes de reenviar.');
      }
      location.assign(result.location);
      return;
    }catch(err){
      followError.textContent=err instanceof TypeError?'Error de conexión. Verifica el estado de la solicitud antes de volver a enviar.':err.message;
      controls.forEach(el=>el.disabled=false);
      saving=false;send.textContent=idleLabel;follow.removeAttribute('aria-busy');
      showReassignment();
      showClassification(false);
      followError.focus();
    }
  });
})();

(() => {
  'use strict';
  const input = document.querySelector('input[data-cc-url]');
  if (!input) return;
  const list = document.createElement('ul');
  list.id = input.id + '-options';
  list.className = 'cc-suggestion-list';
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-label', 'Correos sugeridos');
  list.hidden = true;
  const status = document.createElement('small');
  status.className = 'cc-suggestion-status';
  status.setAttribute('role', 'status');
  input.after(list, status);
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-controls', list.id);
  input.setAttribute('aria-expanded', 'false');
  const alert = document.querySelector('#issue-cc-registered-alert');
  let checkTimer, checkRequest, checkedValue = '';
  function checkRegistered(immediate=false) {
    clearTimeout(checkTimer);
    checkRequest?.abort();checkRequest=null;
    const value=input.value.trim();
    input.setCustomValidity('');
    input.removeAttribute('aria-invalid');
    alert.textContent='';alert.hidden=true;
    if(!value||!input.validity.valid)return;
    const run=async()=>{
      const request=new AbortController();checkRequest=request;
      try{
        const url=new URL(input.dataset.ccUrl,location.origin);
        url.searchParams.set('validate','1');url.searchParams.set('q',value);
        const response=await fetch(url,{signal:request.signal,cache:'no-store',headers:{Accept:'application/json'}});
        if(!response.ok)throw Error('No se pudo verificar el CC.');
        const data=await response.json();
        if(checkRequest!==request||input.value.trim()!==value)return;
        checkedValue=value;
        if(data.blocked&&typeof data.message==='string'){
          input.setCustomValidity(data.message);
          input.setAttribute('aria-invalid','true');
          alert.textContent=data.message;alert.hidden=false;
        }
      }catch(e){
        if(checkRequest===request&&e.name!=='AbortError'){
          alert.textContent='No se pudo verificar el correo en este momento. Se validará nuevamente al guardar.';
          alert.hidden=false;
        }
      }finally{if(checkRequest===request)checkRequest=null;}
    };
    if(immediate)run();else checkTimer=setTimeout(run,180);
  }
  let timer, pending, options = [], active = -1;
  const cancel = () => {
    window.clearTimeout(timer);
    if (pending) pending.abort();
    pending = null;
  };
  function close() {
    cancel();
    options = [];
    active = -1;
    list.replaceChildren();
    list.hidden = true;
    status.textContent = '';
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
  }
  function select(index) {
    const parts=input.value.split(",");parts.pop();parts.push(options[index].email);input.value=parts.map(x=>x.trim()).filter(Boolean).join(",");
    close();
    checkedValue='';checkRegistered(true);
  }
  function display(suggestions) {
    options = suggestions;
    suggestions.forEach(({ name, email }, index) => {
      const option = document.createElement('li');
      option.className = 'cc-suggestion-option';
      option.id = list.id + '-' + index;
      option.setAttribute('role', 'option');
      option.setAttribute('aria-selected', 'false');
      option.textContent = name ? name + ' · ' + email : email;
      option.addEventListener('mousedown', event => event.preventDefault());
      option.addEventListener('click', () => select(index));
      list.append(option);
    });
    list.hidden = !options.length;
    input.setAttribute('aria-expanded', String(options.length > 0));
    status.textContent = options.length
      ? options.length + (options.length === 1 ? ' correo sugerido.' : ' correos sugeridos.')
      : 'Sin coincidencias. Puedes escribir el correo completo.';
  }
  function search() {
    close();
    const query = input.value.split(",").pop().trim();
    // A complete SMTP address needs no lookup. Avoid asynchronous layout
    // changes under the next touch target (especially on iOS).
    if (query.length < 2 || query.length > 100 || /^[^\s@,]+@[^\s@,]+\.[^\s@,]+$/.test(query)) return;
    timer = window.setTimeout(async () => {
      const request = new AbortController();
      pending = request;
      try {
        const url = new URL(input.dataset.ccUrl, window.location.origin);
        url.searchParams.set('q', query);
        const response = await fetch(url, {
          signal: request.signal, cache: 'no-store', headers: { Accept: 'application/json' }
        });
        if (!response.ok) throw new Error('No se pudo consultar el directorio.');
        const data = await response.json();
        if (pending === request && document.activeElement === input) {
          const existing=new Set(input.value.split(",").slice(0,-1).map(x=>x.trim().toLowerCase()));
          display(data.suggestions.filter(row => row && typeof row.email === 'string' && !existing.has(row.email.toLowerCase())));
          if(data.corporate===false){
            const reasons={consent_required:"Microsoft requiere autorización del directorio (User.ReadBasic.All). Solicita al administrador reconectar Outlook.",unconnected:"El buzón general no está conectado a Microsoft.",unavailable:"Microsoft no respondió correctamente. Intenta de nuevo."};
            status.textContent+=" "+(reasons[data.directory_status]||"Directorio corporativo no disponible.")+" Se muestran sugerencias locales.";
          }
        }
      } catch (error) {
        if (pending === request && document.activeElement === input) {
          status.textContent = 'No se pudieron cargar sugerencias. Puedes escribir el correo completo.';
        }
      } finally {
        if (pending === request) pending = null;
      }
    }, 240);
  }
  input.addEventListener('input', ()=>{checkedValue='';search();checkRegistered();});
  input.addEventListener('blur', ()=>{close();if(input.value.trim()!==checkedValue&&!checkRequest)checkRegistered(true);});
  if(input.value.trim())checkRegistered(true);
  input.addEventListener('keydown', event => {
    if (event.key === 'Escape' && (!list.hidden || pending)) {
      event.preventDefault();
      close();
    } else if (options.length && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
      event.preventDefault();
      active = active < 0 ? (event.key === 'ArrowDown' ? 0 : options.length - 1)
        : (active + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
      Array.from(list.children).forEach((item, index) => item.setAttribute('aria-selected', String(index === active)));
      input.setAttribute('aria-activedescendant', list.children[active].id);
      list.children[active].scrollIntoView({ block: 'nearest' });
    } else if (event.key === 'Enter' && active >= 0) {
      event.preventDefault();
      select(active);
    }
  });
})();
