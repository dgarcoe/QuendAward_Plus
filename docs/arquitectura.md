# Arquitectura y desarrollo de QuendAward Plus

QuendAward Plus es una aplicación Django con vistas HTML, JavaScript sin compilación y PostgreSQL en producción. La aplicación Django se llama `coordination`. Los procesos web y de importación comparten la base de datos. El bot de Telegram es opcional.

## Dónde hacer cada cambio

| Función | Entrada | Reglas y datos |
| --- | --- | --- |
| Enrutamiento | `config/urls.py` | `coordination/urls.py` mantiene los nombres públicos. Las rutas UUID de QSL preceden a las de indicativo. |
| Inicio de sesión y cuenta | `web/accounts.py` | `directory.py`, `oidc.py`, `scim.py`, `passwords.py` |
| Visibilidad y edición | `web/awards.py` | `award_access.py` decide permisos. `activity_policy.py` calcula fechas y combinaciones permitidas. |
| Actividad y reservas | `web/activity.py`, `web/panel.py`, `web/reservations.py` | `services.py` mantiene la interfaz compartida con Telegram. El módulo `reservations/` contiene las reglas y el adaptador de Django. |
| Libro y exportación | `web/logbook.py` | `logbook/`, `qso_filters.py`, `qso_statistics.py`, `adif.py` |
| Importación | `qso_upload.py` | `qso_import.py` y `management/commands/qso_worker.py` |
| Diplomas | `diplomas.py` | `diploma_settings.py`, `diploma_validation.py`, `diploma_rules.py`, `diploma_scoring.py` |
| Documentos públicos | `public_lookup.py`, `qsl.py`, `diplomas.py` | `qsl_layout.py` y `diploma_layout.py` definen capas. Los módulos `*_render.py` generan los archivos. |
| Chat y avisos | `chat.py`, `announcements.py` | Django guarda los mensajes. MQTT notifica cambios a los clientes conectados. |

Las rutas de módulos de la tabla son relativas a `coordination/`, salvo `config/urls.py`. El archivo `views.py` conserva importaciones anteriores. Añade las vistas nuevas al módulo de su función y enlázalas desde `coordination/urls.py`.

## Reservas

La web y Telegram llaman a `services.reserve` y `services.release`. Cada canal gestiona
sus formularios o confirmaciones. El servicio vuelve a comprobar los permisos y el
estado de la reserva dentro de una transacción.

- `reservations/domain.py` define la casilla, comprueba el estado operativo y el plan
  de bandas, y decide quién puede liberar. El calendario y el cálculo del plan siguen
  en `activity_policy.py`.
- `reservations/application.py` comprueba la disponibilidad antes de pedir el cambio.
  El puerto `Reservations` limita la operación al operador y al indicativo ya autorizados.
- `reservations/django_adapter.py` bloquea operador e indicativo en ese orden, traduce
  errores y realiza el cambio atómico. El cierre y la apertura comparten instante.
  El historial, el mensaje de chat y la cola de Telegram se revierten si falla la escritura.
  La notificación MQTT se programa al confirmar la transacción.

Para probar las reglas sin instalar Django, ejecuta
`python -S -m unittest coordination.test_reservation_core` desde la raíz.
Para verificar la reversión de los cambios y los bloqueos simultáneos, usa PostgreSQL
y ejecuta `python manage.py test coordination.test_reservation_adapter coordination.tests.ConcurrentReservationTests`.

## Importación ADIF

`adif.py` lee los campos y normaliza cada contacto. Si falta la banda, intenta deducirla de la frecuencia. La función `records` entrega los datos del contacto sin identificadores de almacenamiento.

`logbook/importing.py` procesa los bytes de una subida pequeña de una vez o los de una tarea en bloques de 500 registros. El adaptador de escritura recibe los contactos válidos y devuelve cuántos se insertaron. La diferencia se contabiliza como duplicados de importación.

