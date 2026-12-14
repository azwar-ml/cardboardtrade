# Installation guide

From the checked-out release root on Linux, configure private environment files
from their examples. Set the same absolute data path on both services and run
the initializer once while the services are stopped.

```sh
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install --require-hashes -r backend/requirements-lock.txt
export TRADE_DATA_DIR=/srv/cardboard/data
export CARDBOARD_DISABLE_PROVIDERS=1 STOCK_EMAIL_MODE=mock
(cd backend && .venv/bin/python -m core.initialize)
(cd frontend && npm ci && npm run build)
```

Start these under separate managed services using the same absolute data path,
secrets in protected environment files and a shared deployment identity.

```sh
# API process
cd backend
CARDBOARD_RUN_MIGRATIONS=0 HOST=127.0.0.1 PORT=8000 .venv/bin/python run.py
# In a separate service from the repository root
cd frontend
BACKEND_URL=http://127.0.0.1:8000 npm start -- -H 127.0.0.1 -p 3000
```

Check `/livez`, `/readyz`, `/health`, the frontend sign-in and the correct
database identity before enabling user access. For private QA also set
`CARDBOARD_WORKERS=none` and `CARDBOARD_RUN_RECOVERY=0` on the backend.
