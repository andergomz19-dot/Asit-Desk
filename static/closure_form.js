(() => {
  'use strict';
  const dialog=document.querySelector('#closure-dialog'), detail=document.querySelector('#closure-detail-data');
  if(!dialog||!detail) return;
  const form=dialog.querySelector('form'),data=JSON.parse(detail.textContent),follow=detail.closest('form');
  const state=follow.elements.namedItem('state'),body=follow.elements.namedItem('body'),send=follow.querySelector('button[value="send"]');
  let pending=null, accepted=null,opening=false;
  const terminal=s=>['Resuelta','Cerrada'].includes(s);
  const norm=s=>String(s||'').trim().toLowerCase().replace(/^atención a clientes \(cat\)$/,'cat');
  const error=dialog.querySelector('#closure-error'),followError=follow.querySelector('#issue-follow-error');
  function finish(result){const cb=pending;pending=null;dialog.close();if(cb)cb(result);}
  function select(name,entries,current,lock=false){
    const el=form.elements.namedItem('closure_'+name);
    el.disabled=false;
    el.replaceChildren(new Option('Seleccionar…',''),...entries.map(([v,label])=>new Option(label,String(v))));
    el.value=String(current||'');
    if(el.selectedIndex<0)el.selectedIndex=0;
    el.disabled=lock&&!!el.value;
    if(el.disabled){const selected=el.selectedOptions[0];el.replaceChildren(selected);}
    return el;
  }
  function open(target){
    if(pending)return Promise.resolve(null);
    const catalog=data.catalog;
    form.reset();
    select('client',Object.entries(catalog.clients),data.client,true);
    select('resolver',catalog.people.map(x=>[x.id,x.name]),data.assignee,true);
    const areaMatch=catalog.areas.find(a=>norm(a.name)===norm(data.area));
    const areaField=select('area',catalog.areas.map(x=>[x.code,x.name]),areaMatch?.code,true);
    areaField.disabled=true;
    select('solution',catalog.solutions.map(x=>[x.code,x.name]),'');
    const choices=(catalog.classifications||[]).filter(c=>(c.project===null||String(c.project)===String(data.project))&&c.areas.some(a=>norm(a)===norm(data.area)));
    select('classification',choices.map(c=>[c.code,(c.subarea?c.subarea+' · ':'')+c.name]),data.kind,true);
    dialog.querySelector('#closure-target').textContent='Nuevo estado: '+target+' · Verifica los datos y elige el tipo de solución.';
    const blocked=!areaMatch||!choices.length||!catalog.people.length;
    form.querySelector('button[type=submit]').disabled=blocked;
    error.textContent=!areaMatch||!choices.length?'Clasifica el área de la incidencia en la bandeja antes de resolverla.':!catalog.people.length?'No hay personas autorizadas del área con acceso al proyecto. Revisa la asignación antes de resolver.':'';
    return new Promise(resolve=>{pending=resolve;dialog.showModal();});
  }
  form.addEventListener('submit',e=>{
    e.preventDefault();
    if(form.querySelector('button[type=submit]').disabled||!form.reportValidity())return;
    finish(Object.fromEntries(new FormData(form)));
  });
  dialog.querySelector('#closure-cancel').onclick=()=>finish(null);
  dialog.addEventListener('cancel',e=>{e.preventDefault();finish(null);});
  const required=()=>terminal(state.value)&&state.value!==data.state;
  function validateResponse(){
    if(!required()||body.value.trim())return true;
    followError.textContent='La respuesta es obligatoria para resolver o cerrar la incidencia.';
    body.setAttribute('aria-invalid','true');body.focus();return false;
  }
  body.addEventListener('input',()=>{if(body.value.trim()){body.removeAttribute('aria-invalid');followError.textContent='';}});
  async function classifyAndSend(){
    if(opening)return;
    followError.textContent='';
    if(!validateResponse()){state.value=data.state;return;}
    if(!follow.reportValidity()){state.value=data.state;return;}
    opening=true;
    try{
      const target=state.value,result=await open(target);
      if(!result){state.value=data.state;accepted=null;return;}
      follow.querySelectorAll('input[data-closure-value]').forEach(x=>x.remove());
      for(const [name,value] of Object.entries(result)){
        const el=document.createElement('input');el.type='hidden';el.name=name;el.value=value;el.dataset.closureValue='1';follow.append(el);
      }
      follow.elements.namedItem('mode').value='client';
      accepted=target;
      // Native multipart submit preserves attachments and the full response.
      follow.requestSubmit(send);
    }finally{opening=false;}
  }
  state.addEventListener('change',()=>{accepted=null;if(required())classifyAndSend();});
  follow.addEventListener('submit',e=>{
    if(e.submitter?.value==='draft'||!required())return;
    if(!validateResponse()){e.preventDefault();state.value=data.state;accepted=null;return;}
    if(accepted===state.value){send.disabled=true;return;}
    e.preventDefault();classifyAndSend();
  });
})();