`qso_import.py` asigna el identificador de lote y delega los conflictos en la restricción única de la base de datos. El trabajador guarda los contactos, los contadores y la posición en bytes en la misma transacción. Si falla una escritura, puede reanudar desde el último bloque confirmado.

Ejecuta `python -S -m unittest coordination.test_import_core` para probar el procesamiento sin Django.

## Repeticiones en el libro de QSOs

La restricción `unique_qso_import` evita insertar dos veces el mismo contacto del mismo operador en un indicativo especial. Compara corresponsal, fecha, hora, banda y modo. Cambiar la regla de puntuación conserva los registros importados.

`logbook/domain.py` define qué contactos se consideran repetidos en toda la actividad. Cuando se puntúa por modo y está habilitada la agrupación, se utiliza la familia definida en `scoring_modes.py`. Por ejemplo, USB y LSB cuentan como SSB y conservan su modo original en el ADIF.

`QSO.activity_duplicates(award)` delega en `logbook/django_adapter.py`. La consulta ordena por fecha, hora e identificador. Para filtrar por operador, fecha o página, usa los identificadores de repetidos como subconsulta sobre el libro completo del indicativo. Si filtras antes, podrías dar por válido un contacto porque el primero quedó fuera de la vista.

Ejecuta `python -S -m unittest coordination.test_logbook_core` para comprobar las reglas sin Django y `python manage.py test coordination.test_duplicates` para verificar el cálculo SQL y los filtros.

## Puntuación y concesión de diplomas

`diploma_rules.py` consulta los QSOs válidos, convierte cada categoría en un objeto `Criteria` y traduce los requisitos pendientes para la interfaz. Proporciona al motor la función que comprueba la zona DXCC del corresponsal.

`diploma_scoring.py` calcula los puntos, el progreso, el derecho a diploma y las clasificaciones sin consultar Django. La clasificación general muestra el nivel compartido más alto alcanzado y evalúa por separado las categorías con reglas propias. Para calcularla, entrega los contactos ordenados por indicativo. El motor procesa un corresponsal cada vez.

La emisión y la descarga en `diplomas.py` siguen usando la misma evaluación que la consulta pública. Los cambios en las reglas se pueden probar con `python -S -m unittest coordination.test_diploma_core`.

## Emisión de documentos

`documents/application.py` define las caras y los formatos de QSL, los nombres de descarga y la secuencia de emisión del diploma. Las vistas gestionan la cola y la respuesta HTTP. La composición de imágenes y la codificación siguen en `qsl_render.py` y `diploma_render.py`.

`documents/django_adapter.py` comprueba la elegibilidad bajo bloqueo y reserva un número estable antes de generar el PDF. La transacción termina antes del renderizado. Si falla, el siguiente intento reutiliza el número. Los contadores registran documentos generados correctamente, sin confirmar la recepción por el navegador. Las vistas previas omiten el registro.

Ejecuta `python -S -m unittest coordination.test_document_core` para probar formatos y reintentos sin Django. Para comprobar los bloqueos usa PostgreSQL y `python manage.py test coordination.test_diploma_transactions`.

## Integraciones externas

Los tres adaptadores de red funcionan sin cargar Django. La aplicación decide quién puede actuar y cuándo se confirma una transacción.

- `telegram_transport.py` ejecuta las peticiones HTTP y traduce los errores a `BotError`. El comando `telegram_bot` conserva la configuración, el cursor y la política de reintentos.
- `mqtt_transport.py` publica una señal de cambio y escucha las salas que recibe. `chat.py` calcula las salas autorizadas, publica tras confirmar la escritura y transforma las señales en eventos SSE. El contenido de los mensajes permanece en la base de datos.
- `dx_transport.py` gestiona Telnet. `classify_reply` distingue confirmación, rechazo y respuesta incierta. El eco del comando no confirma un spot. `dx_cluster.py` conserva la autorización y registra el intento antes del envío para evitar repeticiones.

