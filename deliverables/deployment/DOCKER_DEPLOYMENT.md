# Docker deployment

Run on one Linux host. Fill `deploy/.env`, `backend/.env` and, for first admin
setup, `frontend/.env.local` from their examples. Keep production secrets out
of image layers and public build variables. Use the single-host Compose project.

```sh
docker compose --env-file deploy/.env -f deploy/compose.single-host.yml config --quiet
docker compose --env-file deploy/.env -f deploy/compose.single-host.yml build --pull
docker compose --env-file deploy/.env -f deploy/compose.single-host.yml up -d
docker compose --env-file deploy/.env -f deploy/compose.single-host.yml ps
docker compose --env-file deploy/.env -f deploy/compose.single-host.yml exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').status)"
```

The migration job must exit successfully before API and workers start. Frontend
waits for API readiness. Add `--profile research` only after its operational
scope and schedule are approved. On staging set provider disable to 1 and email
to mock. Keep the API private. Reverse-proxy HTTPS to `127.0.0.1:3000` and
set the public origin in both runtimes. Verify ownership as UID 10001 and stage
test persistence across restart, rollback and restore drills.

Docker and WSL were unavailable locally. Image builds, volume provisioning,
container restart and target TLS remain release acceptance gates.
