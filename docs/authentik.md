# Acceso compartido con Authentik

Para mantener el formulario de cada web, sigue [LDAP y SCIM](ldap.md) tras desplegar Authentik. Las instrucciones OIDC siguientes son una alternativa y usan otro identificador.

## Desplegar el servidor de identidad

**Si ya tienes Authentik instalado**, comprueba el nombre del proyecto con
`docker compose ls` antes de iniciar los servicios. Si es distinto de
`quendaward-authentik`, usa `-p NOMBRE_ANTERIOR` después de `docker compose`
en todos los comandos de Authentik para conservar los contenedores y volúmenes
del proyecto anterior. Sin esa opción, Compose podría iniciar una segunda
instancia con una base vacía. Actualiza el destino de Nginx a
`quendaward-authentik:9000` al recrear el servidor y recarga el proxy.
Para cambiar también los nombres de los contenedores existentes, prepara antes
una copia y la migración de ambos volúmenes.

Para un dominio dedicado, reserva un subdominio, por ejemplo `auth.ea1rkv.com`, y apunta su DNS al VPS.
Desde la raíz del repositorio, copia `deploy/authentik.env.example` a
`deploy/.env` y limita sus permisos a `0600`. Pon en `AUTHENTIK_TAG` la etiqueta
exacta del Compose oficial de Authentik de la versión que vas a instalar.
Genera dos valores distintos con `openssl rand -hex 32` para
`AUTHENTIK_SECRET_KEY` y `AUTHENTIK_PG_PASSWORD`. Conserva ambos al actualizar.

```bash
docker compose --env-file deploy/.env -f compose.authentik.yaml config --quiet
docker compose --env-file deploy/.env -f compose.authentik.yaml up -d
```

El proyecto `quendaward-authentik` guarda su base de datos y archivos en volúmenes
propios. Guarda copias de esos volúmenes y de `deploy/.env` por separado de las
copias de QuendAward. El servidor escucha en la red externa `ea1rfi-network`
para que el Nginx existente pueda alcanzarlo. Ajusta `AUTHENTIK_PROXY_NETWORK`
si tu Nginx utiliza otra red Docker.

Usa [el fragmento de Nginx](../deploy/nginx-authentik.conf) para el virtual host
HTTPS del subdominio, configura allí su certificado y valida con `nginx -t`
antes de recargar. Abre `https://auth.ea1rkv.com/if/flow/initial-setup/` para
establecer la contraseña de `akadmin`. Sustituye el dominio si has elegido otro.
El despliegue está pensado para OIDC y el trabajador funciona sin acceso al
socket de Docker.

### Alternativa bajo una ruta del dominio existente

Para probar en `https://ea1rfi.es/authentik/` con el certificado actual, añade
`AUTHENTIK_WEB__PATH=/authentik/` a `deploy/.env` y repite los comandos de Compose anteriores.
Servidor y worker comparten la ruta. Si se omite, se usa `/`.

En el servidor HTTPS existente con el mapa `$connection_upgrade` añade:

```nginx
location = /authentik { return 301 /authentik/; }
location /authentik/ {
    proxy_pass http://quendaward-authentik:9000;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
}
```

Conserva el prefijo en Nginx dejando el upstream sin barra final. Valida y recarga Nginx.
El primer acceso es `https://ea1rfi.es/authentik/if/flow/initial-setup/`.
Para OIDC comprueba el emisor bajo `https://ea1rfi.es/authentik/application/o/quendaward-plus/`.
La URL de retorno de QuendAward se mantiene.

## Conectar QuendAward Plus

Al configurar OIDC_ISSUER, Authentik pasa a ser el único acceso de operadores.
Se cierran las sesiones locales al volver a la aplicación. Conserva una cuenta
técnica local para /admin/ y úsala en otro navegador. Verifica antes el acceso
técnico y prepara el vínculo de un operador o la sincronización SCIM.
Con SCIM, crea las cuentas nuevas solo en Authentik. La ficha local conserva
permisos e historial. Sin SCIM se requiere un vínculo previo.


En Authentik, crea una aplicación con slug `quendaward-plus` y un proveedor OAuth2/OIDC confidencial. Usa el flujo Authorization Code con una clave de firma, el emisor por proveedor y la URL de retorno estricta `https://ea1rfi.es/quendaward/accounts/oidc/callback/`. Asigna acceso al grupo de operadores. Configura los siguientes valores en el entorno de QuendAward Plus.

```dotenv
OIDC_ISSUER=https://auth.ea1rkv.com/application/o/quendaward-plus/
OIDC_CALLBACK=https://ea1rfi.es/quendaward/accounts/oidc/callback/
OIDC_CLIENT_ID=identificador-del-proveedor
OIDC_CLIENT_SECRET=secreto-del-proveedor
```

El dominio de Authentik es un ejemplo. Usa el emisor exacto del documento de descubrimiento, incluida la barra final si figura allí. Reconstruye y reinicia el servicio web. En el admin técnico de Django, un superusuario crea cada vínculo en **External identities**, asociando el operador existente al emisor y al `sub` exactos emitidos para esa persona y ese proveedor. Usa una fuente administrativa de confianza para verificar el `sub`. Los roles y permisos se gestionan localmente.

