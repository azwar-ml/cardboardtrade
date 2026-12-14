# Technology stack and versions

The clean Windows test environment used CPython 3.12.6, Node.js 24.13.0,
npm 11.6.2, and Next.js 16.4.6 for the baseline. The final lock uses Next.js 16.5.1 and ExcelJS 4.4.0. Docker targets Python 3.12 on Debian Bookworm
and Node.js 24 on Debian Bookworm. Record the final base-image digests in the
deployment record. The backend installs from `backend/requirements-lock.txt`
with hash verification. The development requirements include pytest 9.
The frontend uses `npm ci` and `frontend/package-lock.json`.

LangGraph 1.3.3, checkpoint 4.3.2, SDK 0.4.17 and python-multipart 0.0.34 are
in the deployment lock. The resolved graph uses meteorjson and excludes orjson.
Use the installed Python version and lockfile digest as release evidence.
SQLite, Next.js, FastAPI, Crawlee, Gemini and Resend remain the active stack.
