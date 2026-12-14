# Cloudinary setup

An optional operator-controlled archive supports explicitly selected accepted
files under `files/`, `catalog-sources/` and `stock-attachments/`. It stores
authenticated raw objects and records their digest, size, path and object ID
in SQLite. Source files and current app downloads remain on the local volume
and use existing authorization. This release does not switch portal uploads
or the public product image pipeline to Cloudinary.

Set backend-only `CLOUDINARY_URL` or `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY` and `CLOUDINARY_API_SECRET`. Set a unique `CLOUDINARY_ARCHIVE_NAMESPACE`. Once
quota and isolated credentials are approved, run from backend/:

```sh
.venv/bin/python -m core.document_archive archive catalog-sources/fixture.csv
.venv/bin/python -m core.document_archive restore catalog-sources/fixture.csv --digest SHA256
.venv/bin/python -m core.document_archive delete catalog-sources/fixture.csv --digest SHA256 --confirm-delete
```

Use a separate QA data directory and staged synthetic accepted file. Move the
fixture to a secure temporary location before testing restore, which refuses
to overwrite files. Verify authenticated access, unsigned denial, download
digest, failed upload behavior, provider-side cleanup and preservation of
local files. The operator tool validates file size and document/image signatures. Existing upload policy and malware scanning remain required. Keep credentials
and signed URLs off frontend responses, logs and public links.

Mock contract and free-plan live verification passed for explicitly archived synthetic assets. Four live fixtures covered catalog CSV, product PNG, quotation text and supplier document text. Each unsigned request returned HTTP 401. Authenticated restores matched the original bytes and all four objects were deleted. Production document paths remain local and are controlled by application permissions.
[Cloudinary media access documentation](https://cloudinary.com/documentation/control_access_to_media)
