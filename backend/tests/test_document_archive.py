from hashlib import sha256
import sqlite3

import httpx
import pytest

from core.document_archive import Archive, local_file


def test_private_archive_restore_and_cleanup(tmp_path, monkeypatch):
    monkeypatch.delenv('CLOUDINARY_URL', raising=False)
    for name, value in {'TRADE_DATA_DIR': str(tmp_path), 'CARDBOARD_DISABLE_PROVIDERS': '0',
                        'CLOUDINARY_CLOUD_NAME': 'fixture', 'CLOUDINARY_ARCHIVE_NAMESPACE': 'qa',
                        'CLOUDINARY_API_KEY': 'fixture-key', 'CLOUDINARY_API_SECRET': 'fixture-secret'}.items():
        monkeypatch.setenv(name, value)
    sqlite3.connect(tmp_path / 'trade.db').close()
    local = tmp_path / 'files' / 'fixture.pdf'
    local.parent.mkdir()
    content = b'%PDF-1.7\nSynthetic fixture'
    local.write_bytes(content)
    digest = sha256(content).hexdigest()
    public_id = f"trade-qa/{sha256(b'files/fixture.pdf').hexdigest()}/{digest}.pdf"
    actions = []

    def handle(request):
        action = request.url.path.rsplit('/', 1)[-1]
        actions.append(action)
        if action == 'upload':
            assert b'authenticated' in request.content and content in request.content
            return httpx.Response(200, json={'public_id': public_id, 'type': 'authenticated',
                                             'resource_type': 'raw', 'bytes': len(content)})
        if action == 'download':
            assert request.url.params['public_id'] == public_id
            assert request.url.params['type'] == 'authenticated'
            assert int(request.url.params['expires_at']) > int(request.url.params['timestamp'])
            return httpx.Response(200, content=content)
        assert action == 'destroy'
        return httpx.Response(200, json={'result': 'ok'})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        archive = Archive(client)
        wrong_format = local.with_suffix('.png')
        wrong_format.write_bytes(content)
        with pytest.raises(ValueError, match='signature'):
            archive.archive('files/fixture.png')
        assert archive.archive('files/fixture.pdf') == digest
        assert archive.archive('files/fixture.pdf') == digest
        with pytest.raises(ValueError, match='allowed'):
            local_file('files/../trade.db')
        local.unlink()
        archive.restore('files/fixture.pdf', digest)
        assert local.read_bytes() == content
        with pytest.raises(FileExistsError):
            archive.restore('files/fixture.pdf', digest)
        archive.delete('files/fixture.pdf', digest)
        with pytest.raises(ValueError, match='No archive'):
            archive.record('files/fixture.pdf', digest)
        assert local.read_bytes() == content
    assert actions == ['upload', 'download', 'download', 'destroy']

    monkeypatch.setenv('CARDBOARD_DISABLE_PROVIDERS', '1')
    with pytest.raises(ValueError, match='disabled'):
        Archive(None)


def test_cloudinary_url_uses_one_complete_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('CARDBOARD_DISABLE_PROVIDERS', '0')
    monkeypatch.setenv('CLOUDINARY_ARCHIVE_NAMESPACE', 'qa')
    monkeypatch.setenv('CLOUDINARY_URL', 'cloudinary://test-key:test%3Asecret@fixture')
    sqlite3.connect(tmp_path / 'trade.db').close()
    archive = Archive(None)
    assert archive.base == 'https://api.cloudinary.com/v1_1/fixture/raw'
    assert archive.api_key == 'test-key' and archive.secret == 'test:secret'
    monkeypatch.setenv('CLOUDINARY_URL', 'https://test-key:test-secret@fixture')
    with pytest.raises(ValueError, match='Cloudinary URL'):
        Archive(None)
