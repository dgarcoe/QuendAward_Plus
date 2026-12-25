# QuendAward Plus · Guía de instalación y operación

[Volver al README](../README.md) · [Authentik y SCIM](authentik.md) · [DX Cluster](dx-cluster.md)

Los comandos se ejecutan desde la raíz del repositorio. Usa las instrucciones de importación únicamente para una copia de la versión Streamlit. Para actualizar Plus, aplica las migraciones de Django.

## Despliegue con deploy.sh

El libro admite archivos ADIF de hasta 20 MB (20 × 1024 × 1024 bytes). En el bloque de Nginx que sirve QuendAward, configura `client_max_body_size 21m;` para incluir el formulario. Si actualizas un proxy externo, cambia también su configuración y recarga Nginx tras verificarla con `nginx -t`. Un límite inferior puede provocar un error HTTP 413 antes de que Django reciba el archivo.

Usa Bash, Git y Docker Compose v2 con soporte para --wait y varios --env-file. El script se ejecuta desde la raíz del proyecto y conserva el proyecto Compose. Authentik se administra por separado. Los comandos manuales del resto de la guía son una alternativa.

Ajusta estas opciones en el fichero .env principal. Usa valores literales, sin referencias a otras variables.

- DEPLOY_PROXY=1 incorpora compose.proxy.yaml para la red externa ea1rfi-network. Actívalo antes de actualizar si ya usas esa red.
- DEPLOY_NGINX_CONTAINER=nginx valida y recarga ese contenedor al terminar start o update. Déjalo vacío si gestionas Nginx por separado.
- DEPLOY_LDAP=1 incorpora compose.ldap.yaml y deploy/.env. También se activa automáticamente si LDAP_ISSUER tiene valor. Sigue la [guía LDAP](ldap.md) para el certificado y el token.
- DEPLOY_TELEGRAM=1 activa el perfil del bot. Configura TELEGRAM_BOT_TOKEN y TELEGRAM_BOT_USERNAME. Antes de desactivar un servicio opcional, detenlo con `./deploy.sh compose stop telegram-bot` o `./deploy.sh compose stop ldap` según corresponda.

| Comando | Acción |
| --- | --- |
| `./deploy.sh start` | Valida Compose, construye las imágenes de la aplicación, espera a PostgreSQL, migra y levanta los servicios habilitados. |
| `./deploy.sh update` | Ejecuta git pull --ff-only sobre la rama actual y luego start con el script actualizado. Haz una copia antes. |
| `./deploy.sh stop` | Detiene los servicios sin borrar volúmenes. |
| `./deploy.sh restart` | Reinicia los contenedores existentes. Para aplicar cambios del .env usa start. |
| `./deploy.sh status` | Lista también los contenedores detenidos. |
| `./deploy.sh logs web` | Sigue los registros desde las últimas 100 líneas. Omite web para ver todos. |
| `./deploy.sh backup` | Guarda solo PostgreSQL de Plus en ~/quendaward-backups con permisos 600. Requiere db en marcha. |
| `./deploy.sh compose ps` | Pasa cualquier comando a Compose con la configuración seleccionada. |

Guarda las copias fuera del servidor y conserva los secretos y certificados por separado. Prueba un archivo de confianza con `sh deploy/restore-rehearsal.sh RUTA.dump`. Si falla una migración, el script se detiene sin revertir el código ni las migraciones anteriores.

## Arranque local

Python 3.12. En Linux/macOS:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

En PowerShell, usa `.venv\Scripts\Activate.ps1` y `$env:DJANGO_DEBUG="1"`. Abre http://127.0.0.1:8000/admin/ para la administración técnica; usa http://127.0.0.1:8000/control/ para gestionar operadores, contraseñas y bloqueos desde las pestañas de QuendAward. No se incluyen credenciales predeterminadas. `.env` se carga por Docker Compose, no automáticamente por `manage.py`.

## Roles y bajas

