"""Authenticated self lookup against Authentik's private LDAPS outpost."""
import logging
import re
import ssl

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, logout
from django.contrib.auth.backends import ModelBackend
from ldap3 import BASE, NONE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException

from .identity_access import login_links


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
        link = login_links(settings.LDAP_ISSUER, managed_only=True).filter(
            operator__username=username.strip().upper()
        ).first()
        if link and verify(link.operator.username, password, link.subject):
            return link.operator

    def get_user(self, user_id):
        link = login_links(settings.LDAP_ISSUER, managed_only=True).filter(operator_id=user_id).first()
        return link.operator if link else None


class TechnicalBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and user.is_staff and not user.authentik_managed

    def authenticate(self, request, **credentials):
        if request and request.path_info.startswith('/admin/'):
            return super().authenticate(request, **credentials)


class TechnicalSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (request.session.get(BACKEND_SESSION_KEY) == 'coordination.directory.TechnicalBackend'
                and not request.path_info.startswith('/admin/')):
            logout(request)
        return self.get_response(request)
