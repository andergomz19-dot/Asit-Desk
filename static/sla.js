(() => {
'use strict';
const anchors=new WeakMap();
const terminal=s=>['Resuelta','Cerrada'].includes(s);
function duration(seconds){let m=Math.floor(Math.abs(seconds)/60),d=Math.floor(m/1440),h=Math.floor(m%1440/60);return d?d+'d '+h+'h':h?h+'h '+m%60+'m':m+'m';}
const date=n=>n==null?'Sin registro':new Date(n*1000).toLocaleString('es-MX',{timeZone:'America/Mexico_City'});
function draw(el){
 const c=JSON.parse(el.dataset.clock||'{}'),start=c.area_assigned_at,due=c.sla_due_at,end=c.sla_completed_at;
 if(!anchors.has(el))anchors.set(el,{stamp:c.server_now??Date.now()/1000,perf:performance.now()});
 const anchor=anchors.get(el),now=anchor.stamp+(performance.now()-anchor.perf)/1000;
 let color='neutral',text=el.dataset.area?(c.kind?'Sin SLA':'Sin SLA / por clasificar'):'Pendiente de área',remaining=null;
 if(start!=null&&due!=null){
  const closed=terminal(el.dataset.state)&&end!=null;
  remaining=due-(closed?end:now);
  if(closed){color=remaining>=0?'green':'red';text=remaining>=0?'Cumplido en tiempo':'Fuera de SLA +'+duration(remaining);}
  else if(remaining<=0){color='red';text='Vencido '+duration(remaining);}
  else{color=remaining/(due-start)<=((c.yellow_percent||35)/100)||(due-start===86400&&remaining<=14400)?'yellow':'green';text=duration(remaining)+' restantes';}
 }else if(el.dataset.area&&!start){text='Sin fecha SLA registrada';}
 el.querySelector('.sla-bulb').className='sla-bulb '+color;
 el.querySelector('[data-sla-label]').textContent=text;
 el.title='Asignado al área: '+date(start)+' · Límite: '+date(due)+(remaining==null?'':' · '+Math.round(remaining)+' segundos restantes')+(end?' · Resuelto: '+date(end):'');
}
function update(el,clock,area,state){if(!el)return;el.dataset.clock=JSON.stringify(clock);el.dataset.area=area;el.dataset.state=state;anchors.delete(el);draw(el);}
window.AsitSla={update};
const tick=()=>document.querySelectorAll('[data-sla]').forEach(draw);tick();setInterval(tick,60000);
})();
