(()=>{'use strict';
const section=document.querySelector('.settings-fullscreen'),board=section?.querySelector('.uw-orbits');if(!board)return;
const cells=[...board.querySelectorAll('.settings-orbit-cell')];if(!cells.length)return;
function layout(){
 const main=section.closest('main'),style=getComputedStyle(main),bottom=parseFloat(style.paddingBottom)||0;
 const height=Math.max(0,Math.floor(window.innerHeight-section.getBoundingClientRect().top-bottom-8));
 const width=Math.floor(board.clientWidth);if(width<1)return;
 const heading=section.querySelector('.uw-subtitle'),space=Math.max(0,height-(heading?.offsetHeight||16)-64);
 const n=cells.length,min=106,maxCols=Math.min(n,width<440?2:width<750?3:6,Math.max(1,Math.floor(width/122)));
 let best={cols:1,diameter:0,score:-Infinity,rows:n};
 for(let cols=1;cols<=maxCols;cols++){
  const rows=Math.ceil(n/cols);
  const diameter=Math.floor(Math.min(width/cols-20,(space-(rows-1)*14)/rows-8,300));
  const balance=(n%cols===0?8:0)+(rows===2?5:0);
  const score=diameter+balance;
  if(score>best.score)best={cols,rows,diameter,score};
 }
 // If the viewport is too short, keep targets legible and let the page scroll.
 if(best.diameter<min){best.cols=maxCols;best.rows=Math.ceil(n/best.cols);best.diameter=Math.max(78,Math.min(min,Math.floor(width/best.cols-16)));}
 const needed=best.rows*(best.diameter+8)+(best.rows-1)*14+24;
 section.style.setProperty('--settings-cols',best.cols);
 section.style.setProperty('--settings-diameter',best.diameter+'px');
 section.style.setProperty('--settings-height',Math.max(height,needed+48)+'px');
 section.style.setProperty('--settings-board-height',Math.max(space,needed)+'px');
}
let frame;function schedule(){cancelAnimationFrame(frame);frame=requestAnimationFrame(layout);}
schedule();window.addEventListener('resize',schedule);document.fonts?.ready.then(schedule);
if(window.ResizeObserver){let lastWidth=0;new ResizeObserver(()=>{const w=board.clientWidth;if(w!==lastWidth){lastWidth=w;schedule();}}).observe(board);}
})();