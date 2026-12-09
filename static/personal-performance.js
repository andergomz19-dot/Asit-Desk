(()=>{'use strict';
const root=document.querySelector('#my-performance');if(!root)return;
const $=id=>root.querySelector('#mp-'+id),periods=['today','7d','month'],names=['Hoy','Últimos 7 días','Mes actual'];
let index=0,busy=false,trend=null,ring=null,current=null;
const set=(id,value)=>{$(id).textContent=value};
const num=n=>Number(n).toLocaleString('es-MX');
function duration(seconds){if(seconds===null)return '—';let mins=Math.round(seconds/60);if(mins<60)return mins+' min';let h=Math.floor(mins/60);return h<24?h+' h '+(mins%60)+' min':Math.floor(h/24)+' d '+h%24+' h';}
function charts(d){
 const c=getComputedStyle(root),ink=c.getPropertyValue('--mp-muted').trim()||'#64748b',grid=c.getPropertyValue('--mp-border').trim()||'#e2e8f0';
 trend?.destroy();ring?.destroy();trend=ring=null;
 if(!window.Chart)return;
 trend=new Chart($('trend'),{type:'bar',data:{labels:d.trend.labels,datasets:[{label:'Atendidas',data:d.trend.attended,backgroundColor:'#3975dc',borderRadius:4},{label:'Resueltas',data:d.trend.resolved,backgroundColor:'#16a085',borderRadius:4}]},options:{responsive:true,maintainAspectRatio:false,animation:false,plugins:{legend:{position:'bottom',labels:{color:ink,boxWidth:10,usePointStyle:true}}},scales:{x:{ticks:{color:ink,maxTicksLimit:9},grid:{display:false}},y:{beginAtZero:true,ticks:{color:ink,precision:0},grid:{color:grid}}}}});
 const values=[d.sla.met,d.sla.late];const total=values[0]+values[1];
 ring=new Chart($('ring'),{type:'doughnut',data:{labels:total?['En tiempo','Fuera de SLA']:['Sin medición'],datasets:[{data:total?values:[1],backgroundColor:total?['#16a085','#e35b62']:['#cbd5e1'],borderWidth:0}]},options:{responsive:true,maintainAspectRatio:false,cutout:'76%',animation:false,plugins:{legend:{display:false},tooltip:{enabled:!!total}}}});
}
function render(d){current=d;for(const k of ['attended','pending','resolved'])set(k,num(d[k]));const pct=d.sla.percent===null?'—':num(d.sla.percent)+'%';set('sla',pct);set('ring-value',pct);set('sla-note',num(d.sla.met+d.sla.late)+' cierres evaluables');set('mttr',duration(d.mttr.seconds));set('mttr-note',num(d.mttr.samples)+' resoluciones con fechas');for(const k of ['met','late','unknown'])set(k,num(d.sla[k]));
 for(const k of ['green','yellow','red','neutral']){set('risk-'+k,num(d.risk[k]));const bar=$('bar-'+k);bar.max=Math.max(1,d.pending);bar.value=d.risk[k];}
 const rows=d.trend.labels.map((label,i)=>{const row=document.createElement('tr');for(const val of [label,d.trend.attended[i],d.trend.resolved[i]]){const cell=document.createElement('td');cell.textContent=val;row.append(cell);}return row;});$('values').replaceChildren(...rows);
 $('trend-empty').hidden=!!(d.attended||d.resolved);$('content').hidden=false;set('status',d.from_date.split('-').reverse().join('/')+' – '+d.to_date.split('-').reverse().join('/'));charts(d);}
async function load(next){if(busy)return;busy=true;$('period').disabled=true;set('status','Cargando tus indicadores…');try{const r=await fetch('/api/reportes/mi-desempeno?period='+periods[next],{credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'}});if(!r.ok)throw Error('No se pudieron consultar tus indicadores.');const d=await r.json();if(d.period!==periods[next])throw Error('Periodo inesperado');render(d);index=next;set('period-label',names[index]);$('period').setAttribute('aria-label','Cambiar periodo: '+names[index]);}catch(e){set('status','No se pudieron actualizar los indicadores. '+(current?'Se conserva la última consulta.':'Pulsa el botón para reintentar.'));}finally{busy=false;$('period').disabled=false;}}
$('period').addEventListener('click',()=>load(current?(index+1)%periods.length:index));
$('values-open').addEventListener('click',()=>$('values-dialog').showModal());
$('values-close').addEventListener('click',()=>$('values-dialog').close());
const panel=root.closest('[data-tab-panel]');let loaded=false;function activate(){if(!loaded&&!panel?.hidden){loaded=true;load(0);}else if(current&&!panel?.hidden){trend?.resize();ring?.resize();}}
if(panel)new MutationObserver(activate).observe(panel,{attributes:true,attributeFilter:['hidden']});activate();
})();