# Acceso compartido con Authentik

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
