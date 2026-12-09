import html as htmllib
import json
import re
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup

CITIES = ['Karachi', 'Lahore', 'Islamabad', 'Faisalabad', 'Sialkot', 'Gujranwala', 'Multan', 'Rawalpindi', 'Hyderabad', 'Peshawar',
          'Quetta', 'Sheikhupura', 'Gujrat', 'Sargodha', 'Bahawalpur', 'Kasur', 'Sahiwal']
PRODUCTS = ['corrugated', 'carton', 'cardboard', 'paperboard', 'packaging', 'paper bags', 'folding', 'flexible packaging', 'boxes']
URDU_PRODUCTS = {
    'corrugated': ('نالیدار', 'کوروگیٹڈ'),
    'carton': ('کارٹن',),
    'cardboard': ('گتے', 'گتہ'),
    'packaging': ('پیکیجنگ', 'پیکجنگ'),
    'paper bags': ('کاغذ کے تھیلے', 'کاغذی تھیلے'),
    'boxes': ('ڈبے', 'ڈبوں', 'بکس'),
}
PAKISTAN_NAME = re.compile(r'\b(?:pakistan|پاکستان)\b', re.I)
PAKISTAN_LOCATION = re.compile(
    r'\b(?:based|located|headquartered|manufactur\w*|produc\w*|mak\w*|factory|plant|manufacturer|producer)'
    r'\b[^.!?;۔]{0,100}?(?:\bin\s+|,\s*)pakistan\b'
    r'|\b(?:pakistani|pakistan[- ]based)\s+(?:packaging\s+)?(?:manufacturer|producer|factory)\b',
    re.I,
)
DELIVERY_MARKET = re.compile(
    r'\b(?:export(?:s|ing)?|ship(?:s|ping)?|deliver(?:s|ing|y)?|sell(?:s|ing)?)\s+(?:directly\s+)?(?:to|into|in)\b'
    r'|\b(?:serv(?:e|es|ing)|supply(?:ing)?|supplies|distribut(?:e|es|ing))\b'
    r'|\b(?:for\s+)?(?:customers?|clients?|buyers?|sales|delivery)\s+(?:based\s+)?(?:in|to)\b',
    re.I,
)
OWN_FACILITY_LOCATION = re.compile(
    r'\b(?:our\s+(?:factory|plant|manufacturing facility)|we\s+(?:manufacture|produce))'
    r'\b[^.!?;۔]{0,85}?\b(?:in|at)\s+((?!(?:bulk|house|partnership|scale|competitive)\b)[^.!?;۔]{1,85})',
    re.I,
)
TRADE_ONLY = re.compile(
    r'\b(?:resell\w*|resalers?|traders?|brokers?|stockists?)\b'
    r'|\b(?:buy\w*|purchas\w*|sourc\w*|stock\w*|distribut\w*|suppl\w*)'
    r'\b[^.!?;]{0,90}\bfrom\b[^.!?;]{0,55}\b(?:manufacturers?|factories|producers?)\b'
    r'|\b(?:work\w*|partner\w*)\s+with\b[^.!?;]{0,55}\b(?:manufacturers?|factories|producers?)\b',
    re.I,
)
MANUFACTURING_NEGATION = re.compile(
    r"\b(?:do not|does not|don't|doesn't|never|not)\s+(?:a\s+)?"
    r"(?:manufactur\w*|produc\w*|make|operat\w*)\b",
    re.I,
)
MANUFACTURING = re.compile(r'manufactur|\bfactory\b|\bproducer\b', re.I)
PACKAGING_OBJECT = (
    r'(?:corrugated(?:\s+(?:cartons?|boxes|board|sheets?))?|cartons?|cardboard(?:\s+boxes)?'
    r'|paperboard|paper\s+bags?|boxes|packaging(?:\s+(?:boxes|materials|products|containers))?)'
)
PACKAGING_MANUFACTURER = re.compile(
    rf'\b(?:{PACKAGING_OBJECT}\s+(?:manufacturer|producer|factory)\b'
    rf'|(?:manufacturer|producer)(?:\s+and\s+exporter)?\s+of\s+{PACKAGING_OBJECT}\b)', re.I,
)
URDU_MANUFACTURING = re.compile(r'\bہم\b[^۔.!?;]{0,140}\b(?:تیار|تیاری)\s+کرتے\s+ہیں\b'
                                r'|\bہم\b[^۔.!?;]{0,140}\bبناتے\s+ہیں\b')

