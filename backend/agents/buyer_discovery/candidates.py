"""Validate retrieved identities; never derive business names from domains."""
from pydantic import BaseModel, Field, HttpUrl
import re
from collections import Counter


class Candidate(BaseModel):
    company: str = Field(min_length=3, max_length=200)
    website: HttpUrl
    country: str = ''
    city: str = ''
    industry: str = ''
    email: str = ''
    phone: str = ''
    buyer_type:str='Uncertain business; Admin review required'
    products: list[str] = Field(default_factory=list)
    relevance: str = 'Potential relevance; purchasing intent unverified'
    missing_information: list[str] = Field(default_factory=lambda: ['purchasing intent'])


# Explicit keyword sets. The industry with the most evidence on the page wins; a tie goes to the earlier entry.
# Labels keep the words the job filter looks for ("food", "fmcg", "beverage", "pharmaceutical", "textile", "electronics").
INDUSTRY_KEYWORDS = (
    ('cosmetics', r'cosmetics?|personal care|skin\s?care|beauty|make-?up|perfumes?|fragrances?|hair care|toiletries'),
    ('pharmaceutical', r'pharmaceuticals?|pharma|medicines?|drugs?|nutraceuticals?|medical devices?'),
    ('electronics', r'electronics?|electrical appliances?|consumer electronics|semiconductors?|gadgets?'),
    ('fulfillment and logistics', r'3pl|third.party logistics|fulfil[l]?ment|warehousing|order picking|pick and pack|contract packaging|e-?fulfil[l]?ment'),
    ('beverages', r'beverages?|drinks?|juices?|bottled water|soft drinks?|breweries|brewery|coffee roasters?|tea'),
    ('food', r'foods?|snacks?|bakery|confectionery|dairy|meat|frozen|groceries|grocery|spices|noodles|biscuits?|chocolates?'),
    ('fmcg', r'fmcg|fast.moving consumer goods|consumer goods'),
    ('textile', r'textiles?|garments?|apparel|fabrics?|clothing'),
    ('ecommerce', r'e-?commerce|online store|online shop|d2c|direct.to.consumer|webshop'),
    ('retail', r'retail(?:er|ers|ing)?|supermarkets?|hypermarkets?|department stores?|stores'),
)
MANUFACTURING = r'(?:manufactur\w*|produc\w*|process\w*)'
CONSUMING_LABELS = {'cosmetics', 'pharmaceutical', 'electronics', 'beverages', 'food', 'fmcg', 'textile'}


def industry_scores(text):
    """How many times each industry's keywords appear on the page."""
    return Counter({label: len(re.findall(r'(?<![a-z0-9])(?:' + words + r')(?![a-z0-9])', text)) for label, words in INDUSTRY_KEYWORDS
                    if re.search(r'(?<![a-z0-9])(?:' + words + r')(?![a-z0-9])', text)})


def best_industry(scores):
    """Label with the strongest evidence, or ''. Ties go to the order of INDUSTRY_KEYWORDS."""
    if not scores:
        return ''
    top = max(scores.values())
    return next(label for label, _ in INDUSTRY_KEYWORDS if scores.get(label) == top)