- Operador: reserva en diplomas abiertos o en aquellos en los que sea miembro.
- Gestor de diploma: accede a ese diploma y edita sus datos, imagen, enlace QRZ, bandas/modos y miembros desde la pestaña de gestión. **No puede liberar reservas ajenas**. Solo un coordinador global puede asignar gestores.
- Coordinador global (`is_coordinator`): acceso operativo a todos los diplomas; no concede acceso al panel Django.
- Administrador técnico: superusuario Django; crea cuentas y configura diplomas y permisos.

La acción administrativa «Dar de baja y liberar reservas activas» desactiva cuentas sin borrarlas. Desmarcar `is_active` desde el formulario también libera las reservas. La baja se comprueba en la próxima petición, no borra instantáneamente una página que ya esté abierta. Las cuentas no pueden eliminarse desde el administrador. No cambies contraseñas ni datos editando directamente la base de datos.

La selección de banda/modo conserva la política operativa del origen y no constituye una validación normativa de frecuencias, potencia o autorización de emisión. Las reservas se coordinan por diploma, banda y modo, como en el origen.

## Importación de una copia de QuendAward

Esta fase **no es una migración completa**. Haz copia consistente con SQLite Backup API o deteniendo previamente las escrituras; no copies únicamente un fichero `.db` abierto si utiliza WAL.

Usa una base de destino vacía, incluso sin superusuario, y ejecuta primero `migrate`:

```sh
python manage.py import_legacy /ruta/copia-quendaward.db
python manage.py import_legacy /ruta/copia-quendaward.db --apply
python manage.py createsuperuser
```

Sin `--apply` se valida la importación en una transacción que se revierte. El origen se abre en modo de solo lectura. Una referencia inválida, fecha inválida, colisión de indicativos o historial abierto inconsistente cancela toda la importación. Se rechazan destinos con datos para evitar sobrescrituras y duplicados: no es una sincronización incremental ni una herramienta para importar concurrentemente mientras otros usuarios trabajan.

Se conservan los indicativos, nombres, roles operativos, fechas de los diplomas, listas, reservas y tiempos de historial. Los administradores antiguos pasan a coordinadores globales, **no** a superusuarios Django. Las contraseñas importadas quedan inutilizables: el administrador debe asignarlas desde el Panel de administración hasta que se implemente OIDC. No se envían invitaciones ni emails todavía. Se conserva `legacy_id` para diplomas y `legacy_history_id` para el historial. No se conservan las fechas de alta de operadores/listas ni `added_by`; la identidad del liberador histórico no existe en el origen.

**No se importan aún** QSO, chat, configuración, vínculos de Telegram o DX Cluster. Conserva íntegra la copia original y no sustituyas producción con esta primera fase. Si falla la importación, restaura/recrea únicamente el destino de pruebas; nunca modifiques el origen para ejecutar el comando. Al completar toda la migración habrá que detener escrituras y validar conteos antes del cambio de servicio.

## Docker y PostgreSQL

```sh
cp .env.example .env
# Configura secretos aleatorios, dominio HTTPS y orígenes CSRF en .env.
docker compose build
docker compose up -d db
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose up -d web chat-broker qso-worker
```

Si vas a importar, hazlo antes de crear el superusuario y monta la copia de origen como volumen de solo lectura. No montes la base de producción.

El puerto web queda ligado a `127.0.0.1:8001`; coloca delante tu Nginx con HTTPS. No cambia la red ni los contenedores del QuendAward existente. Si Nginx está en Docker, configura expresamente una red compartida antes de conectarlo. `TRUST_PROXY=1` solo debe usarse cuando el proxy sobrescriba `X-Forwarded-Proto` y no se permita acceso directo no confiable al backend. Configura límites de intentos en el proxy para `/accounts/login/` y `/admin/login/` antes de exponerlo. El limitador de login del sistema antiguo no está migrado aún.

No se ejecutan migraciones automáticamente al arrancar: deben ser una operación explícita. Los archivos estáticos se sirven con WhiteNoise. Mantén copias de PostgreSQL y prueba restauraciones.

