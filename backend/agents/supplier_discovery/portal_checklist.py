"""Document rules and review state for the supplier onboarding checklist."""
import datetime as dt
import json


REQUIRED = (
    ('registration', 'Business registration', 'Upload company registration or other proof of the business. Include ownership evidence if requested.'),
    ('tax', 'Tax registration', 'Upload NTN evidence and sales tax registration if applicable.'),
    ('authority', 'Authorized representative', 'Upload proof that the contact can act for this business.'),
    ('facility', 'Pakistani manufacturing facility', 'Upload proof of the factory address and its own production capability.'),
    ('history', 'Two years of operating history', 'Upload dated records showing at least two years in operation.'),
    ('bank', 'Business bank account', 'Upload a bank letter or proof of the account in the business name.'),
)
OPTIONAL = (
    ('certificates', 'Quality or compliance certificates', 'Add applicable certificates and origin or materials evidence if available.'),
    ('specifications', 'Product specifications', 'Add a spec sheet, product photos or an inspection report as a PDF.'),
    ('agreement', 'Signed supplier agreement', 'Upload it when agreed. This is optional at onboarding and can be required before purchasing.'),
)
DOCUMENT_TYPES = {code: title for code, title, _ in (*REQUIRED, *OPTIONAL)}
CHECKLIST_STARTED = 'Onboarding checklist started'
CHECKLIST_SUBMITTED = 'Onboarding checklist submitted'
CHECKLIST_APPROVED = 'Onboarding checklist approved'


def profile_errors(company, today=None):
    if not company:
        return ['Save your company profile.']
    today = today or dt.datetime.now(dt.timezone.utc).date()
    start = company.get('operating_since')
    try:
        started = dt.date.fromisoformat(str(start or ''))
        # Use the last day of February if the two-year cutoff is a leap day.
        cutoff = today.replace(year=today.year - 2, day=28 if today.month == 2 and today.day == 29 else today.day)
    except ValueError:
        return ['Enter the date the business started operating.']
    errors = []
    if started > cutoff:
        errors.append('The business must have operated for at least two years.')
    if not all(str(company.get(key) or '').strip() for key in ('registration', 'tax_registration', 'representative', 'phone')):
        errors.append('Enter the registration number, tax ID, representative and phone.')
    return errors


def checklist_required(conn, vendor_id):
    return bool(conn.execute(
        'SELECT 1 FROM supplier_portal_audit WHERE vendor_id=? AND action=? LIMIT 1',
        (vendor_id, CHECKLIST_STARTED),
    ).fetchone())


def checklist_state(conn, vendor_id, rows):
    company = next((row for row in rows if row['kind'] == 'company'), None)
    documents = {row['natural_key']: row for row in rows if row['kind'] == 'document'}
    checks = []
    blockers = profile_errors(json.loads(company['payload']) if company else None)
    current_revisions = [company['revision_id']] if company else []
    review_ids = []
    for required, group in ((True, REQUIRED), (False, OPTIONAL)):
        for code, label, hint in group:
            row = documents.get('checklist:' + code)
            checks.append({
                'id': code, 'label': label, 'hint': hint, 'required': required,
                'record_id': row['id'] if row else None,
                'revision_id': row['revision_id'] if row else None,
                'decision': row['decision'] if row else None,
                'reason': row['reason'] if row else None,
            })
            if required:
                if not row:
                    blockers.append(f'Upload {label.lower()}.')
                else:
                    current_revisions.append(row['revision_id'])
                    if row['decision'] == 'Approved':
                        review_ids.append(row['review_id'])
                    elif row['decision'] in ('Changes requested', 'Rejected'):
                        blockers.append(f'Replace the file for {label.lower()}.')
    snapshot = ':'.join(str(r) for r in current_revisions)
    latest = conn.execute(
        'SELECT id,detail FROM supplier_portal_audit WHERE vendor_id=? AND action=? ORDER BY id DESC LIMIT 1',
        (vendor_id, CHECKLIST_SUBMITTED),
    ).fetchone()
    submitted = not blockers and bool(latest and latest['detail'] == snapshot)
    documents_approved = len(review_ids) == len(REQUIRED)
    approval = conn.execute(
        'SELECT id,detail FROM supplier_portal_audit WHERE vendor_id=? AND action=? ORDER BY id DESC LIMIT 1',
        (vendor_id, CHECKLIST_APPROVED),
    ).fetchone() if submitted else None
    approved = bool(
        approval and approval['id'] > latest['id'] and approval['detail'] == snapshot
        and documents_approved and company and company['decision'] == 'Approved'
        and company['review_id'] > max(review_ids)
    )
    if approved:
        status = 'Approved'
    elif submitted and company and company['decision'] in ('Changes requested', 'Rejected'):
        status = company['decision']
    else:
        status = 'Pending review' if submitted else 'Ready to submit' if not blockers else 'Incomplete'
    return {
        'required': checklist_required(conn, vendor_id),
        'status': status, 'submitted': submitted, 'approved': approved,
        'documents_approved': documents_approved, 'blockers': blockers,
        'documents': checks, 'company_reason': company['reason'] if company else None,
        'snapshot': snapshot,
    }
