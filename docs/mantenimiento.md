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