## Validación

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

La prueba de dos reservas simultáneas requiere PostgreSQL y se omite con SQLite. GitHub Actions ejecuta la suite con PostgreSQL. Las pruebas cubren permisos, CSRF, bajas, creación administrativa, historial, importación de solo lectura y rollback.

## Montaje en https://ea1rfi.es/quendaward/

Configura `DJANGO_URL_PREFIX=/quendaward`, `DJANGO_ALLOWED_HOSTS=ea1rfi.es,www.ea1rfi.es`,
`DJANGO_CSRF_TRUSTED_ORIGINS=https://ea1rfi.es,https://www.ea1rfi.es` y `TRUST_PROXY=1`.
El origen CSRF no lleva la ruta. Mantén `DJANGO_DEBUG=0` y tus secretos existentes.

Para un Nginx Docker conectado a `ea1rfi-network`, utiliza **ambos** archivos en todos los comandos:

```sh
docker compose -f compose.yaml -f compose.proxy.yaml up -d --build web chat-broker qso-worker
```

La base de datos queda en la red privada del proyecto. Solo `web` se conecta además a la red del proxy,
con el alias exclusivo `quendaward-plus`. El contenedor Nginx debe pertenecer también a esa red.
Sustituye únicamente el location antiguo de QuendAward por `deploy/nginx-location.conf`, valida y recarga Nginx.
Arranca el nuevo backend antes de recargar Nginx para que pueda resolver su nombre.
La barra final de `proxy_pass` es obligatoria: Nginx elimina el prefijo y Django lo añade a los enlaces
mediante `FORCE_SCRIPT_NAME`. WhiteNoise sirve los estáticos usando el PATH_INFO sin prefijo.
Las cookies tienen nombres propios y su ruta queda limitada a `/quendaward/`.
El administrador estará en `/quendaward/admin/`. La aplicación principal de `/` sigue intacta.
Cambiar ese location dirige QuendAward a Plus, que aún no tiene todas las funciones del original;
puedes revertir restaurando el location previo y recargando Nginx.

## Interfaz de coordinación

El menú lateral se recoge en pantallas pequeñas. En **Actividad**, usa el selector de indicativo para cambiar de evento. Al volver al panel, se recupera el último indicativo seleccionado durante la sesión si sigue disponible. Si no lo está, se busca el primero disponible.

La tabla de 15 bandas y 6 modos muestra qué combinaciones están libres, ocupadas o deshabilitadas. Pulsa una celda libre y confirma la reserva. Tu posición aparece en rojo y el cronómetro indica el tiempo transcurrido. Puedes liberar tu reserva desde la tabla o desde la barra superior de la matriz. Solo un administrador global puede liberar la de otra persona.

La sección Estadísticas muestra activaciones **finalizadas**, tiempo total, duración media,
tiempo por operador e historial reciente. No incluye el tiempo de reservas todavía abiertas.
La sección de gestión permite crear/editar indicativos, fechas, miembros, gestores y las bandas/modos permitidos según permisos. Una selección vacía significa todos; además se aplica la compatibilidad operativa de banda/modo del proyecto. Las casillas no permitidas aparecen deshabilitadas y el servidor vuelve a validar la combinación al reservar.

Las bandas y modos se eligen con casillas, también en móvil. Cambiar esa selección no finaliza reservas abiertas: siguen visibles hasta que las libere su propietario o un administrador. No se admiten nuevas reservas en las combinaciones deshabilitadas.

Cada indicativo admite un enlace HTTP(S) de QRZ y una imagen JPG, PNG o GIF (hasta 5 MB y 20 megapíxeles). La imagen se puede añadir, sustituir o quitar desde Gestión y aparece en la información del indicativo. Se valida el contenido real del archivo; su consulta exige sesión y acceso al indicativo. Se almacena en una tabla separada de PostgreSQL, incluida en sus copias de seguridad y sin cargar los binarios en la matriz que se actualiza cada segundo. No necesita volúmenes ni reglas de Nginx adicionales.

