import base64
import hashlib
import io
import re
import zipfile

from fastapi import HTTPException

MAX_FILE = 5 * 1024 * 1024
MAX_TOTAL = 15 * 1024 * 1024
MAX_COUNT = 10
TYPES = {
    'pdf': 'application/pdf', 'xls': 'application/vnd.ms-excel',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'txt': 'text/plain', 'csv': 'text/csv', 'png': 'image/png',
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
}


def validate(filename, data):
    if not filename or not re.fullmatch(r'[\w .()\-]{1,150}', filename) or filename != filename.strip():
        raise HTTPException(422, 'Use a plain filename with an allowed extension')
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if extension not in TYPES:
        raise HTTPException(422, 'File type is not allowed')
    if not data or len(data) > MAX_FILE:
        raise HTTPException(413, 'Each attachment must be between 1 byte and 5 MiB')
    signatures = {'pdf': b'%PDF-', 'xls': bytes.fromhex('d0cf11e0a1b11ae1'),
                  'png': bytes.fromhex('89504e470d0a1a0a'), 'jpg': bytes.fromhex('ffd8ff'),
                  'jpeg': bytes.fromhex('ffd8ff')}
    if extension in signatures:
        valid = data.startswith(signatures[extension])
    elif extension in ('xlsx', 'docx'):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
                main = 'xl/workbook.xml' if extension == 'xlsx' else 'word/document.xml'
                valid = {'[Content_Types].xml', main} <= names
        except (zipfile.BadZipFile, ValueError, NotImplementedError):
            valid = False
    else:
        try:
            valid = all(ord(char) >= 32 or char in '\t\r\n' for char in data.decode('utf-8-sig'))
        except UnicodeError:
            valid = False
    if not valid:
        raise HTTPException(422, 'File contents do not match the declared extension')
    return TYPES[extension]


def verified_bytes(conn, draft_id, attachment):
    row = conn.execute("""SELECT b.content FROM email_draft_attachments a
        JOIN email_draft_attachment_bytes b ON b.storage_reference=a.storage_reference
        WHERE a.id=? AND a.message_id=?""", (attachment['id'], draft_id)).fetchone()
    if not row:
        raise HTTPException(422, 'Remove or replace unresolved attachments before approval or sending')
    data = row['content']
    if len(data) != attachment['size'] or hashlib.sha256(data).hexdigest() != attachment['content_hash']:
        raise HTTPException(409, 'Attachment integrity check failed. Remove and upload the file again.')
    return data


def provider_attachments(conn, draft_id, attachments, encode=False):
    if len(attachments) > MAX_COUNT or sum(item['size'] for item in attachments) > MAX_TOTAL:
        raise HTTPException(413, 'Attachments exceed the draft limits')
    result = []
    for item in attachments:
        data = verified_bytes(conn, draft_id, item)
        if encode:
            result.append({'filename': item['filename'], 'content_type': item['media_type'],
                           'content': base64.b64encode(data).decode('ascii')})
    return result
