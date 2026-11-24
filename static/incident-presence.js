(() => {
  const token = document.querySelector('meta[name="presence-token"]')?.content;
  if (!token) return;
  const tab = crypto.randomUUID();
  let lastInput = document.hasFocus() ? Date.now() : 0;
  for (const event of ['pointerdown','pointermove','keydown','focus']) {
    window.addEventListener(event, () => { lastInput = Date.now(); }, {passive:true});
  }
  function beat() {
    const age = Math.floor((Date.now()-lastInput)/1000);
    fetch('/api/presence/heartbeat',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':token},
      body:JSON.stringify({tab,age:document.hidden ? 601 : Math.min(601,age)})}).catch(()=>{});
  }
  beat();
  setInterval(beat,45000);
  document.addEventListener('visibilitychange',beat);
})();
