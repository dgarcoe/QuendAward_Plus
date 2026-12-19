"""Authenticated self lookup against Authentik's private LDAPS outpost."""
import logging
import re
import ssl

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, logout
from django.contrib.auth.backends import ModelBackend
from ldap3 import BASE, NONE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException

from .models import ExternalIdentity, Operator


def verify(name, password, subject):
    if not password or not re.fullmatch(r'[A-Z0-9/.-]{1,50}', name):
        return False
    dn = f'cn={name},ou=users,{settings.LDAP_BASE_DN}'
    try:
        tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=settings.LDAP_CA,
                  sni=settings.LDAP_HOST)
        server = Server(settings.LDAP_HOST, port=6636, use_ssl=True, tls=tls,
                        connect_timeout=5, get_info=NONE)
        conn = Connection(server, user=dn, password=password, auto_referrals=False,
                          receive_timeout=8, read_only=True)
        try:
            if not conn.bind():
                return False
            if not conn.search(dn, '(objectClass=*)', BASE, attributes=['uid', 'ak-active']):
                return False
            return (len(conn.entries) == 1 and conn.entries[0]['uid'].values == [subject]
                    and str(conn.entries[0]['ak-active'].value).lower() == 'true')
        finally:
            conn.unbind()
    except (LDAPException, OSError, KeyError, ValueError):
        logging.getLogger(__name__).warning('LDAPS authentication unavailable')
        return False


class DirectoryBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password or (request and request.path_info.startswith('/admin/')):
            return None
        link = ExternalIdentity.objects.select_related('operator').filter(
            issuer=settings.LDAP_ISSUER, operator__username=username.strip().upper(),
            operator__authentik_managed=True, operator__is_active=True,
            operator__is_staff=False, operator__is_superuser=False).first()
        if link and verify(link.operator.username, password, link.subject):
            return link.operator

    def get_user(self, user_id):
        return Operator.objects.filter(pk=user_id, is_active=True, authentik_managed=True,
            is_staff=False, is_superuser=False, externalidentity__issuer=settings.LDAP_ISSUER).first()


class TechnicalBackend(ModelBackend):
    def authenticate(self, request, **credentials):
        if request and request.path_info.startswith('/admin/'):
            user = super().authenticate(request, **credentials)
            if user and user.is_staff and not user.authentik_managed:
                return user


class TechnicalSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (request.session.get(BACKEND_SESSION_KEY) == 'coordination.directory.TechnicalBackend'
                and not request.path_info.startswith('/admin/')):
            logout(request)
        return self.get_response(request)
