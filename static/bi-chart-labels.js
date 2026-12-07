/* Chart.js local plugin: readable values, measured collision avoidance and no external dependency. */
(() => {
 'use strict';
 const format=n=>new Intl.NumberFormat('es-MX',{maximumFractionDigits:1}).format(n);
 const intersects=(a,b)=>a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y;
 window.ASITBIValueLabels={
  id:'asitBIValueLabels',
  afterDatasetsDraw(chart,_args,opts){
   if(!opts||opts.enabled===false||!chart.chartArea)return;
   const {ctx,chartArea:area}=chart,type=chart.config.type,radial=type==='doughnut'||type==='pie';
   const occupied=[],drawn=[],candidates=[];
   const font=Math.max(10,Math.min(12,chart.width/45));
   ctx.save();ctx.font='600 '+font+'px system-ui, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
   function paint(text,x,y,inside=false){
    const w=ctx.measureText(text).width+8,h=font+7,rect={x:x-w/2,y:y-h/2,w,h};
    if(!Number.isFinite(x)||!Number.isFinite(y)||rect.x<2||rect.y<2||rect.x+w>chart.width-2||rect.y+h>chart.height-2||occupied.some(r=>intersects(r,rect)))return false;
    ctx.fillStyle=inside?'#142a47':opts.background;ctx.beginPath();ctx.roundRect?.(rect.x,rect.y,w,h,4);
    if(typeof ctx.roundRect==='function')ctx.fill();else ctx.fillRect(rect.x,rect.y,w,h);
    ctx.fillStyle=inside?'#ffffff':opts.foreground;ctx.fillText(text,x,y);occupied.push(rect);drawn.push(text);return true;
   }
   for(const meta of chart.getSortedVisibleDatasetMetas()){
    const ds=chart.data.datasets[meta.index],n=ds.data.length,values=ds.data.map(Number);
    const total=radial?values.reduce((sum,v,i)=>sum+(chart.getDataVisibility(i)?v:0),0):0;
    const max=Math.max(...values),min=Math.min(...values.filter(v=>v>0));
    meta.data.forEach((el,i)=>{
     const v=values[i];if(!Number.isFinite(v)||v<=0||el.hidden||!chart.getDataVisibility(i))return;
     const p=el.getProps(['x','y','base','width','height','startAngle','endAngle','innerRadius','outerRadius'],false);
     if(radial){
      if(!total)return;
      const arc=Math.abs(p.endAngle-p.startAngle),r=(p.innerRadius+p.outerRadius)/2,angle=(p.startAngle+p.endAngle)/2;
      if(arc<.32)return;
      const label=format(v)+(total?' ('+format(v*100/total)+'%)':'');
      candidates.push({text:arc*r>ctx.measureText(label).width+8?label:format(v),x:p.x+Math.cos(angle)*r,y:p.y+Math.sin(angle)*r,inside:true,priority:v});
     }else if(type==='line'){
      if(n>18&&i!==n-1&&v!==max&&v!==min&&i%Math.ceil(n/12)!==0)return;
      candidates.push({text:format(v),x:p.x,y:p.y-(meta.index%2===0?13:-15),priority:i===n-1||v===max?10000+v:v});
     }else{
      const horizontal=chart.options.indexAxis==='y',stacked=opts.stacked;
      const length=Math.abs((horizontal?p.x:p.y)-p.base);
      if(stacked&&length<font+9)return;
      const text=format(v),inside=stacked;
      candidates.push({text,x:horizontal?(inside?(p.x+p.base)/2:p.x+ctx.measureText(text).width/2+7):p.x,
       y:horizontal?p.y:(inside?(p.y+p.base)/2:p.y-12),inside,priority:v});
     }
    });
   }
   candidates.sort((a,b)=>b.priority-a.priority);
   for(const item of candidates)paint(item.text,item.x,item.y,item.inside);
   if(type==='doughnut'){
    const meta=chart.getSortedVisibleDatasetMetas()[0],el=meta?.data[0];
    if(el){const total=chart.data.datasets[meta.index].data.reduce((s,v,i)=>s+(chart.getDataVisibility(i)?Number(v):0),0);
     ctx.fillStyle=opts.foreground;ctx.font='700 '+Math.min(24,Math.max(12,el.innerRadius/2.2))+'px system-ui,sans-serif';ctx.fillText(format(total),el.x,el.y-5);
     ctx.font='500 10px system-ui,sans-serif';ctx.fillText('Total',el.x,el.y+13);drawn.push(format(total));}
   }
   chart.$asitLabels=drawn;ctx.restore();
  }
 };
})();
