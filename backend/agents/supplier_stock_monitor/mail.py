import base64
import hashlib
import hmac
import html
import json
import os
import re
import time
from email.message import EmailMessage
from .storage import folder, now
from .domain import email
from core.settings import providers_disabled


def resend_key():
    """Process environment only (as before), but blank when CARDBOARD_DISABLE_PROVIDERS=1."""
    return '' if providers_disabled() else os.environ.get('RESEND_API_KEY', '').strip()


def config():
    # No live keys are loaded or exercised in mock mode.
    return {'mode':os.getenv('STOCK_EMAIL_MODE','mock'),
            'from':os.getenv('STOCK_MAIL_FROM','stock@cardboardpackage.com'),
            'reply_to':os.getenv('STOCK_REPLY_TO','stock@cardboardpackage.com'),
            'key_configured':bool(resend_key()),
            'webhook_configured':bool(os.getenv('STOCK_WEBHOOK_SECRET','').strip()),
            'domain_verified':os.getenv('STOCK_RESEND_DOMAIN_VERIFIED')=='true',
            'proposed_reply_to':'stock@inbound.cardboardpackage.com',
            'live_ready':os.getenv('STOCK_ENVIRONMENT')=='production' and os.getenv('STOCK_EMAIL_MODE')=='resend'
             and os.getenv('STOCK_RESEND_DOMAIN_VERIFIED')=='true' and os.getenv('STOCK_LIVE_SEND_AUTHORIZATION')=='authorized'
             and bool(resend_key()),
            'inbound_enabled':os.getenv('STOCK_INBOUND_AUTHORIZED')=='true' and bool(os.getenv('STOCK_WEBHOOK_SECRET'))}


class ProviderError(ValueError):
    """Only locally constructed, credential-free provider diagnostics."""


def failure_reason(exc):
    return str(exc)[:1000] if isinstance(exc,ProviderError) else 'Provider unavailable or dispatch interrupted; reconcile before retry'


def safe_header(value):
    if '\r' in value or '\n' in value:raise ValueError('Email header line breaks are forbidden')
    return value


def disclosure_check(conn,subject,body):
    text=(subject+' '+body).casefold()
    if re.search(r'\b(markup|internal margin|our margin|system prompt|chain.of.thought|supplier ranking|internal quotation)\b',text):
        raise ValueError('Draft contains restricted internal information')
    for row in conn.execute('SELECT name FROM buyers UNION SELECT email FROM contacts'):
        value=str(row[0] or '').strip().casefold()
        if len(value)>4 and value in text:raise ValueError('Draft contains buyer information requiring a separate authorized workflow')


def content(message,token):
    sender=email(config()['from']);recipient=email(message['recipient'])
    subject=safe_header(message['subject'])
    headers={'Message-ID':f'<stock-{message["id"]}@cardboardpackage.com>',
             'X-Cardboard-Thread':token}
    if message.get('reply_to_id'):
        headers['In-Reply-To']=safe_header(message['reply_to_id'])
        headers['References']=safe_header(message['reply_to_id'])
    plain=message['body']+'\n\nReference: '+token
    return {'from':sender,'to':[recipient],'reply_to':email(config()['reply_to']),'subject':subject,'text':plain,
            'html':'<div>'+html.escape(plain).replace('\n','<br>')+'</div>','headers':headers}


class MockOutbound:
    def send(self,message,token):
        payload=content(message,token)
        doc=EmailMessage();doc['From']=payload['from'];doc['To']=payload['to'][0];doc['Subject']=payload['subject'];doc['Reply-To']=payload['reply_to']
        for k,v in payload['headers'].items():doc[k]=v
        doc.set_content(payload['text']);doc.add_alternative(payload['html'],subtype='html')
        name=str(message['id'])+'.eml';target=folder('outbox')/name
        data=doc.as_bytes()
        if not target.exists():
            with target.open('xb') as handle:handle.write(data)
        return {'id':'mock-stock-'+str(message['id']),'status':'Mock Sent','outbox_file':name}


