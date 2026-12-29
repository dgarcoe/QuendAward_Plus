"""External operator identities, distinct from local technical accounts."""

from .models import ExternalIdentity


def operator_links(issuer):
    """Provisioning must also find inactive accounts for reactivation."""
    return ExternalIdentity.objects.select_related('operator').filter(
        issuer=issuer, operator__is_staff=False, operator__is_superuser=False
    )


def login_links(issuer, *, managed_only):
    """OIDC also permits manually verified links. LDAP requires provisioning."""
    links = operator_links(issuer).filter(operator__is_active=True)
    if managed_only:
        links = links.filter(operator__authentik_managed=True)
    return links
