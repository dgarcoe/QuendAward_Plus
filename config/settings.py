import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("DJANGO_DEBUG", "0") == "1"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY or DJANGO_DEBUG=1 for local development")
    SECRET_KEY = "local-development-only-not-for-deployment"
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = [x for x in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if x]
INSTALLED_APPS = ["django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
                  "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles", "coordination"]
MIDDLEWARE = ["config.middleware.PublicPathMiddleware", "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
              "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
              "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
              "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware"]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "templates"],
              "APP_DIRS": True, "OPTIONS": {"context_processors": ["django.template.context_processors.request",
              "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages", "coordination.announcements.notification_context", "coordination.languages.client_catalog"]}}]
WSGI_APPLICATION = "config.wsgi.application"
DX_CLUSTER_PASSWORD = os.getenv('DX_CLUSTER_PASSWORD', '')
if any(ord(c) < 32 or ord(c) > 126 for c in DX_CLUSTER_PASSWORD):
    raise ImproperlyConfigured('DX_CLUSTER_PASSWORD must contain printable ASCII characters only')
if os.getenv("POSTGRES_HOST"):
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "HOST": os.environ["POSTGRES_HOST"],
        "NAME": os.getenv("POSTGRES_DB", "quendaward"), "USER": os.getenv("POSTGRES_USER", "quendaward"),
        "PASSWORD": os.environ["POSTGRES_PASSWORD"], "PORT": os.getenv("POSTGRES_PORT", "5432")}}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
AUTH_USER_MODEL = "coordination.Operator"
AUTH_PASSWORD_VALIDATORS = [{"NAME": "django.contrib.auth.password_validation." + x} for x in
    ["UserAttributeSimilarityValidator", "MinimumLengthValidator", "CommonPasswordValidator", "NumericPasswordValidator"]]
LANGUAGE_CODE = "es"
OIDC_ISSUER = os.getenv('OIDC_ISSUER', '')
OIDC_CLIENT_ID = os.getenv('OIDC_CLIENT_ID', '')
OIDC_CLIENT_SECRET = os.getenv('OIDC_CLIENT_SECRET', '')
OIDC_CALLBACK = os.getenv('OIDC_CALLBACK', '')
if OIDC_ISSUER:
    if not (OIDC_ISSUER.startswith('https://') and OIDC_CALLBACK.startswith('https://')
            and OIDC_CLIENT_ID and OIDC_CLIENT_SECRET):
        raise ImproperlyConfigured('Configure the HTTPS Authentik issuer and callback and both client credentials.')
    MIDDLEWARE.insert(MIDDLEWARE.index('django.contrib.auth.middleware.AuthenticationMiddleware') + 1,
                      'coordination.oidc.IdentityMiddleware')
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
URL_PREFIX = os.getenv("DJANGO_URL_PREFIX", "").rstrip("/")
if URL_PREFIX and (not URL_PREFIX.startswith("/") or "//" in URL_PREFIX or any(c in URL_PREFIX for c in "?#")):
    raise ImproperlyConfigured("DJANGO_URL_PREFIX must be a URL path such as /quendaward")
FORCE_SCRIPT_NAME = URL_PREFIX or None
STATIC_URL = f"{URL_PREFIX}/static/"
# Nginx strips the public mount prefix before passing PATH_INFO to WSGI.
WHITENOISE_STATIC_PREFIX = "/static/"
SESSION_COOKIE_NAME = "quendaward_sessionid"
CSRF_COOKIE_NAME = "quendaward_csrftoken"
SESSION_COOKIE_PATH = f"{URL_PREFIX}/"
CSRF_COOKIE_PATH = f"{URL_PREFIX}/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
# Only enable behind a trusted proxy that overwrites this header.
if os.getenv("TRUST_PROXY", "0") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
TELEGRAM_BOT_USERNAME = os.getenv('TELEGRAM_BOT_USERNAME', '').strip().lstrip('@')

