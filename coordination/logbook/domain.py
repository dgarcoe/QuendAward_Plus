"""Award-wide repetition rules, independent of ADIF import uniqueness."""

_KEYS = {
    'none': (),
    'once': ('call',),
    'daily': ('call', 'qso_date'),
    'daily_band': ('call', 'qso_date', 'band'),
    'band_mode': ('call', 'band', 'mode'),
    'daily_band_mode': ('call', 'qso_date', 'band', 'mode'),
}


def duplicate_dimensions(rule: str, *, uses_points: bool, group_modes: bool) -> tuple[str, ...]:
    """An empty key disables ranking. Operators never split a contact group."""
    dimensions = _KEYS[rule]
    if uses_points and group_modes:
        return tuple('mode_family' if field == 'mode' else field for field in dimensions)
    return dimensions
