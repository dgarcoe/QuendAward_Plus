# Mantenimiento de QuendAward Plus

Ejecuta estos comandos desde la raíz del repositorio en el servidor. El script `deploy.sh` selecciona los archivos Compose según el fichero `.env`. Consulta la [guía de operación](operacion.md) para el montaje inicial y los detalles de Nginx.

## Actualización habitual

1. Revisa el estado de Git y de los servicios. Si hay cambios locales, comprueba su origen antes de actualizar.
2. Guarda una copia de la base de datos. Conserva también una copia protegida de la configuración externa.
3. Actualiza y revisa las migraciones y los servicios.

```bash
git status --short
git rev-parse HEAD
./deploy.sh status
./deploy.sh backup && ./deploy.sh update
./deploy.sh status
./deploy.sh compose exec web python manage.py migrate --check
```

Anota la revisión de Git y la ruta del archivo de copia. Si un paso falla, detén la actualización y revisa su salida. El propio comando `update` ejecuta `git pull --ff-only`, reconstruye las imágenes, espera a PostgreSQL, aplica migraciones y levanta los servicios. Si se configura `DEPLOY_NGINX_CONTAINER`, también comprueba y recarga Nginx.

El comando `backup` genera un archivo `.dump` en `$HOME/quendaward-backups/`. El archivo contiene datos privados. Guárdalo fuera del servidor con acceso restringido. Conserva por separado los ficheros de entorno, los certificados, Nginx y la copia de Authentik si utilizas ese servicio.

## Comprobaciones tras actualizar

- Abre la URL de acceso real bajo el prefijo configurado. Comprueba los estilos y que el inicio de sesión vuelve al prefijo.
- Revisa que el gestor puede consultar el libro consolidado y el operador solo su parte.
- Usa un indicativo de pruebas y dos sesiones para confirmar una reserva y ver su actualización. Libera la reserva al terminar.
- Comprueba en una ventana privada la consulta de QSL y diploma de una actividad de prueba. Descargar documentos incrementa los contadores.
- Si empleas Authentik, comprueba el acceso de una cuenta de prueba ya sincronizada y revisa las [instrucciones LDAP](ldap.md).

## Diagnóstico

| Síntoma | Primera comprobación |
| --- | --- |
| Nginx devuelve 502 | Comprueba `./deploy.sh status` y `./deploy.sh logs web`. Verifica la red compartida y el destino del proxy. El proceso web escucha en el puerto 8000 del contenedor. |
| Se pierde el prefijo | Revisa `DJANGO_URL_PREFIX`, la URL de retorno y que Nginx retire el prefijo una sola vez. |
| La cuadrícula no cambia | Cierra las confirmaciones y vuelve a la pestaña visible. Inspecciona la solicitud a `awards/<id>/state/`. Si la revisión coincide, la respuesta puede contener solo la revisión. |
| El chat tarda en actualizarse | Revisa `./deploy.sh logs chat-broker web` y la conexión de eventos en el navegador. Mantén el broker dentro de su red privada. |
| Un ADIF queda pendiente | Comprueba primero la fecha, la zona horaria y la revisión. Si el libro admite cambios, consulta `./deploy.sh logs qso-worker`. |
| Se genera un PDF pero cambia su validez | Revisa las reglas, las repeticiones y los lotes retirados. La verificación recalcula los requisitos con los contactos disponibles. |

Los ficheros desde 256 KiB se encolan. El trabajador procesa bloques de hasta 500 registros y conserva la posición entre bloques. Un libro bloqueado pausa el trabajo. Durante la revisión, el trabajador puede continuar. Si el lote termina con error, revisa el registro del trabajador antes de volver a subirlo. No compartas credenciales, cookies ni datos de los contactos al enviar registros de diagnóstico.

## Ensayo de recuperación

Usa un archivo de confianza y un equipo con Docker. Sustituye la ruta por la que indicó la copia.

```bash
sh deploy/restore-rehearsal.sh /ruta/a/la/copia.dump
```

El ensayo restaura en un PostgreSQL temporal aislado. Compara los recuentos con los esperados y guarda el recibo. La base en producción permanece intacta. Si una actualización falla después de migrar, revisa la compatibilidad del esquema con la versión anterior antes de revertir el código. Prueba la recuperación en un entorno separado antes de sustituir datos reales.

Consulta también la [arquitectura y las pruebas](arquitectura.md).

## Límites de acceso y descargas

La migración 0033 crea contadores temporales en la base de datos. No hace falta desplegar otro servicio. Los dos procesos web comparten las cuotas en PostgreSQL. El proceso `qso-worker` elimina los contadores caducados durante su comprobación periódica. Las claves se derivan con HMAC y la clave secreta de Django. Los nuevos eventos de autenticación fallida indican la ruta, sin registrar las credenciales.

### Proxy inverso