Ejecuta `python -m unittest coordination.test_transports` con las dependencias instaladas para probar los adaptadores sin tráfico externo. Para probar el chat entre sesiones, configura `CHAT_MQTT_HOST` con un broker aislado y ejecuta `python manage.py test coordination.test_chat`.

## Reglas que deben mantenerse

- **Reservas.** Bloquea primero el operador y después el indicativo. Comprueba el destino antes de liberar la casilla anterior. Un gestor de indicativo necesita además permisos de administrador global para liberar una reserva ajena.
- **Calendario.** La actividad termina a medianoche del día siguiente en su zona horaria. La revisión de 24 horas permite corregir el libro y reanudar importaciones pendientes. No vuelve a abrir las reservas. Los días de los QSOs se calculan en UTC.
- **Duplicados.** La importación descarta registros idénticos según la clave del modelo. La regla de actividad marca repeticiones entre operadores sin borrar el historial. Calcula el orden sobre todo el indicativo antes de aplicar filtros de visibilidad. En las nuevas actividades por puntos, los submodos agrupados comparten familia de puntuación. La migración 0032 preserva el criterio de las anteriores.
- **Diplomas.** Usa la misma evaluación en consulta, descarga y verificación. Si se retira un lote, la verificación puede dejar de ser válida. La numeración se reserva antes de renderizar. Un fallo conserva el número para el reintento sin incrementar las descargas.

## Interfaz

En `static/`, `app.js` controla idioma, navegación y confirmaciones. `live-updates.js` actualiza reservas y avisos. `qso-charts.js` dibuja las gráficas y expone `window.renderQsoChart` para `report.js`. `import-progress.js` consulta los lotes pendientes. Los estilos comunes están en `app.css` y los específicos en `activity.css`, `chat.css` y `logbook.css`.

Para una ruta bajo prefijo usa `reverse()`, `{% url %}` y `{% static %}`. Comprueba la página a 390 y 1440 píxeles. Abre una confirmación mientras otra sesión modifica la tabla. Cambia las seis pestañas del libro y revisa que el documento conserve la posición.

## Entorno local

Desde un clon independiente, usa Python 3.12 y Node.js 22. Ejecuta los comandos en una terminal sin variables de producción. Para SQLite deja sin definir `POSTGRES_HOST`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Para probar ficheros grandes abre otra terminal con el mismo entorno y ejecuta `python manage.py qso_worker`. En desarrollo local puedes instalar las comprobaciones previas al commit con `pre-commit install`.

