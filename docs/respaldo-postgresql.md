# Respaldo diario de ASIT DESK

GitHub Actions ejecuta un respaldo lógico de PostgreSQL 18 a las 08:30 UTC (02:30 CDMX). No sube volcados ni llaves privadas a GitHub. El repositorio es público. Solo se ejecuta producción desde main por schedule o workflow_dispatch, nunca desde un PR.

## Configuración previa (administración)

1. Elegir un bucket S3-compatible **privado**, independiente de la base de datos. Bloquear acceso público, activar versionado si está disponible, y configurar una regla de ciclo de vida de 30 días para el prefijo asitdesk/daily/ (incluidas versiones antiguas si corresponde). Verificar costos y cuotas. La tarea no elimina objetos. Otorgar a la credencial únicamente PutObject/GetObject en ese prefijo; no permisos de borrado ni administración del bucket.
2. Obtener la URL pública existente de PostgreSQL (DATABASE_PUBLIC_URL en Railway). Preferir una cuenta de respaldo de solo lectura con acceso a todo el esquema y datos requeridos, verificar permisos y RLS. No pegar secretos en issues, PRs, chats ni archivos del repositorio.
3. Obtener el certificado público de confianza de **la instancia real** desde una sesión autenticada de Railway; validar su huella por un canal confiable. No usar una descarga no verificada desde el proxy. La tarea exige TLS verify-ca con ese certificado específico, no acepta sslmode=require como sustituto. Renovar la confianza al rotar el certificado.
4. Generar un par de claves age en una computadora segura: age-keygen -o asit-backup.key. Conservar la llave privada y una copia de recuperación fuera de GitHub; únicamente colocar la clave pública age1... en el secreto correspondiente. Si se pierde la clave privada, los respaldos no podrán descifrarse.
5. En GitHub Settings → Secrets and variables → Actions, crear los siguientes **repository secrets**:
   - ASIT_BACKUP_DATABASE_URL
   - ASIT_BACKUP_DB_CA (PEM público confiable)
   - ASIT_BACKUP_AGE_RECIPIENT (clave pública)
   - ASIT_BACKUP_BUCKET
   - ASIT_BACKUP_S3_ENDPOINT (HTTPS)
   - ASIT_BACKUP_S3_ACCESS_KEY
   - ASIT_BACKUP_S3_SECRET_KEY
   - ASIT_BACKUP_S3_REGION
6. Ejecutar Actions → Respaldo diario PostgreSQL → Run workflow. Confirmar SUCCESS y verificar el archivo cifrado y su .sha256 en el bucket. No considerar la programación operativa hasta completar esta primera ejecución real.

## Recuperación

Descargar el archivo .dump.age y .sha256 desde el bucket privado. Verificar sha256sum -c ARCHIVO.sha256. Descifrar en equipo seguro: age -d -i asit-backup.key -o asitdesk.dump ARCHIVO.dump.age. Verificar con pg_restore --list asitdesk.dump. Restaurar **primero en una base nueva, aislada**: pg_restore --exit-on-error --no-owner --no-acl --dbname=BASE_DE_PRUEBAS asitdesk.dump. Validar incidencias, usuarios, adjuntos, permisos, conteos y acceso. No usar --clean ni apuntar a producción sin un plan aprobado.

El respaldo incluye las tablas y datos de una base, no roles globales de PostgreSQL, variables Railway, DNS, ni archivos externos a la BD. Conservar por separado en una bóveda la ASIT_SECURITY_KEY original (necesaria para los datos cifrados de la aplicación) y otras variables necesarias; no incorporarlas al volcado ni al repositorio. El repositorio contiene el código y configuración versionada no secreta.

La prueba del PR restaura datos sintéticos; la ejecución diaria valida la estructura y checksum de la copia cifrada, no restaura producción. Programar una prueba periódica de restauración aislada. El objetivo de recuperación es de hasta 24 h de datos desde el último respaldo exitoso (no es recuperación a un instante específico). Revisar fallos y alertas: GitHub puede retrasar cron y desactivar tareas programadas en repositorios públicos tras 60 días sin actividad. Verificar diariamente la última copia. Railway puede cobrar transferencia saliente y el proveedor del bucket puede cobrar almacenamiento y operaciones.