(()=>{'use strict';
const root=document.querySelector('#health-center');if(!root)return;
const el=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=String(text);if(cls)e.className=cls;return e;};
const fmt=v=>v==null?'Sin datos':new Intl.NumberFormat('es-MX',{maximumFractionDigits:2}).format(v);
const date=v=>v?new Date(v*1000).toLocaleString('es-MX',{timeZone:'America/Mexico_City'}):'Sin medición';
const shortDate=v=>new Date(v*1000).toLocaleString('es-MX',{timeZone:'America/Mexico_City',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
const tone=s=>['Operativo','Conectado'].includes(s)?'ok':['Caído','Crítico','Error','Desconectado'].includes(s)?'bad':'warn';
const sum=o=>Object.values(o||{}).reduce((a,b)=>a+Number(b||0),0);
let data=null,selected=0,busy=false;
function pill(value){const e=node('span',undefined,'hc-status '+tone(value));e.append(node('i'),node('span',value));return e;}
function row(parent,title,value,status){const r=node('div',undefined,'hc-row');r.append(node('span',title),status?pill(status):node('strong',value));parent.append(r);return r;}
function empty(parent,text){parent.append(node('p',text,'hc-empty'));}
function kpi(label,value,sub,kind){const x=node('article',undefined,'hc-card hc-kpi '+(kind||''));x.append(node('small',label,'hc-kpi-label'),node('strong',value,'hc-value'),node('small',sub,'hc-kpi-sub'));return x;}
function setGlobal(status){el('hc-global').replaceChildren(node('i'),node('span',status));el('hc-global').className='hc-status '+tone(status);}
function draw(){
 const parent=el('hc-chart'),sample=el('hc-samples');parent.replaceChildren();sample.replaceChildren();
 const m=data?.uptime?.monitors?.[selected];el('hc-chart-summary').textContent='';
 if(!m||!m.points.length){empty(parent,'No hay muestras de respuesta para este monitor.');empty(sample,'Sin muestras disponibles.');return;}
 const p=m.points,max=Math.max(1,...p.map(x=>x.ms)),start=p[0].stamp,span=Math.max(1,p.at(-1).stamp-start);
 const ns='http://www.w3.org/2000/svg',S=(tag,attrs)=>{const e=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,v));return e;};
 const svg=S('svg',{viewBox:'0 0 520 160',role:'img','aria-label':'Tiempo de respuesta de '+m.label+'; '+p.length+' muestras. Tabla de valores disponible debajo.'});
 const defs=S('defs',{}),grad=S('linearGradient',{id:'hc-fill',x1:'0',y1:'0',x2:'0',y2:'1'});grad.append(S('stop',{offset:'0','stop-color':'#22d3ee','stop-opacity':'.25'}),S('stop',{offset:'1','stop-color':'#22d3ee','stop-opacity':'0'}));defs.append(grad);svg.append(defs);
 for(let i=0;i<4;i++){const y=12+i*38;svg.append(S('line',{x1:42,x2:506,y1:y,y2:y,class:'hc-gridline'}));const t=S('text',{x:36,y:y+4,'text-anchor':'end',class:'hc-axis'});t.textContent=fmt(max*(1-i/3));svg.append(t);}
 const xy=p.map(v=>[42+464*(v.stamp-start)/span,126-114*v.ms/max]);
 if(xy.length>1)svg.append(S('polygon',{points:[[xy[0][0],126],...xy,[xy.at(-1)[0],126]].map(a=>a.join(',')).join(' '),fill:'url(#hc-fill)'}),S('polyline',{points:xy.map(a=>a.join(',')).join(' '),class:'hc-trace',fill:'none','vector-effect':'non-scaling-stroke'}));
 for(let i=0;i<xy.length;i++){const dot=S('circle',{cx:xy[i][0],cy:xy[i][1],r:xy.length===1?4:2.5,class:'hc-point'});const title=S('title',{});title.textContent=date(p[i].stamp)+' · '+fmt(p[i].ms)+' ms';dot.append(title);svg.append(dot);}
 for(const [x,v,anchor] of [[42,start,'start'],[506,p.at(-1).stamp,'end']]){const t=S('text',{x,y:150,'text-anchor':anchor,class:'hc-axis'});t.textContent=shortDate(v);svg.append(t);}
 parent.append(svg);el('hc-chart-summary').textContent=p.length+' muestras · Máx. '+fmt(max)+' ms';
 const table=node('table'),head=node('thead'),hr=node('tr');hr.append(node('th','Fecha y hora'),node('th','Respuesta (ms)'));head.append(hr);const body=node('tbody');for(const v of [...p].reverse()){const tr=node('tr');tr.append(node('td',date(v.stamp)),node('td',fmt(v.ms)));body.append(tr);}table.append(head,body);sample.append(table);
}
function render(d){
 const previous=data?.uptime?.monitors?.[selected]?.label;data=d;
 const u=d.uptime,ms=u.monitors||[],mail=d.mailboxes||[],primary=ms.find(m=>m.label==='Producción'),externalFresh=u.status==='Conectado',queue=sum(d.outbox),notice=sum(d.notifications),total=queue+notice+Number(d.review||0);
 const critical=mail.some(m=>tone(m.status)==='bad')||(externalFresh&&ms.some(m=>tone(m.status)==='bad'));
 const incomplete=!externalFresh||!primary||mail.length===0||mail.some(m=>tone(m.status)==='warn')||ms.some(m=>tone(m.status)==='warn');
 const global=critical?'Crítico':total>0?'Advertencia':incomplete?'Sin medición completa':'Operativo';
 setGlobal(global);
 el('hc-status').textContent='Última consulta: '+date(d.stamp)+(externalFresh?'':' · Disponibilidad externa no confirmada');
 const uptime=(v)=>v==null?'Sin datos':fmt(v)+' %';
 const source=externalFresh?'Monitor de producción':'Dato previo / sin verificar';
 el('hc-kpis').replaceChildren(kpi('Disponibilidad · 24 h',uptime(primary?.uptime24),source,'hc-cyan'),kpi('Disponibilidad · 7 días',uptime(primary?.uptime7),source,'hc-cyan'),kpi('Consulta PostgreSQL',fmt(d.database.query_ms)+' ms','SELECT 1 · latencia interna','hc-violet'),kpi('Base de datos',d.database.size_bytes==null?'Sin datos':fmt(d.database.size_bytes/1e9)+' GB','Tamaño lógico','hc-violet'),kpi('Buzones operativos',mail.filter(m=>m.status==='Operativo').length+' / '+mail.length,'Sincronización verificada','hc-green'),kpi('Pendientes',fmt(total),'Correo, avisos y revisión',total?'hc-amber':'hc-green'));
 el('hc-provider').textContent=u.status+(u.data_stamp?' · Datos: '+date(u.data_stamp):'');el('hc-provider').className='hc-provider '+tone(u.status);
 for(const id of ['hc-monitors','hc-mail','hc-queues','hc-incidents','hc-infra'])el(id).replaceChildren();
 if(!ms.length)empty(el('hc-monitors'),'Configura monitores HTTPS de ASIT DESK en UptimeRobot.');
 if(!externalFresh&&ms.length)empty(el('hc-monitors'),'Datos previos: el estado externo actual no está verificado.');
 for(const m of ms){const box=node('div',undefined,'hc-service');row(box,m.label,'',externalFresh?m.status:'Sin confirmar');row(box,'Disponibilidad 7 días',uptime(m.uptime7));row(box,'Respuesta promedio',m.average_ms==null?'Sin datos':fmt(m.average_ms)+' ms');el('hc-monitors').append(box);for(const i of m.incidents)row(el('hc-incidents'),m.label+' · '+date(i.stamp),i.duration==null?'Duración desconocida':fmt(i.duration/60)+' min');}
 if(!el('hc-incidents').children.length)empty(el('hc-incidents'),ms.length&&externalFresh?'Sin caídas en los registros recibidos.':'Sin datos externos confirmados.');
 el('hc-incident-count').textContent=externalFresh?fmt(ms.reduce((a,m)=>a+m.incidents.length,0)):'—';
 if(!mail.length)empty(el('hc-mail'),'Sin buzones disponibles.');
 for(const m of mail){row(el('hc-mail'),m.name,'',m.status);el('hc-mail').append(node('small','Último ciclo exitoso: '+date(m.last_success),'hc-muted'));}
 row(el('hc-queues'),'Correlaciones en revisión',fmt(d.review));row(el('hc-queues'),'Correos en cola',fmt(queue));row(el('hc-queues'),'Avisos pendientes',fmt(notice));
 if(total)empty(el('hc-queues'),'Revisa los pendientes en los módulos correspondientes.');else empty(el('hc-queues'),'No hay pendientes en las colas consultadas.');
 row(el('hc-infra'),'Servidor',d.server,d.server);row(el('hc-infra'),'PostgreSQL',d.database.status,d.database.status);row(el('hc-infra'),'Conexiones PostgreSQL',fmt(d.database.connections));row(el('hc-infra'),'Último escaneo de avisos',date(d.notification_scan));
 for(const [key,n] of Object.entries(d.outbox))row(el('hc-infra'),'Correo · '+key,fmt(n));for(const [key,n] of Object.entries(d.notifications))row(el('hc-infra'),'Avisos · '+key,fmt(n));
 const select=el('hc-monitor-select');select.replaceChildren();if(!ms.length)select.append(node('option','Sin datos'));else ms.forEach((m,i)=>{const o=node('option',m.label);o.value=String(i);select.append(o);});selected=Math.max(0,ms.findIndex(m=>m.label===previous));select.value=String(selected);select.disabled=!ms.length;draw();
}
async function load(){if(busy||document.hidden)return;busy=true;root.setAttribute('aria-busy','true');el('hc-refresh').disabled=true;try{const r=await fetch('/api/health-center',{cache:'no-store',headers:{Accept:'application/json'}});if(!r.ok)throw Error();render(await r.json());root.classList.remove('hc-stale');}catch{setGlobal('Sin conexión');root.classList.add('hc-stale');el('hc-status').textContent='Consulta no disponible. Los valores anteriores pueden estar desactualizados.';}finally{busy=false;root.removeAttribute('aria-busy');el('hc-refresh').disabled=false;}}
el('hc-monitor-select').addEventListener('change',e=>{selected=Number(e.target.value);draw();});
for(const [button,dialog] of [['hc-history-open','hc-history-dialog'],['hc-infra-open','hc-infra-dialog']]){el(button).addEventListener('click',()=>el(dialog).showModal());el(dialog).querySelector('[data-hc-close]').addEventListener('click',()=>el(dialog).close());}
el('hc-refresh').addEventListener('click',load);document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});load();setInterval(load,300000);
})();