# ---- Page-level directory / listing / aggregator check (shared by supplier and buyer discovery) ----
# One place for the known aggregator and directory sites. A host matches when it equals an entry or is a sub-domain of it.
AGGREGATOR_DOMAINS = frozenset({
    'listcompany.org', 'sialkotmade.com', 'ebizpk.com', 'ebizpk.pk', 'qatarfactories.qa', 'deutsche-exportdatenbank.de',
    'fmcguae.com', 'revenuebase.ai', 'ensun.io', 'europages.com', 'europages.co.uk', 'kompass.com', 'yellowpages.com',
    'yellowpages.pk', 'pkyellowpages.com', 'thomasnet.com', 'made-in-china.com', 'indiamart.com', 'tradeindia.com',
    'globalsources.com', 'exportersindia.com', 'tradekey.com', 'ec21.com', 'zoominfo.com', 'dnb.com', 'crunchbase.com',
    'opencorporates.com', 'rocketreach.co', 'apollo.io', 'lusha.com', 'clutch.co', 'justdial.com', 'manta.com',
    'wlw.de', 'gelbeseiten.de', 'goudengids.nl', 'paginegialle.it', 'pagesjaunes.fr', 'bizapedia.com', 'volza.com',
    'importyeti.com', 'panjiva.com', 'zauba.com', 'tradeatlas.com', 'exportgenius.in', 'dubaiyellowpages.com',
    'wikipedia.org', 'wikidata.org', 'glassdoor.com', 'indeed.com', 'trustpilot.com',
    # Platform directories are search surfaces, not reusable first-party lead evidence.
    # Keep these out of the generic page crawler; provider-specific API terms govern any
    # separate, non-persisted lookups.
    'google.com', 'goo.gl', 'yelp.com',
})
# URL path pieces that mean "a list of companies", not one company.
LISTING_PATH = re.compile(r'(?:^|/)(?:listings?|category|categories|directory|directories|search|companies|company-list|'
                          r'company-directory|tag|tags|business-listing)(?:/|$)', re.I)
LISTING_TITLE = re.compile(r'\btop\s+\d+\b|\blist\s+of\b|\bdirectory\b|\bdatabase\b|\b(?:companies|businesses|firms)\s+in\b|'
                           r'\b\d+\+?\s+(?:companies|manufacturers|suppliers|exporters|importers)\b|\bcategory\s+wise\b', re.I)
OUTBOUND_LINK_LIMIT = 30  # this many different outside sites linked from one page means a listing page
SOCIAL_HOSTS = ('facebook.com', 'instagram.com', 'linkedin.com', 'twitter.com', 'x.com', 'youtube.com', 'tiktok.com',
                'pinterest.com', 'wa.me', 'whatsapp.com', 'google.com', 'goo.gl', 'apple.com', 'wordpress.org')


def _host(url):
    try:
        host = (urlsplit(str(url)).hostname or '').lower()
    except ValueError:
        return ''
    return host.removeprefix('www.')


def _host_in(host, names):
    return any(host == n or host.endswith('.' + n) for n in names)


def url_exclusion(url):
    """Reason string when the URL alone shows a directory, listing or aggregator page, else ''."""
    host = _host(url)
    if _host_in(host, AGGREGATOR_DOMAINS):
        return 'Known directory or aggregator site (%s)' % host
    try:
        path = urlsplit(str(url)).path or ''
    except ValueError:
        return ''
    match = LISTING_PATH.search(path)
    if match:
        return 'Listing-style page address (/%s/)' % match.group(0).strip('/')
    return ''


def page_exclusion(url, title='', heading='', outbound_hosts=()):
    """Reason string when the page looks like a directory or listing of many companies, else ''."""
    reason = url_exclusion(url)
    if reason:
        return reason
    for label, value in (('page title', title), ('main heading', heading)):
        match = LISTING_TITLE.search(value or '')
        if match:
            return 'Listing-style %s ("%s")' % (label, match.group(0).strip())
    own = _host(url)
    outside = {h for h in outbound_hosts if h and h != own and not h.endswith('.' + own) and not _host_in(h, SOCIAL_HOSTS)}
    if len(outside) >= OUTBOUND_LINK_LIMIT:
        return 'Page links to %d different outside sites; looks like a listing' % len(outside)
    return ''


# ---- Reading page bytes with the right charset ----
def decode_body(data, content_type=''):
    """Decode page bytes using the declared charset, then the meta tag, then UTF-8, then Windows-1252."""
    if isinstance(data, str):
        return data
    names = []
    header = re.search(r'charset=["\']?([\w.-]+)', content_type or '', re.I)
    if header:
        names.append(header.group(1))
    meta = re.search(rb'<meta[^>]+charset=["\']?\s*([\w.-]+)', data[:4096], re.I)
    if meta:
        names.append(meta.group(1).decode('ascii', 'ignore'))
    names += ['utf-8', 'cp1252']
    for name in names:
        try:
            return data.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode('utf-8', errors='replace')