## Pruebas

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test coordination.test_workflows
pre-commit run --all-files
node --test tests/*.test.cjs
bash tests/deploy.sh
coverage run manage.py test
coverage report
```

SQLite omite pruebas de bloqueo. Para reproducir la suite completa utiliza un PostgreSQL de pruebas con permiso para crear bases y un broker MQTT aislado en el puerto 1883. Define `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` y `CHAT_MQTT_HOST` antes de iniciar Django. El [flujo de CI](../.github/workflows/tests.yml) muestra la configuración.

Las [pruebas de integración](../coordination/test_workflows.py) usan sesiones separadas del cliente Django y ejecutan el procesador de lotes en el mismo proceso. Las pruebas del despliegue simulan Git y Docker. Para validar el proxy, los contenedores y la autenticación real sigue la [guía de mantenimiento](mantenimiento.md).

## Identidades y permisos

`identity_access.py` centraliza los vínculos externos de operadores. El emisor debe coincidir y las cuentas técnicas de Django (`is_staff` o `is_superuser`) quedan fuera de LDAP, OIDC y SCIM. Antes de actualizar una instalación OIDC, revisa los vínculos manuales de esas cuentas. Mantén una cuenta técnica local separada para `/admin/` y usa `is_coordinator` para la administración funcional de QuendAward.

LDAP exige una cuenta activa gestionada por Authentik. OIDC también acepta vínculos manuales verificados de operadores activos. Ambos comprueban de nuevo la elegibilidad al recuperar la sesión. SCIM puede localizar operadores inactivos para reactivarlos. La gestión del acceso por indicativo permanece en `award_access.py`.

Para una futura integración con Wagtail, configura el acceso del sitio por separado. Conserva los permisos de edición del blog en Wagtail y los de coordinación y gestión de indicativos en QuendAward. No uses el correo ni el indicativo para asociar automáticamente cuentas entre servicios.

## Revisión de arquitectura y rendimiento

La revisión de las importaciones directas de nivel superior no encontró ciclos entre los módulos de producción de `coordination`. Quedan fuera las importaciones dinámicas y locales. El análisis de funciones de más de ocho líneas no encontró cuerpos idénticos entre funciones de nivel superior. Estas comprobaciones no detectan todas las duplicidades semánticas.

Para comprobar que los núcleos siguen funcionando sin instalar Django, ejecuta desde la raíz del proyecto:

```sh
python -S -m unittest coordination.test_reservation_core coordination.test_import_core coordination.test_logbook_core coordination.test_diploma_core coordination.test_document_core
```

Para repetir la medición usa `python manage.py test coordination.benchmark_log` en un entorno de pruebas. El ensayo usa 500 corresponsales y dos contactos diarios por corresponsal en la misma banda y modo. La mitad de los registros son repeticiones a efectos de puntuación. La clasificación incluye cuatro categorías. Se descarta la primera ejecución y se toma la mediana de las cinco restantes.

| Cálculo | 1.000 QSOs | 10.000 QSOs | Consultas SQL por ejecución |
| --- | ---: | ---: | ---: |
| Estadísticas del libro | 15,29 ms | 126,34 ms | 1 |
| Clasificación general | 6,24 ms | 47,82 ms | 1 |
| Evaluación de una categoría para un corresponsal | 3,71 ms | 4,02 ms | 1 |

Medidas locales con PostgreSQL 17 y un único proceso. Se excluyen el navegador, la red externa, la generación de documentos y la carga concurrente. Las estadísticas y la clasificación recorren el libro. Conviene repetir la medición con datos representativos antes de introducir caché. Los tiempos no representan límites de producción.

La prueba OIDC muestra un aviso de obsolescencia de `authlib.jose` con la versión fijada de Authlib. Revisa las excepciones de validación de tokens antes de migrar a Authlib 2.

## Reporting and public document boundaries

The web entry points authenticate the caller, check award access, validate the HTTP request and wire the adapters. Scope the queryset before constructing a reader. Never pass an unrestricted log into the reporting use case. Keep duplicate ranking award-wide before applying search or pagination.

| Responsibility | Core | Adapter |
| --- | --- | --- |
| Availability and operator metrics | `reporting/domain.py`, `reporting/application.py` | `reporting/django_adapter.py` supplies live rows and UTC counts |
| Contact and activation summaries | `reporting/contacts.py`, `statistics.py`, `radio_catalog.py` | `qso_statistics.py` streams ordered rows, wires the DXCC resolver and location accumulator, and adds display colors |
| Directory, summary and log | `directory`, `award_summary`, `log_report`, `contact_page` | The Django views inject readers, URLs and pagination |
| QSL and diploma results | `documents/application.py` | `documents/django_adapter.py` supplies published records and counters. Pillow renders through the injected renderer |
| Map, PDF and editing | `static/geography.js`, `static/report-plan.js`, `static/editor-policy.js` | DOM events, local storage, Canvas, Plotly, Fabric and PDF encoding remain in browser adapters |

The core accepts plain values, structural readers and injected functions. It must not import Django, ORM models, HTTP views or image encoders. Keep public lookup validation, queue admission, post-queue publication checks and CSRF handling in the HTTP boundary. Release the rendering slot before counting a completed download. Previews never increment counters.

Run these from the repository root without a database or browser.

```sh
python -S -m unittest coordination.test_reporting_core
node --test tests/reporting.test.cjs
```

For the Django boundary, run the navigation, operator panel and public result tests with the configured project settings. Use PostgreSQL for concurrent reservations and render queue checks.
