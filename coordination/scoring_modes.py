"""Mode families shared by scoring and the SQL duplicate window."""

from django.db.models import Case, F, Q, Value, When

ALIASES = {'SSB': ('USB', 'LSB'), 'CW': ('CWR',)}
PSK_PREFIXES = ('PSK', 'BPSK', 'QPSK')


def scoring_mode(mode):
    for family, aliases in ALIASES.items():
        if mode in aliases:
            return family
    return 'PSK' if mode.startswith(PSK_PREFIXES) else mode


def scoring_mode_expression():
    psk = Q()
    for prefix in PSK_PREFIXES:
        psk |= Q(mode__startswith=prefix)
    return Case(
        *(When(mode__in=aliases, then=Value(family)) for family, aliases in ALIASES.items()),
        When(psk, then=Value('PSK')),
        default=F('mode'),
    )
