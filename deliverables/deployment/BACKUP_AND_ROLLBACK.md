# Backup and rollback

Take an SQLite Online Backup API snapshot and a matching private-file backup
before cutover. Stop both application services and workers before taking the
file snapshot that accompanies the database. Run from repository root:

```sh
sqlite3 -readonly /srv/cardboard/data/trade.db ".backup /secure/backups/trade.db"
sqlite3 -readonly /secure/backups/trade.db 'PRAGMA integrity_check; PRAGMA foreign_key_check;'
```

Protect the backup destination, retain several generations and verify
`PRAGMA integrity_check` and `PRAGMA foreign_key_check`. Record the release
and backup identity. Where Cloudinary is used, preserve its SQLite manifest and
the matching namespace. Deletion requires separate operator approval.

For rollback stop both services and workers. Preserve a snapshot of the failed
release. Restore the last verified database and matching files to a new
directory and select the previous app image pair. Verify ownership, database
identity, migration compatibility, readiness, sign-in and a private document
download before opening traffic. A restore loses writes after the backup.
Agree the recovery window and responsibility before production.
