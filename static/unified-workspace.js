(()=>{'use strict';
const main=document.querySelector('main[data-workspace-path]');if(!main)return;
const path=main.dataset.workspacePath,section=path.split('/')[1],settings=['configuracion-general','proyectos','control-de-acceso','usuarios','configuraciones','clasificaciones','roles','clave','plantillas','outlook','seguridad','menu-lateral','manuales','notificaciones','perfil','ayuda','incidencias'];
const isClient=path==='/control-de-acceso/clientes'||section==='proyectos';
const already=main.querySelector('.access-settings-bar,.cls-nav')||path==='/reportes';
const legacy=path!=='/incidencias'&&path!=='/clave'&&path!=='/control-de-acceso/clave'&&settings.includes(section)&&!already&&(!['incidencias','clasificaciones','control-de-acceso','manuales'].includes(section)||['/incidencias','/clasificaciones/cierre','/control-de-acceso/clientes','/manuales'].includes(path));
const paths={plus:'M12 4v16M4 12h16',upload:'M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5',save:'M5 3h12l4 4v14H3V3h2M7 3v7h10V3M7 21v-7h10v7',filter:'M3 4h18l-7 8v7l-4 2v-9z',check:'m4 12 5 5L20 6',folder:'M3 6h7l2 2h9v12H3z',key:'M14 4a5 5 0 1 1-3 9L4 20H2v-3l7-7a5 5 0 0 1 5-6z',reset:'M3 10a9 9 0 1 1 2 8M3 4v6h6',send:'M3 3l18 9-18 9 4-9zM7 12h14',trash:'M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6',edit:'M4 20l4-1L20 7l-4-4L4 15z',user:'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8M4 21v-2a8 8 0 0 1 16 0v2',link:'M10 13l4-4M8 16l-2 2a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0M16 8l2-2a4 4 0 0 1 6 6l-5 5a4 4 0 0 1-6 0'};
function svg(name){const ns='http://www.w3.org/2000/svg',s=document.createElementNS(ns,'svg'),p=document.createElementNS(ns,'path');s.setAttribute('viewBox','0 0 24 24');s.setAttribute('aria-hidden','true');p.setAttribute('d',paths[name]||paths.plus);s.append(p);return s;}
function iconize(el,name,tone,label){if(!el||el.dataset.uwIcon)return;const title=label||el.getAttribute('aria-label')||el.title||el.textContent.trim();if(!title)return;el.dataset.uwIcon=name;el.title=title;el.setAttribute('aria-label',title);el.classList.add('uw-icon',tone||'blue');el.replaceChildren(svg(name));}
let bar=main.querySelector('.settings-tabs'),actions=null;
if(legacy){if(!bar){bar=document.createElement('nav');main.prepend(bar);}bar.classList.add('uw-toolbar');const title=main.querySelector('h1');if(title&&!bar.contains(title)){const block=document.createElement('div');block.className='uw-title';block.append(title);bar.prepend(block);}const links=document.createElement('div');links.className='uw-nav-links';for(const a of [...bar.children])if(a.matches('a,button'))links.append(a);bar.append(links);actions=document.createElement('div');actions.className='uw-actions';bar.append(actions);main.classList.add('uw-fit');}
function proxy(original,kind,tone){if(!original||!actions)return;const b=document.createElement('button');b.type='button';iconize(b,kind,tone,original.getAttribute('aria-label')||original.title||original.textContent.trim());b.onclick=()=>original.click();actions.append(b);original.classList.add('uw-proxy-original');original.tabIndex=-1;original.setAttribute('aria-hidden','true');const observer=new MutationObserver(()=>{b.disabled=original.disabled;b.hidden=original.hidden;});observer.observe(original,{attributes:true,attributeFilter:['disabled','hidden']});b.disabled=original.disabled;b.hidden=original.hidden;}
function dialogButton(id,label,kind,tone){const dlg=document.getElementById(id);if(!dlg||!actions)return;const b=document.createElement('button');b.type='button';iconize(b,kind,tone,label);b.onclick=()=>dlg.showModal();actions.append(b);}
for(const btn of main.querySelectorAll('[data-uw-close]'))btn.addEventListener('click',()=>btn.closest('dialog').close());
if(isClient){dialogButton('client-editor','Nuevo cliente / asignar integrante','plus','green');if(new URLSearchParams(location.search).has('nuevo'))document.getElementById('client-editor')?.showModal();}
if(section==='plantillas')dialogButton('template-editor','Nueva plantilla','plus','green');
if(section==='outlook'){dialogButton('mailbox-editor','Nuevo buzón','plus','green');for(const b of main.querySelectorAll('button[value=connect],button[value=enable],button[value=disable]'))iconize(b,b.value==='connect'?'link':'check',b.value==='disable'?'amber':'green');}
if(section==='notificaciones')proxy(main.querySelector('[data-notification-content] form button'),'check','green');
if(section==='clave')proxy(main.querySelector('form button.primary'),'save','green');
if(section==='perfil'){const a=main.querySelector('.card a[href="/control-de-acceso/clave"]');if(a&&actions){iconize(a,'key','blue');actions.append(a);}}
if(section==='manuales'){proxy(main.querySelector('[data-publish=single]'),'plus','green');proxy(main.querySelector('[data-publish=folder]'),'upload','blue');}
if(path==='/incidencias'){
 const heading=main.querySelector('.triage-heading'),controls=heading?.querySelector('.triage-actions');
 if(heading&&controls){
  heading.classList.add('uw-incident-bar');controls.classList.add('uw-actions');
  for(const a of controls.querySelectorAll('a'))iconize(a,a.href.includes('nueva')?'plus':a.href.includes('importar')?'upload':'folder',a.href.includes('nueva')?'green':'blue');
  const filter=main.querySelector('#open-filters');if(filter)controls.prepend(filter);
 }
}
if(section==='menu-lateral')for(const b of main.querySelectorAll('[data-menu-preferences] button[name=action]'))proxy(b,b.value==='reset'?'reset':'save',b.value==='reset'?'amber':'green');
if(section==='ayuda')iconize(main.querySelector('#help-send'),'send','green');
function userIcons(){for(const b of main.querySelectorAll('.iam-actions button[data-action]'))iconize(b,({edit:'edit',clients:'user',password:'key',status:'check',delete:'trash'})[b.dataset.action],b.dataset.action==='delete'?'red':b.dataset.action==='status'?'amber':'blue');}
if(section==='usuarios'||section==='control-de-acceso')userIcons();
const directory=main.querySelector('#iam-rows');if(directory)new MutationObserver(userIcons).observe(directory,{childList:true,subtree:true});
function pagerFor(container,rows){
 if(!container||rows.length<2)return;
 let page=0,size=1;
 const nav=document.createElement('div');nav.className='uw-pager';const prev=document.createElement('button'),next=document.createElement('button'),label=document.createElement('span');prev.type=next.type='button';prev.textContent='‹';next.textContent='›';prev.setAttribute('aria-label','Página anterior');next.setAttribute('aria-label','Página siguiente');label.setAttribute('aria-live','polite');nav.append(prev,label,next);container.after(nav);
 function draw(){const per=Math.max(1,Math.floor((innerHeight-container.getBoundingClientRect().top-90)/48));size=Math.min(30,per);const pages=Math.max(1,Math.ceil(rows.length/size));page=Math.max(0,Math.min(page,pages-1));rows.forEach((row,index)=>row.hidden=index<page*size||index>=(page+1)*size);label.textContent=(page+1)+' / '+pages+' · '+rows.length+' registros';prev.disabled=page===0;next.disabled=page>=pages-1;}
 prev.onclick=()=>{page--;draw();};next.onclick=()=>{page++;draw();};window.addEventListener('resize',draw);draw();
}
if(section==='seguridad'){const table=main.querySelector('table');if(table)pagerFor(table.closest('.table-wrap')||table,[...table.querySelectorAll('tbody tr')]);}

function fit(){if(!main.classList.contains('uw-fit'))return;const top=main.getBoundingClientRect().top;main.style.setProperty('--uw-height',Math.max(240,innerHeight-top-8)+'px');}
fit();window.addEventListener('resize',fit);
})();