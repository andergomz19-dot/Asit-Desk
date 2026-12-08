(() => {
'use strict';
const form=document.querySelector('#pp-report');
const mascot=document.querySelector('#pp-mascot-animated'),still=document.querySelector('#pp-mascot-still'),toggle=document.querySelector('#pp-mascot-toggle');
if(mascot&&still&&toggle){
  const motion=window.matchMedia('(prefers-reduced-motion: reduce)');
  let playing=false,failed=false;
  function setMascot(play){playing=Boolean(play&&!failed);mascot.hidden=!playing;still.hidden=playing;toggle.textContent=playing?'Pausar animación':'Reproducir animación';toggle.hidden=failed;}
  mascot.addEventListener('error',()=>{failed=true;setMascot(false);});
  toggle.addEventListener('click',()=>setMascot(!playing));
  motion.addEventListener?.('change',event=>setMascot(!event.matches));
  if(mascot.complete&&!mascot.naturalWidth)failed=true;
  setMascot(!motion.matches);
}
document.querySelectorAll('[data-pp-copy]').forEach(b=>b.addEventListener('click',async()=>{const el=document.getElementById(b.dataset.ppCopy),status=document.querySelector('#pp-copy-status');try{await navigator.clipboard.writeText(el.value);status.textContent='Código copiado.';}catch{el.focus();el.select();status.textContent='Código seleccionado. Cópialo y guárdalo.';}}));
if(!form)return;
const steps=[...form.querySelectorAll('[data-pp-step]')],markers=[...document.querySelectorAll('.pp-steps li')],prev=document.querySelector('#pp-prev'),next=document.querySelector('#pp-next'),send=document.querySelector('#pp-send'),input=form.elements.files,list=document.querySelector('#pp-files'),error=document.querySelector('#pp-file-error'),feedback=document.querySelector('#pp-feedback'),drop=document.querySelector('#pp-drop');
let current=0,submitting=false,transferable=false;
const guide=document.querySelector('#pp-guide'),guideLabel=document.querySelector('#pp-guide-label'),guideMessage=document.querySelector('#pp-guide-message');
const guidance=[
 '¡Hola! Soy tu guía de ASIT DESK. Elige el logotipo de tu institución y escribe tu nombre. Si puedes, déjame un correo o teléfono para que el equipo te contacte.',
 '¡Muy bien! Ahora cuéntame qué ocurrió. Escribe un asunto breve y describe el problema, a quién afecta y desde cuándo. No incluyas contraseñas.',
 '¿Tienes alguna captura o documento? Puedes agregar hasta 5 archivos, con un máximo de 5 MB en total. Si no tienes evidencia, continúa sin adjuntar nada.',
 '¡Ya casi terminamos! Revisa tus datos y, si todo está bien, pulsa Enviar solicitud. Al terminar recibirás tu folio y un código privado de seguimiento.'
];
function guideStep(i,message){if(!guideMessage||!guideLabel)return;guideLabel.textContent='TU GUÍA · PASO '+(i+1)+' DE 4';const value=message||guidance[i];if(guideMessage.textContent!==value)guideMessage.textContent=value;}
const validationHelp={cliente:'Primero selecciona tu institución para saber a qué cliente corresponde tu solicitud.',name:'¿Me compartes tu nombre completo? Es necesario para continuar.',contact_email:'Revisa que tu correo esté escrito correctamente. También puedes dejarlo vacío.',title:'Escribe un asunto breve para identificar tu solicitud.',impact:'Cuéntame un poco más sobre lo que ocurrió para que el equipo pueda ayudarte.'};
form.addEventListener('change',e=>{if(current===0&&e.target.name==='cliente'&&e.target.checked)guideStep(0,'¡Perfecto! Seleccionaste '+e.target.dataset.clientName+'. Completa tu nombre y continúa cuando estés listo.');});
form.addEventListener('input',e=>{if(e.target.name!=='cliente'&&guideMessage&&guideMessage.textContent===validationHelp[e.target.name]&&e.target.validity.valid)guideStep(current);});
try{input.files=new DataTransfer().files;transferable=true;}catch{}
function files(){return [...input.files];}
function fileError(){const f=files();return f.length>5||f.reduce((n,v)=>n+v.size,0)>5*1024*1024?'Selecciona hasta 5 archivos y 5 MB en total.':'';}
function renderFiles(){list.replaceChildren();files().forEach((f,i)=>{const li=document.createElement('li'),label=document.createElement('span');label.textContent=f.name+' · '+Math.max(1,Math.ceil(f.size/1024))+' KB';li.append(label);if(transferable){const b=document.createElement('button');b.type='button';b.textContent='×';b.title='Quitar '+f.name;b.setAttribute('aria-label',b.title);b.onclick=()=>{setFiles(files().filter((_,n)=>n!==i));};li.append(b);}list.append(li);});error.textContent=fileError();}
function setFiles(f){const dt=new DataTransfer();f.forEach(x=>dt.items.add(x));input.files=dt.files;renderFiles();}
input.addEventListener('change',renderFiles);
if(transferable){drop.addEventListener('dragover',e=>{e.preventDefault();drop.classList.add('pp-drag');});drop.addEventListener('dragleave',()=>drop.classList.remove('pp-drag'));drop.addEventListener('drop',e=>{e.preventDefault();drop.classList.remove('pp-drag');setFiles([...files(),...e.dataTransfer.files]);});}
function summary(){const dl=document.querySelector('#pp-summary');dl.replaceChildren();const vals=[['Cliente',form.querySelector('input[name="cliente"]:checked')?.dataset.clientName],['Solicitante',form.elements.name.value],['Correo',form.elements.contact_email.value],['Teléfono',form.elements.contact_phone.value],['Asunto',form.elements.title.value],['Descripción',form.elements.impact.value],['Referencia',form.elements.reference.value],['Adjuntos',files().map(f=>f.name).join(', ')||'Sin archivos']];for(const [k,v] of vals){if(!v)continue;const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=k;dd.textContent=v;dl.append(dt,dd);}}
function show(i,focus=false){current=i;guideStep(i);steps.forEach((s,n)=>s.hidden=n!==i);markers.forEach((m,n)=>{m.classList.toggle('pp-done',n<i);if(n===i)m.setAttribute('aria-current','step');else m.removeAttribute('aria-current');});prev.hidden=i===0;next.hidden=i===3;send.hidden=i!==3;if(i===3)summary();if(focus){const heading=steps[i].querySelector('h3');heading.tabIndex=-1;heading.focus({preventScroll:true});if(window.matchMedia('(max-width:760px)').matches)guide?.scrollIntoView({block:'start',behavior:'instant'});}}
function validate(i){for(const el of steps[i].querySelectorAll('input,select,textarea')){if(el.required&&typeof el.value==='string'&&!el.value.trim()){el.setCustomValidity('Completa este campo para continuar.');el.addEventListener('input',()=>el.setCustomValidity(''),{once:true});el.reportValidity();return false;}if(!el.reportValidity())return false;}if(i===2&&fileError()){error.textContent=fileError();guideStep(i,'Revisemos los archivos: el límite es de 5 archivos y 5 MB en total. Retira los que excedan ese límite para continuar.');return false;}return true;}
next.onclick=()=>{if(validate(current))show(current+1,true);};prev.onclick=()=>show(current-1,true);
form.addEventListener('submit',e=>{if(submitting){e.preventDefault();return;}if(current!==3){e.preventDefault();if(validate(current))show(current+1,true);return;}if(fileError()){e.preventDefault();show(2,true);error.textContent=fileError();guideStep(2,'Revisemos los archivos: el límite es de 5 archivos y 5 MB en total.');return;}submitting=true;send.disabled=true;feedback.textContent='Registrando tu solicitud…';guideStep(3,'Estoy registrando tu solicitud. Conserva esta pantalla hasta recibir tu folio.');});
form.addEventListener('invalid',e=>{const i=steps.findIndex(s=>s.contains(e.target));if(i>=0){if(i!==current)show(i);guideStep(i,validationHelp[e.target.name]||'Revisa el campo indicado para poder continuar.');}},true);
window.addEventListener('pageshow',()=>{submitting=false;send.disabled=false;feedback.textContent='';guideStep(current);});show(0);renderFiles();
})();