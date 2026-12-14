"""Explicit private Cloudinary archive and restore for accepted local trade files."""
import argparse
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import time
from urllib.parse import unquote, urlsplit

import httpx
from dotenv import load_dotenv

from core.db import connection, database_path
from core.settings import providers_disabled

MAX_BYTES = 20 * 1024 * 1024
ROOTS = {'files', 'catalog-sources', 'stock-attachments'}
EXTENSIONS = {'.csv', '.xlsx', '.pdf', '.docx', '.txt', '.png', '.jpg', '.jpeg', '.webp'}


def credentials(values):
    url = values.get('CLOUDINARY_URL')
    if url:
        parsed = urlsplit(url)
        if (parsed.scheme != 'cloudinary' or parsed.path or parsed.query or parsed.fragment
                or parsed.port is not None):
            raise ValueError('Use a Cloudinary URL containing only key, secret, and cloud name')
        cloud = parsed.hostname or ''
        key = unquote(parsed.username or '')
        secret = unquote(parsed.password or '')
    else:
        cloud = values.get('CLOUDINARY_CLOUD_NAME') or values.get('cloudinary_cloud_name') or ''
        key = values.get('CLOUDINARY_API_KEY') or values.get('cloudinary_api_key') or ''
        secret = values.get('CLOUDINARY_API_SECRET') or ''
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', cloud) or not key or not secret:
        raise ValueError('Cloudinary cloud name, API key and API secret are required')
    return cloud, key, secret


def local_file(relative_name):
    relative = PurePosixPath(relative_name)
    if (relative.is_absolute() or len(relative.parts) < 2 or relative.parts[0] not in ROOTS
            or '..' in relative.parts or '\\' in relative_name or ':' in relative_name
            or relative.suffix.lower() not in EXTENSIONS):
        raise ValueError('Choose an allowed document path relative to TRADE_DATA_DIR')
    root = database_path().parent
    target = root.joinpath(*relative.parts)
    if target.resolve() != target or not target.is_relative_to(root):
        raise ValueError('Linked archive paths are not accepted')
    return relative.as_posix(), target


def check_content(local, content):
    extension = local.suffix.lower()
    if extension in {'.png', '.jpg', '.jpeg', '.webp'}:
        valid = (
            content.startswith(b'\x89PNG\r\n\x1a\n') if extension == '.png'
            else content.startswith(b'\xff\xd8\xff') if extension in {'.jpg', '.jpeg'}
            else content.startswith(b'RIFF') and content[8:12] == b'WEBP'
        )
        if not valid:
            raise ValueError('Image signature does not match its extension')
        return
    from agents.supplier_catalog_intake.parsers import check_file
    check_file(local.name, content)


