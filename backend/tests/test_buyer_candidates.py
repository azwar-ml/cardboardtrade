from types import SimpleNamespace
import pytest
from agents.buyer_discovery.candidates import from_evidence

def test_content_identity_and_fields_survive():
    source = SimpleNamespace(kind='independent', url='https://example.com', text='Acme Foods Lahore Pakistan food cartons', fields={'company':'Acme Foods','website':'https://example.com','city':'Lahore','country':'Pakistan','email':'sales@example.com','products':['carton']})
    result = from_evidence(source)
    assert result['company'] == 'Acme Foods'
    assert result['email'] == 'sales@example.com'
    assert result['city'] == 'Lahore'

def test_generic_identity_rejected():
    with pytest.raises(ValueError):
        from_evidence(SimpleNamespace(kind='independent',url='https://example.com',text='Home',fields={'company':'Home'}))