# ---- Company name from page evidence ----
COMPANY_WORDS = re.compile(r'\b(?:ltd|limited|pvt|private|packages|industries|industry|group|llc|gmbh|bv|srl|spa|ag|inc|'
                           r'corp|corporation|co|company|enterprises|traders|printers|mills)\b\.?', re.I)
GENERIC_SEGMENT = re.compile(r'^(?:home(?:\s*page)?|contact(?:\s*us)?|about(?:\s*us)?|welcome|category(?:\s*wise)?(?:\s*listings?)?|'
                             r'categories|listings?|products?|services?|gallery|blog|news|index|main|untitled|fmcg|packaging|'
                             r'food|login|sign\s*in|search|shop|store|menu|official\s*(?:website|site))$', re.I)
GENERIC_PREFIX = re.compile(r'^(?:welcome\s+to)\s+', re.I)
TAGLINE = re.compile(r'^(?:deals?\s+in|leading|best|top|premier|number\s+one|no\.?\s*1|we\b|your\b|our\b|the\s+(?:best|leading)|'
                     r'manufacturers?\s+(?:of|and)|suppliers?\s+(?:of|and)|providing|offering|specialists?\s+in|quality|'
                     r'one\s+stop|trusted|largest|pioneers?\s+in|since\s+\d)', re.I)
DESCRIPTIVE = re.compile(r'^(?:[a-z-]+\s+){0,2}(?:manufacturers?|suppliers?|exporters?|importers?|makers?|producers?|solutions?|company|companies)$', re.I)
SEPARATORS = re.compile(r'\s*[|–—·•]\s*|\s+[-/]\s+|\s*:\s+')


def clean_text(value):
    """Unescape HTML entities (even doubled) and repair UTF-8 text that was read as Windows-1252."""
    text = str(value or '')
    for _ in range(2):
        text = htmllib.unescape(text)
    if re.search('[ÂÃ][\u0080-¿‘-›€ƒˆŒŠŽ™œšžŸ]', text):
        try:
            text = text.encode('cp1252').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return re.sub(r'\s+', ' ', text).strip()


def _stem(url):
    parts = _host(url).split('.')
    if len(parts) >= 3 and parts[-2] in ('co', 'com', 'org', 'net', 'gov', 'edu'):
        stem = parts[-3]
    else:
        stem = parts[-2] if len(parts) >= 2 else ''
    return re.sub(r'[^a-z0-9]', '', stem)


def _is_generic(segment):
    return not segment or bool(GENERIC_SEGMENT.match(segment.strip(' .-')))


def _score(segment, stem, first):
    flat = re.sub(r'[^a-z0-9]', '', segment.lower())
    score = 1 if first else 0
    if stem and len(stem) >= 4 and (stem in flat or (len(flat) >= 4 and flat in stem)):
        score += 3
    if COMPANY_WORDS.search(segment):
        score += 2
    return score


def name_from_title(title, url=''):
    """Pick the company part of a page title such as 'CAP Industries - Leading carton maker'; '' when none fits."""
    stem = _stem(url)
    options = []
    for index, segment in enumerate(SEPARATORS.split(clean_text(title))):
        segment = GENERIC_PREFIX.sub('', segment.strip()).strip(' ,-')
        if _is_generic(segment) or TAGLINE.match(segment) or len(segment.split()) > 7:
            continue
        if DESCRIPTIVE.match(segment) and not _score(segment, stem, False):
            continue  # says what the company does, not what it is called
        options.append((_score(segment, stem, index == 0), -index, segment))
    return max(options)[2][:200] if options else ''


def company_name(organization, soup, url):
    """Return (name, source). Order: schema.org name, og:site_name, cleaned page title, cleaned first heading."""
    schema_name = clean_text(organization.get('name')) if isinstance(organization.get('name'), str) else ''
    if schema_name and not _is_generic(schema_name):
        return schema_name[:200], 'schema.org'
    meta = soup.select_one('meta[property="og:site_name"]')
    site = clean_text(meta.get('content')) if meta and meta.get('content') else ''
    if site and not _is_generic(site):
        return site[:200], 'og:site_name'
    for source, tag in (('title', soup.find('title')), ('heading', soup.find('h1'))):
        name = name_from_title(tag.get_text(' ', strip=True), url) if tag else ''
        if name:
            return name, source
    return '', ''


# ---- City ----
def _city_in(value):
    low = str(value or '').lower()
    return next((c for c in CITIES if re.search(r'(?<![a-z])' + c.lower() + r'(?![a-z])', low)), '')


