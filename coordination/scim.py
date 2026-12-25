"""User provisioning for the Authentik backchannel provider."""
import json
import re
from secrets import compare_digest
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import ExternalIdentity, Operator, Reservation
from .services import close_active
from .security import actor, record

USER = 'urn:ietf:params:scim:schemas:core:2.0:User'
MESSAGE = 'urn:ietf:params:scim:api:messages:2.0:'


def response(data, status=200):
    return JsonResponse(data, status=status, content_type='application/scim+json')


def error(status, detail):
    return response({'schemas': [MESSAGE + 'Error'], 'status': str(status), 'detail': detail}, status)


def resource(link):
    user = link.operator
    return {'schemas': [USER], 'id': str(link.pk), 'externalId': link.subject,
            'userName': user.username, 'active': user.is_active, 'displayName': user.operator_name}


def listing(request, links):
    if 'filter' in request.GET:
        match = re.fullmatch(r'(userName|externalId)\s+eq\s+"([^"]+)"', request.GET['filter'], re.I)
        if not match:
            return error(400, 'Unsupported filter')
        key = 'subject' if match[1].lower() == 'externalid' else 'operator__username__iexact'
        links = links.filter(**{key: match[2]})
    start = max(1, int(request.GET.get('startIndex', 1)))
    count = min(200, max(0, int(request.GET.get('count', 100))))
    rows = [resource(link) for link in links.order_by('pk')[start-1:start-1+count]]
    return response({'schemas': [MESSAGE + 'ListResponse'], 'totalResults': links.count(),
                     'startIndex': start, 'itemsPerPage': len(rows), 'Resources': rows})


def set_active(user, active):
    if user.is_active != active or user.has_usable_password():
        user.is_active = active
        # Rotate the session auth hash even on reactivation.
        user.set_unusable_password()
        user.save(update_fields=['password', 'is_active'])
    if not active:
        close_active(Reservation.objects.filter(operator=user), user)


@csrf_exempt
@never_cache
@require_http_methods(['GET', 'POST', 'PUT', 'DELETE'])
def users(request, pk=None):
    token = settings.SCIM_TOKEN
    if not (settings.LDAP_ISSUER or settings.OIDC_ISSUER) or len(token) < 32:
        raise Http404
    if not compare_digest(request.headers.get('Authorization', '').encode(), f'Bearer {token}'.encode()):
        return error(401, 'Unauthorized')
    actor.set("SCIM")
    links = ExternalIdentity.objects.filter(issuer=(settings.LDAP_ISSUER or settings.OIDC_ISSUER),
        operator__is_staff=False, operator__is_superuser=False).select_related('operator')
    try:
        if request.method == 'GET':
            managed = links.filter(operator__authentik_managed=True)
            if pk is None:
                return listing(request, managed)
            return response(resource(managed.get(pk=pk)))
        if (pk is None) != (request.method == 'POST'):
            return error(405, 'Unsupported operation')
        with transaction.atomic():
            if request.method == 'DELETE':
                link = links.select_for_update().get(pk=pk, operator__authentik_managed=True)
                set_active(link.operator, False)
                record('scim', link.operator, request.method)
                return HttpResponse(status=204)
            data = json.loads(request.body)
            if not isinstance(data, dict) or not isinstance(data.get('active'), bool):
                return error(400, 'Expected active boolean')
            if settings.LDAP_ISSUER:
                subject = str(data.get('externalId'))
                if not re.fullmatch('[0-9a-f]{64}', subject):
                    return error(400, 'Expected Authentik LDAP uid')
            else:
                subject = str(UUID(str(data.get('externalId'))))
            name = data.get('userName')
            if not isinstance(name, str) or not re.fullmatch('[A-Za-z0-9/.-]{1,50}', name):
                return error(400, 'Invalid callsign')
            link = links.select_for_update().filter(subject=subject).first()
            if pk and (not link or link.pk != pk or not link.operator.authentik_managed):
                return error(404, 'Unknown identity')
            if link:
                user = link.operator
                if data['active'] and (user.username != name.upper() or user.externalidentity_set.exclude(pk=link.pk).exists()):
                    return error(409, 'Review identity mapping')
                if not user.authentik_managed:
                    if user.is_coordinator or user.username != name.upper() or user.externalidentity_set.exclude(pk=link.pk).exists():
                        return error(409, 'Protected account')
                    user.authentik_managed = True
                    user.set_unusable_password()
                    user.save(update_fields=['authentik_managed', 'password'])
            else:
                user = Operator.objects.create_user(username=name, authentik_managed=True,
                    operator_name=str(data.get('displayName') or '')[:150])
                link = ExternalIdentity.objects.create(operator=user, issuer=(settings.LDAP_ISSUER or settings.OIDC_ISSUER),
                                                       subject=subject)
            set_active(user, data['active'])
            record('scim', user, request.method)
            result = response(resource(link), 201 if pk is None else 200)
            result['Location'] = request.build_absolute_uri(request.path.split('/Users')[0] + '/Users/' + str(link.pk))
            return result
    except ExternalIdentity.DoesNotExist:
        return error(404, 'Unknown identity')
    except IntegrityError:
        return error(409, 'Review existing account')
    except (ValueError, OverflowError):
        return error(400, 'Invalid SCIM request')
