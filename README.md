# ASIT DESK
Portal de incidencias por proyecto, con Python, Jinja y PostgreSQL en Railway. SQLite está disponible para desarrollo local.

## Producción
Conecta este repositorio al servicio portal de Railway. El Dockerfile inicializa las tablas y arranca Gunicorn en PORT. El chequeo /health comprueba la conexión y el esquema. Configura DATABASE_URL con la referencia privada de Postgres, ADMIN_RFC y ADMIN_INITIAL_PASSWORD (temporal, aleatoria, mínimo 12 caracteres). El primer arranque crea al administrador únicamente en una base vacía. Ingresa con esas credenciales y cambia la contraseña. Después puedes retirar ADMIN_INITIAL_PASSWORD del servicio. El arranque posterior conserva usuarios, proyectos e historial.

## Desarrollo
Con Python 3.13, instala las dependencias con pip install -r requirements.txt. Define ADMIN_RFC y ADMIN_INITIAL_PASSWORD en el entorno y ejecuta python desk.py. Abre http://127.0.0.1:8000. Usa SQLITE_PATH para elegir el archivo local. Las credenciales y la base de desarrollo quedan fuera del repositorio.

## Operación
1. En Usuarios, registra al equipo y entrega a cada titular su clave temporal por un canal privado.
2. En Proyectos, crea el proyecto, elige responsable y agrega integrantes.
3. Registra incidencias con asunto, impacto y prioridad. Dentro del detalle puedes comentar y consultar el historial.
4. Administradores, supervisores y agentes pueden asignar, escalar, resolver y cerrar incidencias. Los usuarios pueden reportar y comentar en sus proyectos. Solo el administrador consulta todos los proyectos y gestiona cuentas e integrantes.

## Solicitudes de Microsoft 365

El canal usa Microsoft Graph con el buzón dedicado egomez@amhi.mx. Configura una aplicación de Microsoft Entra con lectura y envío restringidos a ese buzón en Exchange Online. En Railway, servicio Asit-Desk, configura MS_TENANT_ID, MS_CLIENT_ID y MS_CLIENT_SECRET y despliega. Gunicorn inicia la sincronización cuando existen las tres variables y DATABASE_URL. La clave de la aplicación debe guardarse en Railway.

Al iniciar la primera sincronización se fija una fecha de corte. Solo se procesan mensajes nuevos de la Bandeja de entrada. Se admite texto de la solicitud, sin importar el proveedor del remitente. Los archivos adjuntos no se importan. El proyecto Mesa de ayuda por correo se crea al recibir el primer mensaje. Agrega a sus agentes desde Proyectos. El acuse incluye un identificador en el asunto que debe conservarse al responder. El seguimiento exige coincidencia de identificador y remitente. En el detalle del ticket, marca «Enviar también el comentario» para responder al solicitante. Los demás comentarios permanecen en el portal.

Los envíos quedan en cola hasta que Microsoft acepta la solicitud. La aceptación no confirma entrega. Si se interrumpe la conexión después de la aceptación, un reintento puede duplicar un envío. Si cambia o vence la credencial, actualízala en Railway. Los errores de Graph aparecen en los registros como códigos HTTP sin contenido de mensajes ni secretos.