La migración `0006` añade el enlace QRZ y las imágenes. Aplica la secuencia de actualización con `manage.py migrate` antes de levantar la nueva versión. El importador para destino vacío también conserva `qrz_link` e `image_data` cuando existen en el origen; valida las imágenes y detecta su tipo real, sin modificar la copia fuente. Una imagen corrupta o un QRZ inválido cancela la importación completa con error, sin descartar datos silenciosamente.

La revisión de equivalencia y sus diferencias intencionadas están documentadas en [docs/revision-fases-1-2.md](revision-fases-1-2.md).

## Administración integrada, confirmaciones y actualización automática

La opción **Panel de administración** abre `/control/`, dentro de la misma interfaz, con subpestañas
Operadores, Bloqueos activos e Indicativos especiales. Los coordinadores y superusuarios pueden crear
operadores, cambiar contraseñas y desactivar cuentas sin borrarlas. No se pueden conceder permisos
Django (`is_staff`/`is_superuser`) desde esta pantalla. Los coordinadores no pueden editar cuentas técnicas,
y nadie puede desactivarse o quitarse su propio rol desde este panel. `/admin/` se conserva como herramienta
técnica independiente, pero ya no es el destino de la pestaña principal.

Reservar y desbloquear requieren una confirmación con los datos de la operación. Con JavaScript aparece
un diálogo; sin JavaScript el servidor muestra una página de confirmación antes de modificar datos.
El servidor vuelve a validar permisos y disponibilidad al confirmar, por lo que un hueco reservado por
otra persona mientras estaba abierto el diálogo no puede sobrescribirse.

La matriz reutiliza la revisión recibida al abrir la página y consulta `/awards/<id>/state/` aproximadamente cada segundo mientras la pestaña
está visible. La respuesta incluye HTML solo si cambian la ocupación, el estado del diploma o los permisos.
Se conserva el desplazamiento horizontal y se pospone sustituir la matriz mientras hay una confirmación
abierta. La actualización es de baja latencia mediante sondeo HTTP, no WebSockets: la demora normal es
aproximadamente un segundo más el tiempo de respuesta del servidor. No requiere cambiar Nginx.
Cada petición vuelve a comprobar la sesión y el acceso al diploma, con caché desactivada. Si falla la red,
se avisa, se deshabilitan temporalmente los botones de la matriz y se reintenta con espera creciente.
El historial y la página de estadísticas se consultan al abrirlos; no forman parte del fragmento en vivo.

### Una reserva por operador e indicativo especial

Como en `QuendAward/features/blocks.py`, confirmar una nueva banda/modo libera la reserva anterior del operador **en ese mismo indicativo**, conservando su historial. Si el destino está ocupado, la reserva anterior se mantiene. El cambio es atómico y una restricción de base de datos impide duplicados incluso con peticiones simultáneas.

La migración 0003 corrige duplicados de versiones anteriores: mantiene la reserva más reciente de cada operador/indicativo y cierra las demás en el momento de la actualización, sin borrar historial ni atribuir la liberación a una persona.

En móvil, la matriz muestra las seis columnas de modos dentro del ancho de pantalla, con indicativos largos repartidos en varias líneas.

Para actualizar desde una versión anterior, aplica la migración con el servicio web parado para evitar reservas durante la reparación:

```bash
git pull --ff-only
docker compose -f compose.yaml -f compose.proxy.yaml build web qso-worker
docker compose -f compose.yaml -f compose.proxy.yaml stop web qso-worker
docker compose -f compose.yaml -f compose.proxy.yaml run --rm web python manage.py migrate
docker compose -f compose.yaml -f compose.proxy.yaml up -d web chat-broker qso-worker
```


## Anuncios, notificaciones y configuración

