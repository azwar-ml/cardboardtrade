"""Versioned UN M49 country lookup and the buyer target-market rule (Gulf, UK, USA, EU; D-008/D-038)."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name('countries_m49.json')
_ALIAS_FILE = json.loads(Path(__file__).with_name('country_aliases.json').read_text(encoding='utf-8'))
ALIASES = _ALIAS_FILE['aliases']   # common names -> ISO alpha-2
ALPHA3 = _ALIAS_FILE['alpha3']     # ISO alpha-3 codes -> ISO alpha-2


def normalized(value):
    """Lower-case, drop accents, and turn every other run of characters into one space."""
    text = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z0-9]+', ' ', text.casefold()).strip()

@lru_cache(maxsize=1)
def countries():
    data = json.loads(DATA.read_text(encoding='utf-8'))
    by_name = {}
    for row in data['countries']:
        by_name[normalized(row['name'])] = row
        by_name[normalized(row['alpha2'])] = row
    for table in (ALIASES, ALPHA3):
        for name, code in table.items():
            by_name[name] = by_name[normalized(code)]
    return by_name

# Owner decision 2026-12-02 (D-008): buyers are in the Gulf (GCC), the USA and the European Union. This replaces the
# earlier "outside UN M49 Asia" rule, which wrongly excluded the Gulf. Pakistan and every other country are outside.
GULF = frozenset({'AE', 'BH', 'KW', 'OM', 'QA', 'SA'})
EU = frozenset({'AT', 'BE', 'BG', 'CY', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR', 'GR', 'HR', 'HU', 'IE', 'IT', 'LT', 'LU',
                'LV', 'MT', 'NL', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK'})
UK = frozenset({'GB'})
USA = frozenset({'US'})
TARGET_MARKETS = GULF | UK | EU | USA


def market_group(iso2):
    """'Gulf', 'UK', 'EU', 'USA' or '' for a country outside the target markets."""
    return 'Gulf' if iso2 in GULF else 'UK' if iso2 in UK else 'EU' if iso2 in EU else 'USA' if iso2 in USA else ''


def buyer_market(value):
    """Return (allowed, reason, ISO2); unknown geography is never eligible."""
    row = countries().get(normalized(value))
    if not row:
        return False, 'Buyer country is unknown; use a recognized country or ISO code', None
    if row['alpha2'] not in TARGET_MARKETS:
        return False, 'Buyer country is outside the target markets (Gulf countries, UK, USA and the European Union)', row['alpha2']
    return True, '', row['alpha2']

# Generic-use country-code domains that say nothing about where a company is.
GENERIC_CCTLDS = {'io', 'co', 'ai', 'tv', 'me', 'cc', 'fm', 'ws', 'to', 'gg', 'ly', 'ac', 'nu', 'sh', 'la', 'ag', 'vc'}


# Aliases that are fine when typed as a country, but too ambiguous to pick out of free page text.
NOT_FOR_TEXT_SEARCH = {'england', 'scotland', 'wales', 'northern ireland', 'holland', 'west bank', 'gaza', 'korea', 'america',
                       # Ordinary words in packaging pages (poultry, the airline): never infer a country from them.
                       'turkey', 'emirates', 'georgia', 'jordan', 'chad', 'guinea'}


@lru_cache(maxsize=1)
def _name_pattern():
    names = sorted({row['name'] for row in countries().values() if len(row['name']) >= 4 and row['name'].casefold() not in NOT_FOR_TEXT_SEARCH}, key=len, reverse=True)
    names += [n for n in ALIASES if len(n) >= 4 and n not in NOT_FOR_TEXT_SEARCH]
    return re.compile(r'(?<![a-z])(' + '|'.join(re.escape(n.casefold()) for n in sorted(set(names), key=len, reverse=True)) + r')(?![a-z])')


def infer_country(text, url=''):
    """Best-effort country name from page evidence; '' when unknown or ambiguous.

    A country-code domain wins. Otherwise the page text must name exactly one
    country; two or more different countries means we do not guess.
    """
    host = re.sub(r'^https?://', '', str(url or '').casefold()).split('/')[0].split(':')[0]
    tld = host.rsplit('.', 1)[-1] if '.' in host else ''
    if len(tld) == 2 and tld not in GENERIC_CCTLDS:
        row = countries().get('gb' if tld == 'uk' else tld)
        if row:
            return row['name']
    found = {}
    for match in _name_pattern().findall(str(text or '').casefold()):
        row = countries().get(normalized(match))
        if row:
            found[row['alpha2']] = row['name']
    # 'UK' and 'USA' are written in capitals; match them case-sensitively so words like 'us' never count.
    for token, code in (('UK', 'GB'), ('USA', 'US'), ('UAE', 'AE')):
        if re.search(r'(?<![A-Za-z])' + token + r'(?![A-Za-z])', str(text or '')):
            found[code] = countries()[normalized(code)]['name']
    return next(iter(found.values())) if len(found) == 1 else ''


def buyer_row_block(db, buyer_id):
    """Return a reason string when an existing buyers row is outside the target market, else ''.

    Used wherever a buyer is linked or used for matching or quoting. It only reads;
    it never changes the buyer row. Unknown or missing country counts as blocked.
    """
    try:
        row = db.execute('SELECT name,country FROM buyers WHERE id=?', (buyer_id,)).fetchone()
    except Exception:  # a database without a buyers.country column cannot prove eligibility
        return 'Buyer country is unknown; it cannot be checked against the target market'
    if row is None:
        return ''
    allowed, reason, _ = buyer_market(row['country'])
    return '' if allowed else 'Buyer "%s": %s' % (row['name'], reason)


def destination_block(country):
    """Return a reason string when a destination country is outside the target market, else ''."""
    allowed, reason, _ = buyer_market(country)
    return '' if allowed else 'Destination: ' + reason