def find_city(text, schema_city='', contact_text=''):
    """A Pakistani city named on the page: schema.org address, then address/contact blocks, then the most mentioned city.

    Returns '' when the page names none. It never uses a city from the search query.
    """
    found = _city_in(schema_city)
    if found:
        return found
    hits = [(m.start(), c) for c in CITIES for m in [re.search(r'(?<![a-z])' + c.lower() + r'(?![a-z])', str(contact_text).lower())] if m]
    if hits:
        return min(hits)[1]
    low = str(text).lower()
    counts = []
    for c in CITIES:
        positions = [m.start() for m in re.finditer(r'(?<![a-z])' + c.lower() + r'(?![a-z])', low)]
        if positions:
            counts.append((-len(positions), positions[0], c))
    return min(counts)[2] if counts else ''


def address_country(address):
    country = address.get('addressCountry')
    if isinstance(country, dict):
        country = country.get('name') or country.get('identifier')
    return str(country or '').strip()


def supplier_country(address, contact_text, text):
    country = address_country(address)
    # A company can have a registered Pakistani office and make its products
    # abroad. When stated, the operating facility controls lead eligibility.
    facility_countries = set()
    for match in OWN_FACILITY_LOCATION.finditer(text):
        from agents.buyer_discovery.geography import infer_country

        if DELIVERY_MARKET.search(text[match.start():match.start(1)]):
            continue
        location = DELIVERY_MARKET.split(match[1], maxsplit=1)[0]
        observed = infer_country(location)
        if observed:
            facility_countries.add(observed)
    foreign = facility_countries - {'Pakistan'}
    if 'Pakistan' in facility_countries:
        return 'Pakistan'
    if foreign:
        return sorted(foreign)[0]
    if country:
        return 'Pakistan' if country.casefold() in {'pakistan', 'pk', 'pak', 'پاکستان', 'islamic republic of pakistan'} else country
    if _city_in(address.get('addressLocality')):
        return 'Pakistan'
    local = '|'.join(CITIES)
    for clause in re.split(r'[.!?;۔]+', text):
        location = DELIVERY_MARKET.split(clause, maxsplit=1)[0]
        if (PAKISTAN_LOCATION.search(location) or re.search(r'\bپاکستان\s+میں\b', location)
                or re.search(rf'\b(?:{local})\s*[,]?\s+pakistan\b', location, re.I)):
            return 'Pakistan'
    for clause in re.split(r'[.!?;۔]+', contact_text):
        location = DELIVERY_MARKET.split(clause, maxsplit=1)[0]
        if PAKISTAN_NAME.search(location) and _city_in(location):
            return 'Pakistan'
    return ''


def manufacturer_excerpt(text, company):
    named_business = re.escape(company) + r'\b' if company else r'(?!)'
    own_claim = re.compile(
        rf'(?:\bwe\s+|{named_business}\s+|\bour\s+[^.!?;]{{0,45}}?\b(?:factory|plant)\s+)'
        r'(?:(?:also|directly|locally)\s+)?'
        r'(?:(?:manufactures?|produces?|makes?)(?:\s+and\s+(?:exports?|distributes?|supplies?))?'
        r'\s+(?:(?:our own|custom|printed|industrial|kraft|high[- ]quality)\s+){0,3}'
        rf'{PACKAGING_OBJECT}\b|(?:is|are)\s+(?:a\s+)?(?:leading\s+)?{PACKAGING_OBJECT}\s+manufacturer\b)',
        re.I,
    )
    trading = bool(TRADE_ONLY.search(text))
    for clause in re.split(r'[.!?;۔]+', text):
        if MANUFACTURING_NEGATION.search(clause):
            continue
        claim = own_claim.search(clause)
        if not claim and any(term in clause for terms in URDU_PRODUCTS.values() for term in terms):
            claim = URDU_MANUFACTURING.search(clause)
        if not claim and not trading:
            claim = PACKAGING_MANUFACTURER.search(clause)
        if claim:
            return clause[max(0, claim.start() - 100):claim.end() + 160].strip()
    return ''


