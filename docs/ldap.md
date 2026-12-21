# Authentik con formulario propio y sesiones independientes

Esta alternativa a OIDC conserva el formulario de QuendAward. Django recibe la contraseña por HTTPS y la verifica mediante LDAPS. Cada web mantiene su sesión. SCIM gestiona las altas y bajas. El acceso técnico local queda limitado a /admin/. Haz una copia y prueba ese acceso antes del cambio. No actives el modo durante una actividad.

## 1. Preparar Authentik

Conserva el grupo quendaward-operadores y la aplicación existente para SCIM. Crea un proveedor LDAP y una aplicación separada para el directorio, con acceso limitado al mismo grupo. Usa como base DN `dc=quendaward,dc=internal`, flujo de autenticación LDAP, Direct bind y Direct search. No concedas búsqueda global. Usa nombres de usuario en mayúsculas iguales al indicativo. Reserva el atributo uid para Authentik, sin atributos personalizados que lo sobrescriban. El formulario solo admite contraseña, no desafíos MFA interactivos.

Selecciona un certificado TLS para `quendaward-ldap.internal` y ese mismo nombre como TLS Server Name. Para la prueba puedes crear un certificado autofirmado en el VPS desde la raíz del proyecto:

```bash
umask 077
mkdir -p "$HOME/qa-ldap-private"
openssl req -x509 -newkey rsa:3072 -nodes -days 365 \
  -subj '/CN=quendaward-ldap.internal' \
  -addext 'subjectAltName=DNS:quendaward-ldap.internal' \
  -keyout "$HOME/qa-ldap-private/ldap.key" -out deploy/ldap-ca.pem
chmod 644 deploy/ldap-ca.pem
```

Importa certificado y clave privada en Authentik, asigna el par al proveedor y programa su renovación antes de caducar. Solo el certificado público se monta en Django. Para un certificado emitido por una CA coloca la CA en deploy/ldap-ca.pem.

En Outposts crea uno LDAP de despliegue manual sin integración Docker, selecciona el proveedor y copia el token del outpost. Añade a deploy/.env, conservando AUTHENTIK_TAG y los secretos anteriores:

```dotenv
LDAP_AUTHENTIK_HOST=https://ea1rfi.es/authentik/
LDAP_OUTPOST_TOKEN=token_del_outpost
```

El outpost debe poder llegar a la API de Authentik, incluido el prefijo público. Desde la raíz de Plus usa esta función en la misma terminal para todos los comandos de este despliegue. Mantén el nombre del proyecto Docker de Plus existente.

```bash
qa_compose() {
  docker compose --env-file .env --env-file deploy/.env \
    -f compose.yaml -f compose.proxy.yaml -f compose.ldap.yaml "$@"
}
qa_compose config --quiet
qa_compose up -d ldap
qa_compose logs --tail=50 ldap
```

Comprueba que se carga el proveedor antes de seguir. El puerto 6636 solo está disponible en la red Docker de web y ldap. No publiques puertos en Nginx. Aplica límites de intentos en Nginx al login y al admin.

## 2. Activar el formulario

En el .env principal deja vacíos OIDC_ISSUER, OIDC_CALLBACK, OIDC_CLIENT_ID y OIDC_CLIENT_SECRET. Configura:

```dotenv
LDAP_ISSUER=https://ea1rfi.es/authentik/
LDAP_HOST=quendaward-ldap.internal
LDAP_BASE_DN=dc=quendaward,dc=internal
SCIM_TOKEN=sustituir_por_el_secreto_de_SCIM
```

LDAP_ISSUER es el identificador estable del directorio. Conserva SCIM_TOKEN si ya existe o genera uno con openssl rand -hex 32. Nunca reutilices el token del outpost.

```bash
qa_compose build web qso-worker
qa_compose run --rm web python manage.py migrate
qa_compose up -d web qso-worker chat-broker ldap
# Solo si usas Telegram
qa_compose --profile telegram up -d --build telegram-bot
docker exec nginx nginx -t && docker exec nginx nginx -s reload
```

## 3. Provisionar EA1TEST antes de iniciar sesión

Configura el proveedor SCIM como backchannel de la aplicación restringida al grupo de operadores. URL https://ea1rfi.es/quendaward/scim/v2 y token estático SCIM_TOKEN. Excluye cuentas de servicio y grupos. Usa este mapeo de usuario en lugar del mapeo UUID de OIDC:

```python
return {
    "externalId": request.user.uid,
    "userName": request.user.username,
    "displayName": request.user.name,
    "active": request.user.is_active,
}
```

El uid de LDAP son 64 dígitos hexadecimales. No mezcles ambos mapeos. Si ya hay vínculos OIDC, pausa la sincronización anterior, verifica cada titular y actualiza su External identity en el admin técnico al LDAP_ISSUER y uid correctos antes de resincronizar con un proveedor SCIM nuevo. No se unen cuentas solo por el indicativo. Revisa los conflictos 409 antes de proseguir.

Comprueba la aparición de EA1TEST en el admin, entra desde una ventana privada, prueba una contraseña incorrecta y retira el usuario del grupo. Tras la baja SCIM, la siguiente petición debe perder acceso. Revisa las tareas SCIM y qa_compose logs web ldap si falla. La configuración de Wagtail es independiente y queda pendiente.

## Cambio de contraseña

En Configuración, los operadores sincronizados pueden cambiar la contraseña compartida. El servidor web debe poder acceder por HTTPS a la URL de LDAP_ISSUER, incluido el prefijo de Authentik. No hace falta un token administrativo. QuendAward usa una sesión temporal con los flujos default-authentication-flow y default-password-change, verifica el UID de SCIM y solicita el cierre con default-invalidation-flow. Los desafíos interactivos adicionales (por ejemplo MFA) requieren completar el cambio directamente en Authentik. Mantén las políticas de autenticación activas.

Prueba con EA1TEST. Abre otra sesión de QuendAward en una ventana privada, cambia la contraseña en la primera, comprueba que la segunda pierde acceso al recargar y entra de nuevo con la contraseña nueva. Si hay un error de comunicación durante el envío, comprueba primero si la nueva ya funciona.