class Archive:
    def __init__(self, http):
        self.http = http
        if providers_disabled():
            raise ValueError('Providers are disabled')
        cloud, self.api_key, self.secret = credentials(os.environ)
        namespace = os.getenv('CLOUDINARY_ARCHIVE_NAMESPACE', '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', namespace):
            raise ValueError('Configure a distinct Cloudinary archive namespace')
        self.namespace = namespace
        self.base = f'https://api.cloudinary.com/v1_1/{cloud}/raw'
        if not database_path().is_file():
            raise ValueError('Initialize the SQLite database first')
        with connection() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS document_archives (
                namespace TEXT NOT NULL, path TEXT NOT NULL, digest TEXT NOT NULL,
                public_id TEXT NOT NULL, size INTEGER NOT NULL, PRIMARY KEY(namespace, path, digest)
            )''')

    def signed(self, values):
        values = {**values, 'timestamp': str(int(time.time()))}
        message = '&'.join(f'{key}={value}' for key, value in sorted(values.items()))
        return {**values, 'api_key': self.api_key,
                'signature': sha256((message + self.secret).encode()).hexdigest()}

    def archive(self, name):
        relative, local = local_file(name)
        with local.open('rb') as source:
            content = source.read(MAX_BYTES + 1)
        if not 0 < len(content) <= MAX_BYTES:
            raise ValueError('Archive file size must be between 1 byte and 20 MiB')
        check_content(local, content)
        digest = sha256(content).hexdigest()
        path_id = sha256(relative.encode()).hexdigest()
        public_id = f'trade-{self.namespace}/{path_id}/{digest}{local.suffix.lower()}'
        with connection() as db:
            if db.execute('SELECT 1 FROM document_archives WHERE namespace=? AND path=? AND digest=?',
                          (self.namespace, relative, digest)).fetchone():
                return digest
        response = self.http.post(self.base + '/upload',
                                  data=self.signed({'public_id': public_id, 'type': 'authenticated', 'overwrite': 'false'}),
                                  files={'file': ('document' + local.suffix.lower(), content)})
        if response.status_code == 409:
            self.download(public_id, len(content), digest)
        else:
            if not response.is_success:
                raise ValueError(f'Cloudinary upload failed (HTTP {response.status_code})')
            metadata = response.json()
            if (metadata.get('type') != 'authenticated' or metadata.get('public_id') != public_id
                    or metadata.get('bytes') != len(content) or metadata.get('resource_type') != 'raw'):
                raise ValueError('Cloudinary upload response did not confirm the expected private asset')
        with connection() as db:
            db.execute('INSERT OR IGNORE INTO document_archives VALUES (?,?,?,?,?)',
                       (self.namespace, relative, digest, public_id, len(content)))
        return digest

    def download(self, public_id, size, digest):
        params = self.signed({'public_id': public_id, 'type': 'authenticated',
                              'expires_at': str(int(time.time()) + 60)})
        with self.http.stream('GET', self.base + '/download', params=params) as response:
            if not response.is_success:
                raise ValueError(f'Cloudinary download failed (HTTP {response.status_code})')
            content = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                content.extend(chunk)
                if len(content) > size or len(content) > MAX_BYTES:
                    raise ValueError('Cloudinary download exceeded its expected size')
        if len(content) != size or sha256(content).hexdigest() != digest:
            raise ValueError('Cloudinary download failed integrity verification')
        return content

    def record(self, relative, digest):
        with connection() as db:
            row = db.execute('SELECT public_id,size FROM document_archives WHERE namespace=? AND path=? AND digest=?',
                             (self.namespace, relative, digest)).fetchone()
        if row is None:
            raise ValueError('No archive record matches that path and digest')
        return row

    def restore(self, name, digest):
        relative, local = local_file(name)
        public_id, size = self.record(relative, digest)
        content = self.download(public_id, size, digest)
        local.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=local.parent, delete=False) as staged:
            temporary = Path(staged.name)
            staged.write(content)
        try:
            # Link publishes a complete file atomically and refuses existing targets.
            os.link(temporary, local)
        finally:
            temporary.unlink()

    def delete(self, name, digest):
        relative, _ = local_file(name)
        public_id, _ = self.record(relative, digest)
        response = self.http.post(self.base + '/destroy',
                                  data=self.signed({'public_id': public_id, 'type': 'authenticated'}))
        if not response.is_success or response.json().get('result') not in {'ok', 'not found'}:
            raise ValueError(f'Cloudinary deletion failed (HTTP {response.status_code})')
        with connection() as db:
            db.execute('DELETE FROM document_archives WHERE namespace=? AND path=? AND digest=?',
                       (self.namespace, relative, digest))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['archive', 'restore', 'delete'])
    parser.add_argument('path')
    parser.add_argument('--digest')
    parser.add_argument('--confirm-delete', action='store_true')
    args = parser.parse_args()
    if args.action != 'archive' and not re.fullmatch(r'[a-f0-9]{64}', args.digest or ''):
        parser.error('Restore and delete require the archived SHA-256 digest')
    if args.action == 'delete' and not args.confirm_delete:
        parser.error('Archive deletion requires --confirm-delete')
    load_dotenv(Path(__file__).resolve().parents[1] / '.env')
    try:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as http:
            archive = Archive(http)
            if args.action == 'archive':
                print(archive.archive(args.path))
            elif args.action == 'restore':
                archive.restore(args.path, args.digest)
            else:
                archive.delete(args.path, args.digest)
    except httpx.HTTPError:
        raise SystemExit('Cloudinary request failed. Check connectivity and retry explicitly.') from None
    except (ValueError, OSError):
        raise SystemExit('Archive operation failed. Check configuration, file, and archive state.') from None


if __name__ == '__main__':
    main()
