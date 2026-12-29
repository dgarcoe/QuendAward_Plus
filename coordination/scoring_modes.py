"""Mode families shared by scoring and the SQL duplicate window."""

ALIASES = {'SSB': ('USB', 'LSB'), 'CW': ('CWR',)}
PSK_PREFIXES = ('PSK', 'BPSK', 'QPSK')


def scoring_mode(mode):
    for family, aliases in ALIASES.items():
        if mode in aliases:
            return family
    return 'PSK' if mode.startswith(PSK_PREFIXES) else mode
