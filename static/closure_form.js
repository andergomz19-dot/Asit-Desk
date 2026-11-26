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
  state.addEventListener('change',showClassification);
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
    send.textContent='Enviando…';
    try{
      const response=await fetch(location.pathname,{method:'POST',headers:{Accept:'application/json'},body:payload,credentials:'same-origin'});
      if(!response.headers.get('content-type')?.includes('application/json')){
        throw new Error('No se pudo confirmar el guardado. Verifica la sesión y el estado del ticket antes de reenviar.');
      }
      const result=await response.json();
      if(!response.ok||!result.ok)throw new Error(result.error||'No se pudo guardar la incidencia.');
      if(typeof result.location!=='string'||!/^\/incidencias(?:\/\d+|\?resultado=(?:resuelta|cerrada)&folio=\d+)$/.test(result.location)){
        throw new Error('La respuesta del servidor no pudo verificarse. Consulta la bandeja antes de reenviar.');
      }
      location.assign(result.location);
      return;
    }catch(err){
      followError.textContent=err instanceof TypeError?'Error de conexión. Verifica el estado de la solicitud antes de volver a enviar.':err.message;
      controls.forEach(el=>el.disabled=false);
      saving=false;send.textContent='Enviar';follow.removeAttribute('aria-busy');
      showClassification();
      followError.focus();
    }
  });
})();