def extract(html, url, *, international=False):
    soup = BeautifulSoup(html, 'html.parser')
    organization = {}
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            value = json.loads(script.string or '')
            entries = value if isinstance(value, list) else value.get('@graph', [value])
            for entry in entries:
                types = entry.get('@type', [])
                if isinstance(types, str):
                    types = [types]
                if set(types) & {'Organization', 'LocalBusiness', 'Corporation', 'Manufacturer'}:
                    organization = entry
                    break
        except (ValueError, AttributeError, TypeError):
            continue
    for tag in soup(['script', 'style', 'noscript']):
        tag.decompose()
    text = soup.get_text(' ', strip=True)
    title_tag, h1_tag = soup.find('title'), soup.find('h1')
    page_title = clean_text(title_tag.get_text(' ', strip=True)) if title_tag else ''
    heading = clean_text(h1_tag.get_text(' ', strip=True)) if h1_tag else ''
    outbound = set()
    for link in soup.select('a[href]'):
        target = urlsplit(urljoin(url, link['href'])) if link.get('href') else None
        if target and target.scheme in ('http', 'https') and target.hostname:
            outbound.add(target.hostname.lower().removeprefix('www.'))
    exclusion = page_exclusion(url, page_title, heading, outbound)
    company, name_source = company_name(organization, soup, url)
    address = organization.get('address') or {}
    if not isinstance(address, dict):
        address = {}
    contact_blocks = ' '.join(tag.get_text(' ', strip=True) for tag in soup.select(
        'address, footer, [class*="contact" i], [id*="contact" i], [class*="address" i], [id*="address" i]'))
    schema_city = address.get('addressLocality') or ''
    city = find_city(text, schema_city, contact_blocks) or (str(schema_city) if schema_city else '')
    products = [p for p in PRODUCTS if p in text.lower()]
    if not international:
        products.extend(product for product, phrases in URDU_PRODUCTS.items()
                        if product not in products and any(phrase in text for phrase in phrases))
    emails = re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', text)
    mailto = [(href or '')[7:].split('?')[0] for a in soup.select('a[href^="mailto:"]') for href in [a.get('href')]]
    phones = [a.get('href', '')[4:] for a in soup.select('a[href^="tel:"]')]
    email = str(organization.get('email') or next(iter(mailto + emails), ''))[:200]
    phone = str(organization.get('telephone') or next(iter(phones), ''))[:120]
    country = address_country(address) if international else supplier_country(address, contact_blocks, text)
    data = {'company': company, 'website': url, 'city': str(city)[:200], 'country': country[:100],
            'products': products, 'email': email, 'phone': phone,
            # The original page title stays as evidence; the company name above is cleaned from it.
            'page_title': page_title[:300], 'name_source': name_source}
    if exclusion:
        data['page_exclusion'] = exclusion
    if international:
        contact_url = ''
        for link in soup.select('a[href]'):
            if not re.search(r'\b(?:contact|enquiries)\b', link.get_text(' ', strip=True), re.I):
                continue
            candidate = urljoin(url, link['href'])
            target = urlsplit(candidate)
            if target.scheme in {'https', 'http'} and target.netloc == urlsplit(url).netloc:
                contact_url = candidate
                break
        description = soup.select_one('meta[name="description"]')
        data.update(city=str(address.get('addressLocality') or '')[:200],
                    contact_url=contact_url,
                    description=str(organization.get('description') or
                                    (description.get('content') if description else '') or '')[:1000])
    snippets = []
    for term in [company, city, email, phone, 'Pakistan'] + products:
        if not term:
            continue
        index = text.lower().find(str(term).lower())
        if index >= 0:
            snippets.append({'field_value': term, 'quote': text[max(0, index-80):index+len(term)+160]})
    manufacturing = '' if international else manufacturer_excerpt(text[:12000], company)
    if manufacturing:
        snippets.append({'field_value': 'manufacturer capability', 'quote': manufacturing})
    return data, {'extractor': 'deterministic-html-v1', 'fields': data.copy(), 'snippets': snippets, 'text_excerpt': text[:12000],
                  'manufacturer_claim': bool(MANUFACTURING.search(text)) if international else bool(manufacturing)}


def validate(data, filters):
    if data.get('page_exclusion'):
        return 'Directory or listing page: ' + data['page_exclusion']
    if not data['company'] or data['company'].lower() in ('home', 'welcome', 'about us', 'contact us', 'products'):
        return 'Cannot establish company identity from source evidence'
    if len(data['company']) < 3 or not data['products'] or data['country'] != 'Pakistan':
        return 'Insufficient evidence of a named Pakistani packaging business'
    haystack = ' '.join([data['company'], data['city']] + data['products']).lower()
    if filters.get('city') and filters['city'].lower() not in haystack:
        return 'Does not match city filter'
    # Categories can be represented by separate extracted terms ("corrugated",
    # "carton", "packaging", "boxes"). Do not require them to be adjacent.
    product_terms = re.findall(r'\w+', filters.get('product', '').lower())
    if product_terms and not all(term in haystack for term in product_terms):
        return 'Does not match product filter'
    return ''
