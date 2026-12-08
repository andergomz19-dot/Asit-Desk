(() => {
  'use strict';
  const section=document.querySelector('#closure-inline'), detail=document.querySelector('#closure-detail-data');
  if(!section||!detail) return;
  const data=JSON.parse(detail.textContent),follow=detail.closest('form');
  const state=follow.elements.namedItem('state'),body=follow.elements.namedItem('body'),send=follow.querySelector('button[value="send"]');
  const error=section.querySelector('#closure-error'),followError=follow.querySelector('#issue-follow-error');
  const catalog=data.catalog;
  let saving=false, blocked=false,initialized=false;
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
  function showClassification(){
    const show=required();
    if(show&&!initialized){
      select('client',Object.entries(catalog.clients),data.client,true);
      select('resolver',catalog.people.map(x=>[x.id,x.name]),data.assignee,true);
      const areaMatch=catalog.areas.find(a=>norm(a.name)===norm(data.area));
      const areaField=select('area',catalog.areas.map(x=>[x.code,x.name]),areaMatch?.code,true);
      areaField.dataset.locked='1';
      select('solution',catalog.solutions.map(x=>[x.code,x.name]),'');
      const choices=(catalog.classifications||[]).filter(c=>(c.project===null||String(c.project)===String(data.project))&&c.areas.some(a=>norm(a)===norm(data.area)));
      select('classification',choices.map(c=>[c.code,(c.subarea?c.subarea+' · ':'')+c.name]),data.kind,true);
      blocked=!areaMatch||!choices.length||!catalog.people.length||!catalog.solutions.length;
      error.textContent=!areaMatch||!choices.length?'Clasifica el área de la incidencia en la bandeja antes de resolverla.':!catalog.people.length?'No hay personas autorizadas del área con acceso al proyecto.':!catalog.solutions.length?'No hay tipos de solución activos.':'';
      initialized=true;
    }
    section.hidden=!show;
    section.querySelectorAll('select').forEach(el=>{
      el.disabled=!show||el.dataset.locked==='1';
      el.required=show&&!el.disabled;
    });
    body.required=show;
    section.querySelector('#closure-target').textContent='Nuevo estado: '+state.value+' · Completa los datos y pulsa Enviar.';
    send.disabled=saving||(show&&blocked);
    if(!show){body.removeAttribute('aria-invalid');followError.textContent='';}
  }
  const reassignment = follow.querySelector('#issue-reassign');
  const area = follow.elements.namedItem('reassignment_area');
  const isReassigning = () => state.value==='reasignar';
  const idleLabel = send.getAttribute("aria-label")||"Enviar";
  function labelSend(label){send.setAttribute("aria-label",label);send.title=label==="Enviar"?"Enviar · revisar vista previa":label;}
  function showReassignment(){
    if(!reassignment||!area)return;
    const active=isReassigning();
    reassignment.hidden=!active;
    area.disabled=!active;
    area.required=active;
    labelSend(active?'Confirmar reasignación':idleLabel);
  }
  state.addEventListener('change',()=>{showClassification();showReassignment();});
  showReassignment();
  body.addEventListener('input',()=>{if(body.value.trim()){body.removeAttribute('aria-invalid');followError.textContent='';}});
  showClassification();
  follow.addEventListener('submit',async e=>{
    if(e.submitter?.value==='draft')return;
    e.preventDefault();
    if(saving)return;
    followError.textContent='';
    if(required()&&!body.value.trim()){
      followError.textContent='La respuesta es obligatoria para resolver o cerrar la incidencia.';
      body.setAttribute('aria-invalid','true');body.focus();return;
    }
    if((required()&&blocked)||!follow.reportValidity())return;
    const payload=new FormData(follow);
    payload.set('action','send');
    saving=true;send.disabled=true;follow.setAttribute('aria-busy','true');
    const controls=[...follow.querySelectorAll('button, input, textarea, select')].filter(el=>!el.disabled);
    controls.forEach(el=>el.disabled=true);
    labelSend('Enviando…');
    try{
      const response=await fetch(location.pathname,{method:'POST',headers:{Accept:'application/json'},body:payload,credentials:'same-origin'});
      if(!response.headers.get('content-type')?.includes('application/json')){
        throw new Error('No se pudo confirmar el guardado. Verifica la sesión y el estado del ticket antes de reenviar.');
      }
      const result=await response.json();
      if(!response.ok||!result.ok)throw new Error(result.error||'No se pudo guardar la incidencia.');
      if(typeof result.location!=='string'||!/^\/incidencias(?:\/\d+(?:\?resultado=reasignada)?|\?resultado=(?:resuelta|cerrada)&folio=\d+)$/.test(result.location)){
        throw new Error('La respuesta del servidor no pudo verificarse. Consulta la bandeja antes de reenviar.');
      }
      location.assign(result.location);
      return;
    }catch(err){
      followError.textContent=err instanceof TypeError?'Error de conexión. Verifica el estado de la solicitud antes de volver a enviar.':err.message;
      controls.forEach(el=>el.disabled=false);
      saving=false;labelSend(idleLabel);follow.removeAttribute('aria-busy');
      showReassignment();
      showClassification();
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
  input.addEventListener('input', search);
  input.addEventListener('blur', close);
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
