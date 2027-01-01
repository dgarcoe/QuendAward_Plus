"""Shared application band and mode vocabulary."""

BANDS = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "8m", "6m", "2m", "70cm", "SAT"]
MODES = ["SSB", "CW", "FM", "FT8", "FT4", "RTTY"]
# Operational compatibility policy carried over from QuendAward, not a legal band plan.
BAND_MODES = {b: list(MODES) for b in BANDS}
for b in ["160m", "80m", "40m", "20m", "17m", "15m", "12m"]:
    BAND_MODES[b] = [m for m in MODES if m != "FM"]
for b in ["60m", "30m"]:
    BAND_MODES[b] = ["CW", "FT8", "FT4", "RTTY"]
BAND_MODES["8m"] = ["SSB", "CW", "FT8", "FT4"]
BAND_MODES["SAT"] = ["SSB", "CW", "FM"]