class ResendOutbound:
    def send(self,message,token,live_authorization=None):
        if not config()['live_ready'] or live_authorization!='SEND LIVE':
            raise ValueError('Live delivery disabled: production configuration, verified domain and per-message authorization required')
        payload=content(message,token)
        key='stock-message-'+str(message['id'])+'-'+hashlib.sha256(token.encode()).hexdigest()[:32]
        return self.submit(payload,key,live_authorization)

    def submit(self,payload,idempotency_key,live_authorization):
        if not config()['live_ready'] or live_authorization!='SEND LIVE':
            raise ValueError('Live delivery is disabled')
        import httpx
        # Fixed endpoint, zero retries; durable DB reservation precedes this call.
        try:
            with httpx.Client(timeout=20) as api:
                response=api.post('https://api.resend.com/emails',headers={'Authorization':'Bearer '+resend_key(),
                  'Idempotency-Key':idempotency_key},json=payload)
        except httpx.RequestError as exc:
            raise ProviderError('Resend network failure ('+type(exc).__name__+'); acceptance uncertain, reconcile before retry') from None
        if response.status_code not in (200,201):
            error=ProviderError(f'Resend HTTP {response.status_code}; no automatic retry. Operator reconciliation required')
            error.definite_rejection=response.status_code in (400,401,403,404,413,422,429)
            raise error
        try:identifier=response.json().get('id')
        except (ValueError,AttributeError):raise ProviderError('Resend response is not valid JSON; reconcile before retry') from None
        if not isinstance(identifier,str) or not re.fullmatch(r'[A-Za-z0-9-]{1,100}',identifier):
            raise ProviderError('Resend response missing valid provider identifier; reconcile before retry')
        return {'id':identifier,'status':'Sent','outbox_file':None}


def verify_webhook(raw,headers,secret=None,at=None):
    secret=secret or os.getenv('STOCK_WEBHOOK_SECRET','')
    identifier=headers.get('svix-id','');stamp=headers.get('svix-timestamp','');signature=headers.get('svix-signature','')
    if not secret or not identifier or not stamp:raise ValueError('Webhook signature required')
    try:
        if abs((at or time.time())-int(stamp))>300:raise ValueError('Webhook timestamp expired')
        key=base64.b64decode(secret.removeprefix('whsec_'),validate=True)
    except (TypeError,ValueError):raise ValueError('Webhook authentication failed')
    expected=base64.b64encode(hmac.new(key,identifier.encode()+b'.'+stamp.encode()+b'.'+raw,hashlib.sha256).digest()).decode()
    if not any(hmac.compare_digest(expected,s.split(',',1)[-1]) for s in signature.split() if s.startswith('v1,')):
        raise ValueError('Webhook authentication failed')
    return identifier