Los anuncios son globales, como en el original. En **Panel de administración → Anuncios**, los coordinadores y superusuarios pueden publicar (título de hasta 200 caracteres y contenido de hasta 2000), activar, desactivar y eliminar con confirmación. Un gestor de un indicativo no tiene permisos de publicación global. Los operadores solo ven anuncios activos y pueden marcar uno o todos como leídos. Abrir la página no los marca automáticamente. Desactivar y reactivar conserva las lecturas; eliminar borra también sus registros de lectura.

La campana muestra los anuncios pendientes y consulta su contador cada 10 segundos mientras la página está visible. Abre Anuncios para ver el contenido actualizado; el listado no se reemplaza mientras lo lees. No se envían correos ni mensajes de Telegram. El contenido se muestra como texto con saltos de línea, sin ejecutar HTML.

**Configuración** permite cambiar la contraseña introduciendo la actual. Se mantiene la sesión desde la que se cambia y se invalidan las demás en su siguiente petición. Las altas/bajas siguen siendo exclusivamente administrativas.

La migración `0004` crea las tablas de anuncios y lecturas: aplica `manage.py migrate` antes de arrancar la nueva versión, siguiendo la secuencia de actualización anterior. El importador de una base vacía ahora conserva los anuncios, su autor, fechas, estado y lecturas de cada operador, si ambas tablas existen en el origen. Sigue siendo una importación única, no una sincronización de una instalación Plus en uso.

## Estadísticas ampliadas

Las cinco subpestañas muestran actividad por fecha, tiempo por operador, barras por banda y anillo de distribución por modo, activaciones por hora UTC y las últimas 20 activaciones. Solo se computan reservas finalizadas del indicativo seleccionado. Cada activación se asigna a su **fecha y hora de inicio en UTC**, incluso si cruza medianoche, igual que el original. Los totales son tiempos acumulados de operadores, por lo que pueden solaparse en el reloj. Los gráficos no requieren servicios externos.


Las gráficas siguen el estilo del QuendAward original: actividad diaria con barras azules de horas y línea amarilla de activaciones (dos ejes), barras horizontales amarillas por operador, barras azules por banda, anillo por modo y barras verticales por hora UTC. Los tiempos se presentan como horas y minutos; los porcentajes del anillo se calculan con la duración, no con el número de activaciones. En móvil, banda y modo se apilan y las etiquetas se adaptan al ancho. Cada gráfico ofrece detalles al pasar el ratón, tocar o enfocar con el teclado y una tabla desplegable de datos. El SVG se genera localmente, sin CDN ni librerías externas. Esta mejora visual no necesita migraciones nuevas.

## Libro de QSOs

Selecciona el indicativo especial y abre el libro para importar ficheros ADIF. Mantén activo `qso-worker` para procesar las importaciones en segundo plano. Si una importación queda pendiente, revisa `docker compose logs --tail=100 qso-worker`. El importador de la base antigua y la subida de ADIF son operaciones diferentes.

### Duplicados de actividad

En Gestión de indicativos especiales el gestor o coordinador elige una regla para cada actividad. Por defecto todos los contactos importados cuentan. Se puede contabilizar un QSO por indicativo contactado en toda la actividad o por día UTC, por banda y modo en toda la actividad o por día UTC, o por banda al día sin distinguir modo.

El primero por fecha y hora UTC cuenta, con desempate por el menor ID. Se compara todo el libro del indicativo especial antes de aplicar permisos de lectura o filtros. El estado se recalcula al consultar, incluso tras importar un contacto anterior, cambiar de regla o deshacer una importación. Los contadores se refieren a los resultados visibles. El filtro Estado afecta al listado, las gráficas y la exportación ADIF. Por defecto se muestran y exportan todos los QSOs.

Se mantiene el control de importación por actividad, operador, indicativo contactado, fecha, hora, banda y modo. Una coincidencia de esos campos se omite incluso si cambian frecuencia o reportes. Los duplicados de actividad se conservan.

## Chat por indicativo