Prueba el acceso con un operador vinculado y con una cuenta sin vínculo. Al dar de baja a alguien, desactiva su cuenta en Authentik y su operador local. Eliminar el vínculo también invalida su sesión OIDC en la siguiente petición web. Una sesión previamente emitida no recibe una revocación inmediata desde Authentik y caduca como máximo al vencer su ID token. Cerrar sesión en Plus cierra la sesión local. Mantén una cuenta técnica local de emergencia.

## Añadir Wagtail

1. Crea una segunda aplicación en el mismo Authentik, con su propio proveedor confidencial y grupo de acceso. Conserva el emisor por proveedor.
2. Integra un cliente OIDC en el proyecto Django/Wagtail. Registra como retorno estricto su ruta real en `https://ea1rkv.com/` y coloca las credenciales de este segundo cliente únicamente en su despliegue.
3. Vincula las cuentas existentes de la web con el par `iss` y `sub` emitido para el proveedor de Wagtail. Reutiliza las personas de Authentik y conserva en Django los permisos editoriales y el acceso de socios.
4. Comprueba con la misma cuenta que puedes entrar en ambos servicios aprovechando la sesión del navegador en Authentik. Prueba también una cuenta sin permiso y una baja. Para impedir el acceso mediante sesiones locales ya abiertas, desactiva las cuentas locales correspondientes o integra revocación de sesiones en ambos servicios.

## Altas y bajas desde Authentik (opcional, migración 0021)

OIDC sigue gestionando el acceso. El proveedor adicional SCIM gestiona el ciclo de vida de los operadores. La ruta está desactivada sin OIDC o sin un SCIM_TOKEN de al menos 32 caracteres. No compartas este secreto con Wagtail ni lo reutilices como secreto OIDC.

1. Haz una copia. Mantén un superusuario técnico local de emergencia sin vínculo. Genera un token con `openssl rand -hex 32` y guarda el resultado como SCIM_TOKEN en el .env de Plus. Aplica la migración antes de iniciar la nueva versión. Con el proxy externo, desde el directorio del proyecto:

   ```sh
   export COMPOSE_FILE=compose.yaml:compose.proxy.yaml
   docker compose build web qso-worker
   docker compose run --rm web python manage.py migrate
   docker compose up -d web qso-worker
   # Si utilizas Telegram
   docker compose --profile telegram up -d --build telegram-bot
   ```

2. En la aplicación de Authentik restringe el acceso al grupo de operadores **antes** de conectar SCIM. Sin restricciones podrían sincronizarse todos los usuarios. Excluye cuentas de servicio y desactiva la sincronización de grupos. Mantén las altas, cambios de indicativo y pertenencia al grupo bajo control administrativo.
3. Usa el UUID de usuario como modo de sujeto OIDC. Verifica con una cuenta de prueba que el sub coincide literalmente con el UUID con guiones en minúsculas. Cambiar el modo en un proveedor existente exige revisar previamente los vínculos. Crea un mapeo de usuario del proveedor SCIM que envíe estos campos:

   ```python
   return {
       "externalId": str(request.user.uuid),
       "userName": request.user.username,
       "displayName": request.user.name,
       "active": request.user.is_active,
   }
   ```

4. Añade el proveedor SCIM como backchannel de la aplicación de Plus. URL base `https://ea1rfi.es/quendaward/scim/v2`, autenticación por token estático con el valor de SCIM_TOKEN sin prefijo. Conserva la cabecera Authorization en Nginx. Comprueba los eventos y tareas del worker. La implementación admite Users con GET, POST, PUT y DELETE. No implementa Groups ni PATCH.
5. Con un operador de prueba comprueba alta, acceso, reserva, baja, rechazo del acceso y reactivación. Verifica también la retirada del grupo. La baja se aplica cuando llega el PUT con active=false o el DELETE. Si falla la entrega, utiliza el admin técnico para desactivar al operador y revisa la sincronización antes de reanudarla.

### Cuentas existentes

Si el indicativo ya existe, se rechaza el alta con 409. Un superusuario debe verificar al titular y registrar una única External identity con el emisor exacto y el UUID del titular como subject. Al repetir el alta con el mismo indicativo, se conserva el operador, **se inutiliza su contraseña local** y Authentik pasa a decidir su estado activo. Revisa antes las cuentas inactivas y sus permisos históricos. No se adoptan cuentas técnicas ni coordinadores locales. Para gestionar un coordinador nuevo, asigna el rol en Plus tras el alta. No conviertas una cuenta gestionada en personal técnico.

La baja conserva los permisos locales, los contactos y el vínculo para futuras reactivaciones. Cierra reservas y revoca sesiones Django en la siguiente petición. Los cambios de indicativo requieren revisión manual. El nombre se importa al crear la cuenta. Los permisos, perfiles y asignaciones a indicativos especiales siguen en Plus. Retirar el token detiene la sincronización, pero no restaura contraseñas ni modifica los estados guardados.

### Acceso directo al formulario

Con OIDC activo, Plus redirige directamente al proveedor. Para mostrar indicativo y contraseña juntos, usa un flujo de autenticación propio del proveedor con la etapa de contraseña integrada en la de identificación. Evita repetir esa etapa y conserva los controles MFA. Usa el indicativo como nombre de usuario. Al cerrar sesión localmente o fallar el vínculo, Plus espera una acción explícita antes de volver al proveedor.
