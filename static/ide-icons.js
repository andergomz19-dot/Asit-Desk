/* Decoración visual: no cambia eventos, enlaces, formularios ni texto accesible. */
(() => {
'use strict';
const norm=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/^[\s+＋←→▷]+|[\s→↕↑↓]+$/g,'').replace(/\s+/g,' ').trim();
const names=new Map();
const add=(icon,labels)=>labels.split('|').forEach(label=>names.set(norm(label),icon));
add('layout-dashboard','Panel de información');add('calendar-days','Programador|Trimestre');add('users','Disponibilidad de usuarios|Usuarios y equipos|Seleccionar usuarios|Administración de recursos');add('clipboard-list','Tareas');add('alarm-clock','Recordatorios');add('megaphone','Anuncios');add('maximize','Pantalla completa|Abrir conversación completa');add('settings-2','Ajustes de vista');add('plus-circle','Nueva incidencia|Nuevo incidente|Nueva clasificación|Nuevo departamento|Nueva prioridad|Nuevo rol|Crear departamento');add('list','Ver bandeja|Ver todas|Datos y filtros accesibles');add('chevron-left','Anterior|Mes anterior|Personas|‹');add('chevron-right','Siguiente|Mes siguiente|›');add('calendar-check','Hoy');add('filter','Filtros|Filtrar actividad');add('check-check','Aplicar filtros|Marcar como leídas');add('eraser','Limpiar filtros|Limpiar|Borrar búsqueda');add('list-checks','Seleccionar todos|Todos');add('square','Ninguno');add('info','Ver descripción|Cómo leer este calendario');add('user-plus','Nuevo usuario|Asignar responsable|Agregar al proyecto');add('building','Departamentos|Cambiar área');add('refresh-cw','Actualizar mensajes|Cambiar estatus');add('flag','Cambiar prioridad');add('tags','Clasificaciones|Clasificar incidencia|Guardar clasificación|Catálogos de cierre · áreas y tipos de solución|Cargar catálogo base por área');add('save','Guardar|Guardar usuario|Guardar cambios|Guardar cambios de asignación|Guardar nombre|Guardar configuración y acceso|Guardar plantilla|Guardar mi versión');add('x','Cancelar|Cerrar|Cerrar filtros|Cerrar vista previa|Cerrar reporte|Cerrar y borrar de la vista|×');add('message-square','Abrir chat de la incidencia|Abrir mi chat');add('send','Enviar|Enviar al chat|Enviar al canal|Enviar solicitud');add('file-pen','Guardar borrador');add('file-open','Mostrar borrador');add('paperclip','Adjuntar archivos|Adjuntar archivos (opcional)|Adjuntar evidencia (opcional)');add('arrow-left','Incidencias|Volver a la incidencia|Volver|Proyectos|Volver al equipo');add('arrow-left-right','Cambiar cliente');add('clipboard-check','Registrar incidencia');add('contact','Directorio de usuarios');add('timer','Prioridades y SLA');add('shield-check','Roles y permisos|Seguridad');add('network','Usuario ↔ Clientes');add('pencil','Editar|Modificar|Reactivar / editar');add('key-round','Clave|Cambio de contraseña');add('building-2','Clientes');add('user-x','Suspender');add('user-check','Reactivar');add('trash-2','Eliminar|Eliminar proyecto|Eliminar rol');add('eye','Mostrar contraseñas|Mostrar contraseña|Abrir seguimiento');add('eye-off','Ocultar contraseñas|Ocultar contraseña');add('copy','Copiar credenciales');add('check','Aplicar cambio');add('shield','Editar matriz de permisos');add('file-spreadsheet','Descargar Excel (.xlsx)|Descargar Excel|Descargar Excel Ejecutivo (.xlsx)|Descargar credenciales Excel');add('file-text','CSV UTF-8');add('upload','Seleccionar archivo');add('scan-eye','Previsualizar sin guardar');add('file-check','Confirmar e importar usuarios válidos');add('download','Descargar credenciales CSV|Descargar material|Instalar app');add('graduation-cap','Mi aprendizaje');add('chart-column','Cumplimiento de capacitación|Reportes|Mi actividad');add('book-open','Iniciar curso');add('play','Continuar aprendiendo|Continuar donde te quedaste|Reproducir fondo');add('history','Repasar lecciones');add('file-plus','Publicar manual');add('folder-up','Cargar carpeta de curso|Publicar carpeta como curso');add('settings','Administrar');add('check-circle','Marcar lección como completada|Lección completada');add('door-open','Cerrar aula');add('file-chart-column','Exportar vista PDF');add('calendar','7 días|Últimos 7 días');add('calendar-range','Este mes');add('rotate-ccw','Restablecer');add('activity','Actividad por usuario');add('message-circle','Abrir chat interno|Chat interno');add('minus','Minimizar chat');add('ellipsis','Más opciones');add('smile','Emojis|☺');add('ticket','Asignar incidencia|Reportar incidencia|Reportar una incidencia sin cuenta');add('external-link','Abrir incidencia|Ver incidencias del proyecto');add('bot','Preguntar al asistente IA');add('folder-kanban','Proyectos / clientes|Crear proyecto');add('globe','Portal público');add('lock','Guardar contraseña');add('files','Plantillas|Personalizar mis plantillas');add('mail','Correo Outlook');add('mail-plus','Conectar con Microsoft');add('power','Desactivar');add('plus','Agregar rápidamente|Agregar|Nuevo');add('clipboard-plus','Agregar tarea');add('zap','Activador');add('log-in','Iniciar sesión|Acceso al portal');add('log-out','Cerrar sesión');add('play-circle','Ver presentación');add('pause','Pausar fondo');add('camera','Guardar foto');add('user-circle','Usar avatar seleccionado');add('image-off','Quitar foto');add('search','Consultar folio|Consultar mi folio');add('headset','Chatear con soporte');add('message-square-plus','Iniciar chat');add('bell-ring','Activar avisos del navegador');add('inicio','Ir al inicio');
const status={'nueva':'status-nueva','en atencion':'status-en-atencion','en espera':'status-en-espera','escalada':'status-escalada','resuelta':'status-resuelta','cerrada':'status-cerrada'};
const priority={'baja':'priority-baja','media':'priority-media','alta':'priority-alta','critica':'priority-critica'};
const selector='button,a,summary,label.chat-attachments,label:has(input[type=file]),[data-cell=estatus],[data-cell=prioridad],.pill';
function decorate(e){
 if(e.closest('#triage,.triage-heading,#triage-preview')||!e.matches(selector)||e.matches('[data-emoji],[data-sort],[data-asit-custom-icon],.brand,.profile-link,.client-choice,.project-card-item,.folio,.calendar-event,.chat-person')||e.querySelector('.asit-art,img,canvas'))return;
 let text=norm(e.textContent),aria=norm(e.getAttribute('aria-label')||e.title),key='';
 if(e.dataset.cell==='estatus'||e.matches('.pill'))key=status[text]||'';
 else if(e.dataset.cell==='prioridad')key=priority[text]||'';
 else if(e.dataset.cell)key=({area:'building-2',kind:'tags',responsable:'asignar'})[e.dataset.cell]||'';
 else if(e.matches('#open-filters'))key='filter';
 else if(e.matches('.triage-preview-trigger'))key='info';
 else if(e.matches('[data-availability-prev],[data-calendar-prev]'))key='chevron-left';
 else if(e.matches('[data-availability-next],[data-calendar-next]'))key='chevron-right';
 else if(e.matches('label:has(input[type=file])'))key='paperclip';
 else if(e.matches('[data-check-all]'))key='list-checks';
 else if(e.matches('[data-check-none]'))key='square';
 else if(e.dataset.action==='edit')key='pencil';
 else if(e.dataset.action==='clients')key='building-2';
 else if(e.dataset.action==='password')key='key-round';
 else key=names.get(text)||names.get(aria)||'';
 if(!key&&text.startsWith('ver descripcion de '))key='info';
 if(!key&&text.startsWith('filtro: '))key='filter';
 if(!key&&text.startsWith('descargar excel'))key='file-spreadsheet';
 if(!key&&text.startsWith('guardar '))key='save';
 if(!key){e.classList.remove('asit-action-art');delete e.dataset.asitAction;delete e.dataset.asitSymbol;return;}
 if(e.dataset.asitAction!==key){e.classList.add('asit-action-art');e.dataset.asitAction=key;}
 const symbol=/^[×✕‹›⛶⚙☺ⓘ]$/.test(e.textContent.trim());
 if(symbol){e.dataset.asitSymbol='true';if(!e.getAttribute('aria-label'))e.setAttribute('aria-label',e.title||({'chevron-left':'Anterior','chevron-right':'Siguiente',x:'Cerrar',info:'Información',smile:'Emojis'})[key]||text);}
 else delete e.dataset.asitSymbol;
}
function bindIcons(root=document){if(root instanceof Element)decorate(root);root.querySelectorAll(selector).forEach(decorate);}
window.bindIcons=bindIcons;
bindIcons();
let pending=new Set(),frame=0;
const observer=new MutationObserver(changes=>{
 for(const m of changes){
  const target=m.target.nodeType===1?m.target:m.target.parentElement;
  if(target?.closest('#triage,.triage-heading,#triage-preview'))continue;
  if(target){const control=target.closest(selector);if(control)pending.add(control);}
  for(const child of m.addedNodes||[])if(child.nodeType===1&&!child.closest('#triage,.triage-heading,#triage-preview'))pending.add(child);
 }
 if(pending.size&&!frame)frame=requestAnimationFrame(()=>{frame=0;const nodes=pending;pending=new Set();for(const n of nodes)if(n.isConnected&&!nodes.has(n.parentElement))bindIcons(n);});
});
observer.observe(document.body,{childList:true,characterData:true,subtree:true});
})();
