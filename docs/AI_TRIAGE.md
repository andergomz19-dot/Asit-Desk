# Smart Triage V4.0 — IA semántica opcional

La recepción de correos conserva las reglas locales y usa la API Responses solo cuando no hay clasificación documental inequívoca y no existe conflicto, cancelación, proyecto duplicado o buzón forzado. El modelo no tiene herramientas ni acceso a la base de datos. Solo recibe tokens de vocabulario operativo fijo, con omisiones, y nombres de áreas/tipos activos (no descripciones libres ni datos de usuarios). La selección se valida contra el catálogo vigente; la asignación personal exige además corroboración local y un único candidato autorizado por catálogo, área, permisos y proyecto.

## Configuración Railway
- OPENAI_API_KEY: reutilizar la variable existente. Nunca exponerla.
- ASIT_TRIAGE_AI_ENABLED: 0 por defecto. Activar con 1 únicamente después de autorizar el tratamiento externo de los datos operativos y verificar con pruebas sintéticas.
- ASIT_TRIAGE_AI_MODEL: gpt-4.1-mini por defecto, sujeto a disponibilidad del proyecto API.

El vocabulario filtrado limita la información externa, pero no constituye una garantía de anonimización: términos operativos pueden describir contextos de atención. Revisar privacidad, tratamiento de datos, retención y condiciones contractuales antes de activar. store=false no equivale a retención cero. Los nombres del catálogo deben ser etiquetas operativas sin datos personales.

Ante timeout (8 segundos), cuota, respuesta inválida, rechazo o modelo no disponible, se conservan los resultados locales. No se reintenta dentro de la recepción. No se cambia el flujo de tickets existentes, prioridades clínicas, permisos, ni selección de proyectos ambiguos.

## Pruebas
python -m unittest test_department_mailboxes
python tests/academy_bi.py

Pruebas del proveedor con simulación; una prueba en vivo con datos sintéticos requiere credenciales y habilitación autorizadas. Medir exactitud por departamento, falsos positivos, proporción de revisión y latencia antes de extender el uso.
