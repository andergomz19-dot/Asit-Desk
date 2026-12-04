# Control de acceso de ASIT DESK

## Activación
Configurar ASIT_SUPERUSER_RFC con el RFC exacto de la cuenta existente, activa y con acceso real. La migración se ejecuta durante initialize, en una transacción. No crea cuentas ni restablece contraseñas. Si no existe la cuenta, no inicia la nueva versión. Sin variable y sin activación anterior se conserva el modo heredado. No incorporar el RFC ni credenciales al repositorio.

Una vez activado, el identificador interno de usuario es inmutable, el índice parcial impide un segundo Superusuario y la administración de roles, usuarios y permisos queda reservada a esta cuenta. Las facultades operativas anteriores de Administrador se conservan inicialmente y pueden editarse en /roles. Excepciones antiguas previamente ignoradas se archivan para evitar habilitar denegaciones no intencionales.

## Módulos futuros
Declarar cada módulo autenticado mediante access_policy.register_module(clave, etiqueta, rutas) al cargar el catálogo de permisos. Incluir todas las rutas HTML, API, escritura, exportación y descargas del módulo. Usar la misma clave en navegación y controles de plantilla. El guard global valida la ruta antes de despachar el módulo. Las claves nuevas no se agregan a LEGACY_DEFAULT_KEYS ni a ADMIN_OPERATIONS: solo Superusuario las recibe por defecto. Las autorizaciones posteriores se configuran en la matriz por rol/usuario. Agregar pruebas de acceso directo, rol sin concesión, concesión explícita, y navegación oculta. No basta ocultar un botón.