LANGUAGES = [('es', 'Castellano'), ('gl', 'Galego'), ('en', 'English')]
LOCALE_PATHS = [BASE_DIR / 'locale']
MIDDLEWARE.insert(MIDDLEWARE.index('django.contrib.auth.middleware.AuthenticationMiddleware') + 1,
                  'coordination.languages.OperatorLanguageMiddleware')
SCIM_TOKEN = os.getenv('SCIM_TOKEN', '').strip()

# LDAPS and OIDC are mutually exclusive operator login methods.
LDAP_ISSUER = os.getenv('LDAP_ISSUER', '').strip()
LDAP_HOST = os.getenv('LDAP_HOST', 'quendaward-ldap.internal')
LDAP_BASE_DN = os.getenv('LDAP_BASE_DN', 'dc=quendaward,dc=internal')
LDAP_CA = os.getenv('LDAP_CA', '/etc/quendaward/ldap-ca.pem')
if LDAP_ISSUER:
    if OIDC_ISSUER or not LDAP_ISSUER.startswith('https://') or len(SCIM_TOKEN) < 32:
        raise ImproperlyConfigured('LDAP requires HTTPS LDAP_ISSUER, SCIM_TOKEN and empty OIDC_ISSUER.')
    AUTHENTICATION_BACKENDS = [
        'coordination.directory.DirectoryBackend',
        'coordination.directory.TechnicalBackend',
    ]
    MIDDLEWARE.append('coordination.directory.TechnicalSessionMiddleware')


def positive_limit(name, default):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ImproperlyConfigured(f'{name} must be a positive integer') from exc
    if not 1 <= value <= 100000:
        raise ImproperlyConfigured(f'{name} must be between 1 and 100000')
    return value


LOGIN_IP_LIMIT = positive_limit('LOGIN_IP_LIMIT', 30)
LOGIN_ACCOUNT_LIMIT = positive_limit('LOGIN_ACCOUNT_LIMIT', 15)
LOGIN_PAIR_LIMIT = positive_limit('LOGIN_PAIR_LIMIT', 5)
PUBLIC_QUERY_LIMIT = positive_limit('PUBLIC_QUERY_LIMIT', 30)
PUBLIC_DOWNLOAD_LIMIT = positive_limit('PUBLIC_DOWNLOAD_LIMIT', 10)
PUBLIC_RENDER_SLOTS = positive_limit('PUBLIC_RENDER_SLOTS', 4)
if PUBLIC_RENDER_SLOTS > 32:
    raise ImproperlyConfigured('PUBLIC_RENDER_SLOTS must not exceed 32')
TRUST_REAL_IP = os.getenv('TRUST_PROXY', '0') == '1'
MIDDLEWARE.append('coordination.request_limits.RequestLimits')
PUBLIC_QUEUE_SIZE = positive_limit('PUBLIC_QUEUE_SIZE', 20)
PUBLIC_QUEUE_SECONDS = positive_limit('PUBLIC_QUEUE_SECONDS', 25)
if PUBLIC_QUEUE_SIZE > 50 or PUBLIC_QUEUE_SECONDS > 45:
    raise ImproperlyConfigured('PUBLIC_QUEUE_SIZE must not exceed 50 or PUBLIC_QUEUE_SECONDS 45')

SESSION_IDLE_SECONDS = positive_limit('SESSION_IDLE_SECONDS', 3600)
SESSION_COOKIE_AGE = positive_limit('SESSION_MAX_SECONDS', 28800)
MIDDLEWARE.append('coordination.security.SessionPolicy')


INSTALLED_APPS += ["oauth2_provider"]
OAUTH2_PROVIDER = {
    "SCOPES": {"profile": "Consultar tu nombre de operador", "reservations": "Consultar tus reservas activas",
               "qso_write": "Registrar contactos durante tus reservas",
               "qso_manage": "Consultar tus QSOs y corregir o borrar los enviados por QuendaSync"},
    "PKCE_REQUIRED": True,
    "COMPLIANT_BCP_RFC9700_PKCE_METHOD": True,
    "ACCESS_TOKEN_EXPIRE_SECONDS": 600,
    "ROTATE_REFRESH_TOKEN": True,
    "REFRESH_TOKEN_REUSE_PROTECTION": True,
}
