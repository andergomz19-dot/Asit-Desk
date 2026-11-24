(() => {
  'use strict';
  const dialog=document.querySelector('#closure-dialog');
  if(!dialog) return;
  const form=dialog.querySelector('form');
  let pending=null;
  const terminal=s=>['Resuelta','Cerrada'].includes(s);
  function finish(result) {
    const cb=pending; pending=null; dialog.close(); if(cb) cb(result);
  }
  function select(name,entries,current) {
    const el=form.elements.namedItem('closure_'+name);
    el.replaceChildren(new Option('Seleccionar…',''),...entries.map(([value,label])=>new Option(label,String(value))));
    el.value=String(current||'');
    if(el.selectedIndex<0) el.selectedIndex=0;
  }
  function open(catalog,record,target,client,assignee,area,project,kind) {
    if(pending) return Promise.resolve(null);
    record=record||{};
    form.reset();
    select('request_type',catalog.request_types.map(x=>[x,x]),record.request_type);
    select('client',Object.entries(catalog.clients),record.client||client);
    select('resolver',catalog.people.map(x=>[x.id,x.name]),record.resolver||assignee||catalog.actor);
    const areaMatch=catalog.areas.find(a=>String(a.name).toLowerCase()===String(area||'').toLowerCase()||(area==='CAT'&&a.name==='Atención a Clientes (CAT)'));
    select('area',catalog.areas.map(x=>[x.code,x.name]),record.area_code||areaMatch?.code);
    select('solution',catalog.solutions.map(x=>[x.code,x.name]),record.solution_code);
    const field=form.elements.namedItem('closure_classification');
    const norm=s=>String(s||'').trim().toLowerCase().replace(/^atención a clientes \(cat\)$/,'cat');
    const choices=(catalog.classifications||[]).filter(c=>(c.project===null||String(c.project)===String(project))&&c.areas.some(a=>norm(a)===norm(area)));
    field.replaceChildren(new Option(choices.length?'Seleccionar clasificación…':'No hay clasificaciones activas para esta área',''));
    for(const track of [...new Set(choices.map(c=>c.subarea||'General'))]){
      const g=document.createElement('optgroup');g.label=track;
      for(const c of choices.filter(c=>(c.subarea||'General')===track))g.append(new Option(c.name,c.code));
      field.append(g);
    }
    field.value=record.classification||kind||'';if(field.selectedIndex<0)field.selectedIndex=0;
    form.elements.namedItem('closure_description').value=record.description||'';
    dialog.querySelector('#closure-target').textContent='Nuevo estatus: '+target+' · Todos los campos son obligatorios.';
    dialog.querySelector('#closure-error').textContent=choices.length?'':'Asigna un área con clasificaciones activas antes de cerrar.';
    return new Promise(resolve=>{pending=resolve;dialog.showModal();});
  }
  form.addEventListener('submit',e=>{
    e.preventDefault(); if(!form.reportValidity()) return;
    const values=Object.fromEntries(new FormData(form));
    if(!values.closure_description.trim()){dialog.querySelector('#closure-error').textContent='Describe la solución aplicada.';return;}
    finish(values);
  });
  dialog.querySelector('#closure-cancel').onclick=()=>finish(null);
  dialog.addEventListener('cancel',e=>{e.preventDefault();finish(null);});
  window.AsitClosure={open,terminal};
  const detail=document.querySelector('#closure-detail-data');
  if(!detail) return;
  const data=JSON.parse(detail.textContent), follow=detail.closest('form'), state=follow.elements.namedItem('state');
  let accepted=null, opening=false;
  const required=()=>terminal(state.value)&&state.value!==data.state;
  async function classify() {
    if(opening)return false;
    opening=true;
    try {
      const result=await open(data.catalog,data.record,state.value,data.client,follow.elements.namedItem('assignee').value||data.assignee,follow.elements.namedItem('area').value,data.project,follow.elements.namedItem('kind').value);
      if(!result){state.value=data.state;accepted=null;return false;}
      follow.querySelectorAll('input[data-closure-value]').forEach(x=>x.remove());
      for(const [name,value] of Object.entries(result)){const el=document.createElement('input');el.type='hidden';el.name=name;el.value=value;el.dataset.closureValue='1';follow.append(el);}
      accepted=state.value;return true;
    }finally{opening=false;}
  }
  state.addEventListener('change',()=>{accepted=null;if(required())classify();});
  follow.elements.namedItem('area').addEventListener('change',()=>accepted=null);
  follow.elements.namedItem('kind').addEventListener('change',()=>accepted=null);
  follow.addEventListener('submit',async e=>{
    if(e.submitter?.value==='draft'||!required()||accepted===state.value)return;
    e.preventDefault();const submitter=e.submitter;
    if(await classify())follow.requestSubmit(submitter||undefined);
  });
})();