def from_evidence(source, *, international=False):
    fields = source.fields
    name = str(fields.get('company', '')).strip()
    if fields.get('page_exclusion'):
        raise ValueError('Directory or listing page, not a single company: '+str(fields['page_exclusion']))
    if source.kind == 'search' or name.lower() in ('home', 'welcome', 'about us', 'contact us', 'products'):
        raise ValueError('Company identity is not established by retrieved page content')
    if not source.text or not name:
        raise ValueError('Missing company evidence')
    data = Candidate(**{key: fields[key] for key in Candidate.model_fields if key in fields}, website=source.url) if 'website' not in fields else Candidate(**{key: fields[key] for key in Candidate.model_fields if key in fields})
    result = data.model_dump(mode='json')
    text = source.text.lower()
    scores=industry_scores(text)
    best=best_industry(scores)
    allk='|'.join(words for label,words in INDUSTRY_KEYWORDS if label in CONSUMING_LABELS)
    consumers=re.search(r'\b(?:'+allk+r')\s+'+MANUFACTURING+r'\b|\b'+MANUFACTURING+r'\s+(?:of\s+)?(?:'+allk+r')\b',text)
    packaging=re.search(r'(packaging|carton|boxes).{0,40}(manufactur|supplier)|(?:manufactur|supplier).{0,40}(packaging|carton|boxes)',text)
    result['industry'] = best if (best and (consumers or best in {'fulfillment and logistics','ecommerce','retail'} or scores[best]>=2)) else ''
    if international:
        subject = r'(?:corrugated|cardboard|packaging|cartons?|boxes)'
        # Box makers and packaging suppliers sell what a buyer would buy. Rule them out before any role pattern.
        seller = re.search(rf'\b(?:we|company|factory|mill)\b[^.!?]{{0,30}}\b(?:manufactur\w*|produc\w*|print\w*|supply|supplies)\b[^.!?]{{0,40}}\b{subject}\b'
                           rf'|\b(?:manufacturers?|producers?|suppliers?|makers?)\b[^.!?]{{0,20}}\b(?:of|and)\b[^.!?]{{0,40}}\b{subject}\b', text)
        if seller and not consumers:raise ValueError('Packaging supplier/manufacturer only; no supported consumer business evidence')
        commercial = (
            ('Startup bulk buyer', r'(?:startup|start.up|emerging brand)'),
            ('Ecommerce bulk buyer', r'(?:e.commerce|online stores?|direct.to.consumer|d2c)'),
            ('Retail bulk buyer', r'(?:retail(?:er|ers|ing)?|shops?|stores?)'),
            ('Brand bulk buyer', r'(?:consumer brand|product brand|our brand)'),
        )
        bulk = r'(?:bulk|wholesale|large.volume|high.volume|monthly|thousands? of|procure(?:ment|s|d)?|purchase orders?)'
        for label, role in commercial:
            match = re.search(rf'\b{role}\b[^.!?]{{0,100}}\b{subject}\b[^.!?]{{0,100}}\b{bulk}\b|\b{bulk}\b[^.!?]{{0,100}}\b{subject}\b[^.!?]{{0,100}}\b{role}\b', text)
            if match:
                result.update(industry=result['industry'] or 'Commercial packaging buyer', buyer_type=label,
                              relevance='Page suggests a bulk packaging use; purchasing intent and quantity unverified',
                              confidence=55, demand_excerpt=source.text[match.start():match.end()])
                return result
        if best=='fulfillment and logistics' and scores[best]>=2:
            match=re.search(INDUSTRY_KEYWORDS[3][1],text)
            result.update(industry='fulfillment and logistics', buyer_type='3PL fulfillment center', relevance='Operations suggest packaging demand; purchasing intent unverified',
                          confidence=50, demand_excerpt=source.text[match.start():match.end()])
            return result
        roles = (
            ('Packaging importer', r'import(?:er|ers|ing|s)?'),
            ('Packaging distributor', r'distribut(?:or|ors|ion|e|es)'),
            ('Packaging wholesaler', r'wholesal(?:er|ers|e)'),
        )
        for label, role in roles:
            match = re.search(rf'\b{role}\b[^.!?]{{0,55}}\b{subject}\b|\b{subject}\b[^.!?]{{0,55}}\b{role}\b', text)
            if match:
                result.update(industry=result['industry'] or 'Packaging trade', buyer_type=label, relevance='Page text suggests a packaging trade role; purchasing intent unverified',
                              confidence=70, demand_excerpt=source.text[match.start():match.end()])
                return result
        fulfillment = re.search(r'\b(?:fulfil[l]?ment|third.party logistics|contract packaging)\b', text)
        if consumers or fulfillment:
            match = consumers or fulfillment
            result.update(industry=result['industry'] or 'fulfillment and logistics', buyer_type='3PL fulfillment center' if fulfillment and not consumers else 'Potential end buyer', relevance='Operations suggest packaging demand; purchasing intent unverified',
                          confidence=50, demand_excerpt=source.text[match.start():match.end()])
            return result
        raise ValueError('No packaging trade role or likely end-buyer operations supported by the page')
    if packaging and not consumers:raise ValueError('Packaging supplier/manufacturer only; no supported consumer business evidence')
    result['buyer_type']='Potential packaging consumer' if consumers else 'Uncertain business; Admin review required'
    result['relevance']='Industry-supported potential interest; purchasing intent unverified' if consumers else 'Insufficient evidence of packaging consumption'
    return result
