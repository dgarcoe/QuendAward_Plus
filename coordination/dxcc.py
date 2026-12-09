"""Small, dependency-free DXCC resolver for QSO statistics.

Longest prefixes win, so regional entities such as EA6/EA8 remain separate
from mainland Spain. Unknown calls are grouped explicitly instead of being
silently discarded from the chart.
"""
import re

ENTITIES = {
    'EA6': 'Balearic Is.', 'EA8': 'Canary Is.', 'EA9': 'Ceuta & Melilla',
    'EA': 'Spain', 'EB': 'Spain', 'EC': 'Spain', 'ED': 'Spain', 'EE': 'Spain', 'EF': 'Spain', 'EG': 'Spain', 'EH': 'Spain',
    'DL': 'Fed. Rep. of Germany', 'DA': 'Fed. Rep. of Germany', 'DB': 'Fed. Rep. of Germany', 'DC': 'Fed. Rep. of Germany', 'DD': 'Fed. Rep. of Germany', 'DF': 'Fed. Rep. of Germany', 'DG': 'Fed. Rep. of Germany', 'DH': 'Fed. Rep. of Germany', 'DJ': 'Fed. Rep. of Germany', 'DK': 'Fed. Rep. of Germany', 'DM': 'Fed. Rep. of Germany', 'DO': 'Fed. Rep. of Germany',
    'MW': 'Wales', 'GW': 'Wales', 'MM': 'Scotland', 'GM': 'Scotland', 'MI': 'Northern Ireland', 'GI': 'Northern Ireland', 'M': 'England', 'G': 'England',
    'ON': 'Belgium', 'OO': 'Belgium', 'OP': 'Belgium', 'OQ': 'Belgium', 'OR': 'Belgium', 'OS': 'Belgium', 'OT': 'Belgium',
    'HB': 'Switzerland', 'OE': 'Austria', 'EI': 'Ireland', 'OK': 'Czech Republic', 'OL': 'Czech Republic',
    'PA': 'Netherlands', 'PB': 'Netherlands', 'PC': 'Netherlands', 'PD': 'Netherlands', 'PE': 'Netherlands', 'PF': 'Netherlands', 'PG': 'Netherlands', 'PH': 'Netherlands', 'PI': 'Netherlands',
    'SP': 'Poland', 'SQ': 'Poland', 'SN': 'Poland', 'SO': 'Poland', 'HF': 'Poland',
    'F': 'France', 'I': 'Italy', 'IK': 'Italy', 'IZ': 'Italy', 'IU': 'Italy',
    'SV': 'Greece', 'SY': 'Greece', 'SZ': 'Greece', 'UR': 'Ukraine', 'US': 'Ukraine', 'UT': 'Ukraine', 'UX': 'Ukraine', 'UY': 'Ukraine',
    'R': 'European Russia', 'UA': 'European Russia', '4L': 'Georgia', 'A6': 'United Arab Emirates',
    'CT': 'Portugal', 'CU': 'Azores', 'LA': 'Norway', 'LB': 'Norway', 'LC': 'Norway', 'SM': 'Sweden', 'SA': 'Sweden', 'OH': 'Finland', 'OZ': 'Denmark',
    'LX': 'Luxembourg', '3A': 'Monaco', 'T7': 'San Marino', 'HV': 'Vatican City', 'TK': 'Corsica', 'IS': 'Sardinia',
    '9A': 'Croatia', 'S5': 'Slovenia', 'YU': 'Serbia', 'YT': 'Serbia', 'E7': 'Bosnia-Herzegovina', 'Z3': 'North Macedonia', 'ZA': 'Albania',
    'OM': 'Slovak Republic', 'HA': 'Hungary', 'HG': 'Hungary', 'YO': 'Romania', 'LZ': 'Bulgaria', 'LY': 'Lithuania', 'YL': 'Latvia', 'ES': 'Estonia', 'EU': 'Belarus', 'ER': 'Moldova',
    '9H': 'Malta', '5B': 'Cyprus', 'TA': 'Turkey', '4X': 'Israel', '4Z': 'Israel', 'CN': 'Morocco', '7X': 'Algeria', 'SU': 'Egypt', 'ZS': 'South Africa',
    'UN': 'Kazakhstan', 'EX': 'Kyrgyzstan', 'BY': 'China', 'BA': 'China', 'HL': 'Republic of Korea', 'YB': 'Indonesia', 'HS': 'Thailand', 'VU': 'India',
    'A4': 'Oman', 'A7': 'Qatar', 'A9': 'Bahrain', 'AP': 'Pakistan', '9K': 'Kuwait', 'OD': 'Lebanon', 'JY': 'Jordan', 'HZ': 'Saudi Arabia',
    'K': 'United States', 'N': 'United States', 'W': 'United States', 'VE': 'Canada', 'VA': 'Canada', 'JA': 'Japan', 'PY': 'Brazil', 'LU': 'Argentina', 'VK': 'Australia', 'ZL': 'New Zealand',
}

PREFIXES = sorted(ENTITIES, key=len, reverse=True)

def resolve(callsign):
    call = re.sub(r'[^A-Z0-9]', '', (callsign or '').upper())
    prefix = next((value for value in PREFIXES if call.startswith(value)), '')
    display_prefix = re.match(r'^[A-Z0-9]{1,3}', call)
    return ENTITIES.get(prefix, 'Other / unknown'), (display_prefix.group(0) if display_prefix else call[:3] or '?')
