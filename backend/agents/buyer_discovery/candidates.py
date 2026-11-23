"""Validate retrieved identities; never derive business names from domains."""
from pydantic import BaseModel, Field, HttpUrl
import re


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


def from_evidence(source):
    fields = source.fields
    name = str(fields.get('company', '')).strip()
    if source.kind == 'search' or name.lower() in ('home', 'welcome', 'about us', 'contact us', 'products'):
        raise ValueError('Company identity is not established by retrieved page content')
    if not source.text or not name:
        raise ValueError('Missing company evidence')
    data = Candidate(**{key: fields[key] for key in Candidate.model_fields if key in fields}, website=source.url) if 'website' not in fields else Candidate(**{key: fields[key] for key in Candidate.model_fields if key in fields})
    result = data.model_dump(mode='json')
    text = source.text.lower()
    industry=r'(?:food|beverages?|pharmaceuticals?|textiles?|electronics|consumer goods|fmcg)'
    consumers=re.search(r'\b'+industry+r'\s+(?:manufactur\w*|produc\w*|process\w*)\b|\b(?:manufactur\w*|produc\w*|process\w*)\s+(?:of\s+)?'+industry+r'\b',text)
    packaging=re.search(r'(packaging|carton|boxes).{0,40}(manufactur|supplier)|(?:manufactur|supplier).{0,40}(packaging|carton|boxes)',text)
    if packaging and not consumers:raise ValueError('Packaging supplier/manufacturer only; no supported consumer business evidence')
    classified_text=consumers.group(0) if consumers else ''
    result['industry'] = next((label for token,label in (('food','food'),('fmcg','fmcg'),('beverage','beverages'),('pharmaceutical','pharmaceutical'),('textile','textile'),('electronics','electronics'),('consumer goods','consumer goods')) if token in classified_text), '')
    result['buyer_type']='Potential packaging consumer' if consumers else 'Uncertain business; Admin review required'
    result['relevance']='Industry-supported potential interest; purchasing intent unverified' if consumers else 'Insufficient evidence of packaging consumption'
    return result
