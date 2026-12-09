(()=>{'use strict';
const root=document.querySelector('#health-center');if(!root)return;
const el=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=String(text);if(cls)e.className=cls;return e;};
const fmt=v=>v==null?'Sin datos':new Intl.NumberFormat('es-MX',{maximumFractionDigits:2}).format(v);
const date=v=>v?new Date(v*1000).toLocaleString('es-MX',{timeZone:'America/Mexico_City'}):'Sin medición';
const tone=s=>s==='Operativo'||s==='Conectado'?'ok':s==='Caído'||s==='Crítico'||s==='Error'||s==='Desconectado'?'bad':'warn';
function line(parent,title,value,status){const r=node('div',undefined,'hc-row');r.append(node('span',title),node('strong',value,status?tone(status):''));parent.append(r);}
function kpi(label,value,sub){const x=node('article',undefined,'hc-card');x.append(node('small',label),node('strong',value,'hc-value'),node('small',sub));return x;}
function chart(parent,m){
 const card=node('div',undefined,'hc-series');card.append(node('strong',m.label));
 if(!m.points.length){card.append(node('p','Sin muestras de respuesta'));parent.append(card);return;}
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 300 96');svg.setAttribute('role','img');svg.setAttribute('aria-label','Respuesta de '+m.label);
 const max=Math.max(1,...m.points.map(p=>p.ms)),minT=m.points[0].stamp,span=Math.max(1,m.points.at(-1).stamp-minT);
 const path=document.createElementNS(ns,'polyline');path.setAttribute('points',m.points.map(p=>(8+284*(p.stamp-minT)/span)+','+(84-72*p.ms/max)).join(' '));path.setAttribute('fill','none');path.setAttribute('stroke','#16a085');path.setAttribute('stroke-width','2');svg.append(path);card.append(svg,node('small','Máximo '+fmt(max)+' ms · '+m.points.length+' muestras'));parent.append(card);
}
function render(d){
 el('hc-status').textContent='Última consulta: '+date(d.stamp);
 const u=d.uptime,ms=u.monitors||[],primary=ms.find(m=>m.label==='Producción')||ms[0];
 el('hc-kpis').replaceChildren(kpi('Servidor',d.server,'Respuesta del servicio actual'),kpi('Disponibilidad 24 h',primary?.uptime24==null?'Sin datos':fmt(primary.uptime24)+' %',primary?primary.label:'UptimeRobot'),kpi('PostgreSQL',fmt(d.database.query_ms)+' ms','Consulta SELECT 1 · no es latencia HTTP'),kpi('Base de datos',d.database.size_bytes==null?'Sin datos':fmt(d.database.size_bytes/1e9)+' GB','Tamaño lógico'));
 el('hc-provider').textContent=u.status+(u.data_stamp?' · Datos: '+date(u.data_stamp):'');el('hc-provider').className=tone(u.status);
 for(const id of ['hc-monitors','hc-chart','hc-mail','hc-queues','hc-incidents'])el(id).replaceChildren();
 if(!ms.length)el('hc-monitors').append(node('p','Crea monitores HTTPS para producción, /reportar y /health en UptimeRobot.'));
 for(const m of ms){line(el('hc-monitors'),m.label,m.status,m.status);line(el('hc-monitors'),'Disponibilidad 7 días',m.uptime7==null?'Sin datos':fmt(m.uptime7)+' %');line(el('hc-monitors'),'Respuesta promedio',m.average_ms==null?'Sin datos':fmt(m.average_ms)+' ms');chart(el('hc-chart'),m);for(const i of m.incidents)line(el('hc-incidents'),m.label+' · '+date(i.stamp),i.duration==null?'Duración desconocida':fmt(i.duration/60)+' min');}
 if(!el('hc-incidents').children.length)el('hc-incidents').append(node('p',ms.length?'Sin caídas en los registros recibidos.':'Sin datos externos disponibles.'));
 for(const m of d.mailboxes){line(el('hc-mail'),m.name,m.status,m.status);el('hc-mail').append(node('small','Último ciclo exitoso: '+date(m.last_success)));}
 line(el('hc-queues'),'Conexiones PostgreSQL',fmt(d.database.connections));
 line(el('hc-queues'),'Correlaciones pendientes',fmt(d.review),d.review?'Advertencia':'Operativo');
 line(el('hc-queues'),'Correos en cola',fmt(Object.values(d.outbox).reduce((a,b)=>a+b,0)),Object.keys(d.outbox).length?'Advertencia':'Operativo');
 for(const [key,n] of Object.entries(d.outbox))line(el('hc-queues'),'Correo · '+key,fmt(n),'Advertencia');
 for(const [key,n] of Object.entries(d.notifications))line(el('hc-queues'),'Avisos · '+key,fmt(n),'Advertencia');
 line(el('hc-queues'),'Último escaneo de avisos',date(d.notification_scan));
}
let busy=false;
async function load(){if(busy||document.hidden)return;busy=true;el('hc-refresh').disabled=true;try{const r=await fetch('/api/health-center',{cache:'no-store',headers:{Accept:'application/json'}});if(!r.ok)throw Error();render(await r.json());}catch{el('hc-status').textContent='Consulta no disponible. Los valores anteriores pueden estar desactualizados.';}finally{busy=false;el('hc-refresh').disabled=false;}}
el('hc-refresh').addEventListener('click',load);document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});load();setInterval(load,300000);
})();