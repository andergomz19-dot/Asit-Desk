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
