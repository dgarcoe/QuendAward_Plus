"""Shared application band and mode vocabulary."""

from decimal import Decimal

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

# ADIF 3.1.4 Band Enumeration, lower and upper frequencies in MHz.
ADIF_BAND_RANGES = [
    (band, Decimal(low), Decimal(high))
    for band, low, high in (line.split() for line in """
2190m .1357 .1378
630m .472 .479
560m .501 .504
160m 1.8 2
80m 3.5 4
60m 5.06 5.45
40m 7 7.3
30m 10.1 10.15
20m 14 14.35
17m 18.068 18.168
15m 21 21.45
12m 24.89 24.99
10m 28 29.7
8m 40 45
6m 50 54
5m 54.000001 69.9
4m 70 71
2m 144 148
1.25m 222 225
70cm 420 450
33cm 902 928
23cm 1240 1300
13cm 2300 2450
9cm 3300 3500
6cm 5650 5925
3cm 10000 10500
1.25cm 24000 24250
6mm 47000 47200
4mm 75500 81000
2.5mm 119980 123000
2mm 134000 149000
1mm 241000 250000
submm 300000 7500000
""".strip().splitlines())
]
BAND_LIMITS = {band: (low, high) for band, low, high in ADIF_BAND_RANGES}