Compose inicia `chat-broker` (Eclipse Mosquitto 2) en una red interna compartida con
`web`. El broker usa el puerto 1883 dentro de esa red. Puede convivir con el
Mosquitto del QuendAward original. Los mensajes y las lecturas se guardan en la
base de datos. MQTT distribuye avisos de cambio a Django, que avisa al navegador
por SSE a través del mismo dominio y prefijo que el libro de QSOs. Con la conexión abierta, el navegador también comprueba el estado cada 30 segundos. Al ocultar la pestaña cierra el flujo y al volver sincroniza los mensajes pendientes.

Tras actualizar, reconstruye las imágenes, ejecuta `python manage.py migrate`
con la imagen web nueva y levanta los servicios con Compose. La pestaña Chat agrupa General, Administración y los indicativos activos accesibles.
El contador de la pestaña suma los mensajes pendientes de esas salas.
Cuando se interrumpe la conexión, el cliente recupera mensajes por su último
identificador. Si el broker está temporalmente caído, el cliente consulta el
historial cada diez segundos mientras la página está visible.

Para desarrollo local con MQTT, configura `CHAT_MQTT_HOST` y sirve
`config.asgi:application` con Uvicorn. El Compose ya configura ambas cosas.

## Telegram

Crea un bot con BotFather y configura `TELEGRAM_BOT_TOKEN` y `TELEGRAM_BOT_USERNAME`
en el archivo de entorno. Usa un bot distinto si el servicio Streamlit sigue
consumiendo actualizaciones. El proceso de Plus usa long polling y necesita
salida HTTPS hacia api.telegram.org. Ejecuta una sola instancia de telegram-bot.
Para mantener activo el perfil en los despliegues habituales añade
`COMPOSE_PROFILES=telegram` al .env. Aplica la migración 0017 antes de levantarlo.

En Configuración → Telegram, genera el código y abre el enlace al bot o envía
`/link CODIGO` en privado. El código caduca en diez minutos. Elige un indicativo
y activa los avisos para recibir las reservas y liberaciones efectuadas por
otros operadores. También puedes usar /awards, /setaward INDICATIVO, /status,
/notifications on, /notifications off y /unlink. El historial de avisos pendientes
se conserva en PostgreSQL hasta que el proceso los entregue o descarte.

En el bot, `/blocks` lista las reservas activas del indicativo elegido y
`/myblocks` muestra las tuyas. Usa `/block` para elegir banda y modo con botones,
o escribe por ejemplo `/block 20m SSB`. El bot pide confirmación y te avisa si
se liberará tu posición anterior. `/unblock` ofrece liberar tu reserva actual.
Un administrador puede indicar la posición con `/unblock 20m SSB` para liberar
una reserva ajena. Los botones caducan a los cinco minutos.

## Idioma del operador

El selector de la cabecera permite elegir castellano, galego o inglés antes o
después de iniciar sesión. La elección se guarda en la cuenta del operador.
En Telegram usa `/lang es`, `/lang gl` o `/lang en` para cambiar esa misma
preferencia. Los catálogos de Django están en `locale/`.


## Copias de seguridad de PostgreSQL

Con la imagen web reconstruida y la migración 0020 aplicada, entra como
superusuario en **Panel de administración → Copias de seguridad**. Guarda el
archivo .dump fuera del VPS y compara su suma SHA-256 con la del historial.
La copia contiene tablas y secuencias, imágenes de indicativos, usuarios, hashes
de contraseñas, sesiones y configuración almacenada en PostgreSQL. Custodia por
separado el .env y la configuración externa de Nginx y Docker.

Para ensayar la recuperación, desde el host Docker ejecuta:

    sh deploy/restore-rehearsal.sh /ruta/quendaward.dump

Usa un archivo de confianza generado con 0020 o posterior. El script crea un
PostgreSQL 17 temporal sin red ni puertos públicos, restaura en una transacción,
muestra los recuentos de operadores, indicativos, contactos e imágenes y deja
en el directorio actual un recibo privado con el usuario local, hora y SHA-256.
Al salir elimina el contenedor temporal y su volumen. Compara los recuentos con
los esperados para la fecha de la copia.
