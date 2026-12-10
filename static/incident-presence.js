(() => {
  const token = document.querySelector('meta[name="presence-token"]')?.content;
  if (!token) return;
  const tab = crypto.randomUUID();
  let lastInput = document.hasFocus() ? Date.now() : 0;
  for (const event of ['pointerdown','pointermove','keydown','focus']) {
    window.addEventListener(event, () => { lastInput = Date.now(); }, {passive:true});
  }
  const page = location.pathname.split('/')[1];
  const module = Object.assign(Object.create(null), {
    '': new URLSearchParams(location.search).get('tab') === 'tareas' ? 'tareas' : 'inicio',
    incidencias:'incidencias', reportes:'reportes', tareas:'tareas', outlook:'correo',
    academia:'academia', proyectos:'proyectos', usuarios:'configuracion',
    configuraciones:'configuracion', 'configuracion-general':'configuracion'
  })[page];
  function beat() {
    const age = Math.floor((Date.now()-lastInput)/1000);
    fetch('/api/presence/heartbeat',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':token},
      body:JSON.stringify({tab,module:document.hidden || !document.hasFocus() ? undefined : module,age:document.hidden ? 601 : Math.min(601,age)})}).catch(()=>{});
  }
  beat();
  setInterval(beat,45000);
  document.addEventListener('visibilitychange',beat);
})();