Antes de actualizar, comprueba que la petición llegue a Django únicamente desde un proxy de confianza cuando uses `TRUST_PROXY=1`. Nginx debe sobrescribir las dos cabeceras en la ubicación de QuendAward, como en [el ejemplo](../deploy/nginx-location.conf).

```nginx
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-Proto $scheme;
```

Si Nginx recibe tráfico desde otro proxy o CDN, verifica antes que `$remote_addr` corresponda al visitante. Sin una dirección válida se usa la del par de la conexión, lo que puede agrupar a todos los visitantes. Con `TRUST_PROXY=0` la aplicación ignora X-Real-IP. Para usuarios detrás de una misma red las cuotas por IP son compartidas.

### Valores predeterminados

Solo añade las variables que quieras modificar al fichero `.env` principal. Usa enteros positivos. Para aplicar cambios locales de configuración ejecuta `./deploy.sh start`.

| Variable | Valor | Ámbito |
| --- | ---: | --- |
| LOGIN_PAIR_LIMIT | 5 | Envíos por cuenta e IP en 60 segundos |
| LOGIN_ACCOUNT_LIMIT | 15 | Envíos por cuenta en 5 minutos |
| LOGIN_IP_LIMIT | 30 | Envíos por IP en 5 minutos |
| PUBLIC_QUERY_LIMIT | 30 | Consultas por IP en 60 segundos, incluidas las solicitudes de descarga y la verificación de diplomas |
| PUBLIC_DOWNLOAD_LIMIT | 10 | Solicitudes por IP en 60 segundos, con cupos separados para QSL y diplomas |
| PUBLIC_RENDER_SLOTS | 4 | Generaciones públicas simultáneas entre ambos tipos de documento. Máximo configurable de 32 |
| PUBLIC_QUEUE_SIZE | 20 | Solicitudes en espera entre QSL y diplomas. Máximo 50 |
| PUBLIC_QUEUE_SECONDS | 25 | Espera máxima en segundos antes de generar. Máximo 45 |

Los dos formularios de acceso, técnico y de operador, disponen de contadores independientes. Las cuotas se aplican antes de validar las credenciales, también a envíos correctos. Las ventanas empiezan con la primera solicitud. Un rechazo no prolonga la ventana agotada. El acceso externo mediante el flujo OIDC se gestiona en el proveedor.

La consulta pública mantiene además un máximo de 30 envíos por sesión, tipo de documento e indicativo especial cada minuto. El límite de QSL cubre PDF y ambas imágenes. Una solicitud que llega a la cuota de descarga consume un intento incluso si el documento no llega a generarse.

- **HTTP 429** indica que se ha agotado una cuota. La cabecera `Retry-After` indica el tiempo restante en segundos para ese límite.
- **HTTP 503** con `Retry-After: 3` indica que la cola está llena o se agotó la espera. Se puede reintentar sin que se haya registrado una descarga.

Con las cuatro plazas ocupadas, las siguientes solicitudes esperan por orden de llegada. La descarga comienza automáticamente en la misma petición. Cada espera mantiene un hilo y una conexión a la base de datos. Reserva conexiones para el resto de la web y configura el tiempo de espera del proxy por encima de la espera más el tiempo de generación. La cola solo guarda un número y una caducidad. Las peticiones interrumpidas por un reinicio deben repetirse.

Los procesos web deben compartir la misma configuración y base PostgreSQL. Las plazas usan bloqueos de sesión con conexión directa, incompatibles con un intermediario que cambie de conexión entre transacciones. En SQLite el límite de generaciones es local a cada proceso. Las vistas previas privadas de los gestores quedan fuera de esta cuota.

### Sesiones y registro de seguridad

En el panel de administración, **Operadores → Cerrar sesiones** revoca todas las sesiones anteriores de esa cuenta en QuendAward. Se comprueba en la siguiente petición. No cierra Authentik, no cancela reservas ni impide volver a entrar. Para impedir el acceso, desactiva la cuenta en el proveedor y comprueba la entrega de la baja. Las asignaciones de gestor y coordinador se conservan.

**Seguridad** muestra las últimas operaciones de escritura SCIM aceptadas, los accesos, los cambios de rol y los cierres administrativos. La fecha SCIM corresponde al último POST, PUT o DELETE correcto. No garantiza que toda la sincronización esté al día. El historial empieza al aplicar la migración 0035 y no se purga automáticamente. Limita el acceso a la base de datos y a sus copias.

| Variable opcional en .env | Segundos por defecto |
| --- | ---: |
| SESSION_IDLE_SECONDS | 3600 |
| SESSION_MAX_SECONDS | 28800 |

Ambos valores admiten enteros de 1 a 100000. Se aplica el primer límite alcanzado. La actividad se mide por peticiones a la aplicación. La actualización automática de actividad, chat, notificaciones e importaciones no reinicia la espera. Leer una pantalla sin interactuar tampoco la reinicia. El despliegue inicial exige volver a iniciar sesión porque las sesiones antiguas carecen de fecha de inicio verificable.