class ResendInbound:
    """Signed events carry metadata; content must be fetched separately after authorization."""
    def receive(self,event):
        if not config()['inbound_enabled']:raise ValueError('Live inbound is disabled')
        identifier=event.get('data',{}).get('email_id','')
        if not isinstance(identifier,str) or not re.fullmatch(r'[A-Za-z0-9-]{1,100}',identifier):raise ProviderError('Invalid provider email ID')
        import httpx
        with httpx.Client(timeout=20) as api:
            try:response=api.get('https://api.resend.com/emails/receiving/'+identifier,params={'html_format':'cid'},
                                headers={'Authorization':'Bearer '+resend_key()})
            except httpx.RequestError as exc:raise ProviderError('Inbound retrieval network failure ('+type(exc).__name__+')') from None
        if response.status_code!=200:raise ProviderError(f'Inbound content retrieval HTTP {response.status_code}')
        try:data=response.json()
        except ValueError:raise ProviderError('Invalid inbound provider JSON') from None
        if not isinstance(data,dict) or not isinstance(data.get('from'),str):raise ProviderError('Invalid inbound provider response')
        raw_headers=data.get('headers') or {}
        if not isinstance(raw_headers,(dict,list)) or (isinstance(raw_headers,list) and not all(isinstance(h,dict) for h in raw_headers)):
            raise ProviderError('Invalid inbound message headers')
        headers={str(h.get('name','')).lower():h.get('value','') for h in raw_headers} if isinstance(raw_headers,list) else {str(k).lower():v for k,v in raw_headers.items()}
        recipients=data.get('to') or []
        if not isinstance(recipients,list):raise ProviderError('Invalid inbound recipients')
        addresses=[email(value) for value in recipients]
        allowed={email(config()['from']),email(config()['reply_to'])}
        recipient=next((value for value in addresses if value in allowed),addresses[0] if addresses else '')
        return {'source_id':'resend:'+identifier,'sender':data['from'],'recipient':recipient,
                'subject':data.get('subject') or '','body':data.get('text') or '','html':data.get('html') or None,
                'source_at':data.get('created_at'),
                'in_reply_to':headers.get('in-reply-to'),'references':headers.get('references'),
                'thread_token':headers.get('x-cardboard-thread'),'authenticated':authenticated_sender(headers,data['from'],data.get('authentication'))}

    def attachments(self,identifier,limit):
        """Fetch only supported files from Resend's fixed API/CDN, without retries."""
        if not config()['inbound_enabled']:raise ProviderError('Live inbound is disabled')
        if not re.fullmatch(r'[A-Za-z0-9-]{1,100}',identifier):raise ProviderError('Invalid provider email ID')
        import httpx
        from urllib.parse import urlsplit
        from .domain import timestamp
        records=[]
        try:
            with httpx.Client(timeout=20,follow_redirects=False) as api:
                response=api.get('https://api.resend.com/emails/receiving/'+identifier+'/attachments',
                                headers={'Authorization':'Bearer '+resend_key()})
                if response.status_code!=200:raise ProviderError(f'Attachment metadata retrieval HTTP {response.status_code}')
                payload=response.json()
                if not isinstance(payload,dict) or not isinstance(payload.get('data'),list) or payload.get('has_more'):
                    raise ProviderError('Incomplete attachment listing; manual review required')
                if len(payload['data'])>20:raise ProviderError('Too many attachment records; manual review required')
                supported=[]
                for item in payload['data']:
                    if not isinstance(item,dict):raise ProviderError('Invalid attachment metadata')
                    name=str(item.get('filename') or '')
                    if not name.lower().endswith(('.csv','.xlsx','.pdf')):
                        if item.get('content_disposition')=='inline':continue
                        raise ProviderError('Unsupported provider attachment; request a CSV, XLSX or PDF source')
                    supported.append(item)
                if len(supported)>4:raise ProviderError('Maximum four supported attachments per reply')
                for item in supported:
                    url=item.get('download_url') or ''
                    parsed=urlsplit(url)
                    if (parsed.scheme!='https' or parsed.hostname!='inbound-cdn.resend.com' or parsed.port not in (None,443)
                            or parsed.username or parsed.password or parsed.fragment):
                        raise ProviderError('Untrusted attachment download URL rejected')
                    if item.get('expires_at') and timestamp(item['expires_at'])<=timestamp(now()):
                        raise ProviderError('Attachment download URL expired; explicitly retrieve again for a fresh URL')
                    size=item.get('size')
                    if not isinstance(size,int) or isinstance(size,bool) or size<0 or size>limit:
                        raise ProviderError('Attachment exceeds configured limit or has invalid size metadata')
                    # Never send API credentials to the download host or follow redirects.
                    with api.stream('GET',url) as download:
                        if download.status_code!=200:raise ProviderError(f'Attachment download HTTP {download.status_code}')
                        content=bytearray()
                        for block in download.iter_bytes():
                            content.extend(block)
                            if len(content)>limit:raise ProviderError('Attachment download exceeds configured limit')
                    if len(content)!=size:raise ProviderError('Attachment size differs from provider metadata')
                    records.append({'name':name,'data':bytes(content),'provider_attachment_id':str(item.get('id') or '')[:100]})
        except httpx.RequestError as exc:raise ProviderError('Attachment retrieval network failure ('+type(exc).__name__+')') from None
        except (TypeError,ValueError) as exc:
            if isinstance(exc,ProviderError):raise
            raise ProviderError('Invalid provider attachment metadata') from None
        return records


def authenticated_sender(headers,sender,authentication=None):
    # A signed webhook authenticates Resend, not the person in From.
    # Fail closed unless the operator has configured the trusted receiver's authserv-id.
    # Resend's API-level authentication is computed by its receiving server,
    # rather than copied from potentially forged message headers.
    if authentication is not None:
        return bool(isinstance(authentication,dict) and authentication.get('dmarc')=='pass'
                    and any(authentication.get(field)=='pass' for field in ('spf','dkim')))
    trusted=os.getenv('STOCK_TRUSTED_AUTHSERV_ID','').strip().lower()
    result=str(headers.get('authentication-results','')).lower()
    domain=email(sender).split('@')[-1]
    return bool(trusted and result.split(';',1)[0].strip()==trusted and re.search(r'\bdmarc=pass\b',result)
                and re.search(r'\bheader\.from='+re.escape(domain)+r'(?:\s|;|$)',result))
