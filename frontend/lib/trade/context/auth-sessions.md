# Console sign-in and sessions

> Last verified against code: 2026-12-06

## Purpose
Only known staff can open the console. This part checks passwords, keeps a session cookie, and locks an account after too many wrong tries. The four internal roles are Super Admin, Supplier Manager, Sales and Finance.

The shared sign-in form uses the account type in the private access link. Staff, supplier and buyer accounts keep separate credentials and sessions. The website does not advertise sign-in. A Manager invites buyers from Buyer Conversations, and existing accounts continue to use their private sign-in link. Signed-in staff land on the console dashboard for Super Admin, supplier access for Supplier Manager, Buyers for Sales and Inventory for Finance. Suppliers land on their dashboard and buyers on their RFQ page. The old console and supplier sign-in URLs redirect to the shared form with the correct account type selected.

## How it works, step by step
1. The login page calls `login(email, password)` in `auth.ts`.
2. `login` provisions only the first Super Admin when credentials were explicitly configured and the users table is empty (`ensureConsoleAdmin`).
3. It lowercases the email and builds a key from the email and the client address. The address comes from `client-ip.ts`: it is read from `x-forwarded-for` only when env `TRUSTED_PROXY_HOPS` is a positive number (it then takes the entry that many hops from the right). Otherwise it is `unknown`, because a visitor can fake that header. It deletes `login_attempts` rows older than 24 hours. If that key is locked (`locked_until` in the future), it returns null at once. Because the address is part of the key, a stranger cannot lock the real admin out from another address.
4. It also applies a per-email slow-down (see below). It looks up an active user. If there is no such user it still checks the password against a fixed dummy hash, so a missing account takes as long as a wrong password. It checks the password with `verifyPassword` (scrypt hash, salt stored as `salt:hash`).
5. On a wrong password, it adds one to the failure count. At 5 failures it locks that email and address for 15 minutes.
6. On success, it deletes the failure row. It creates a random 48-character token, saves its sha256 hash in `sessions` (the raw token only goes into the cookie) with an expiry 12 hours away, and sets the `cp_session` cookie. It returns the saved staff role to select the landing page.
7. Every page calls `requireUser()`. It reads the cookie, hashes it, joins `sessions` and `users`, and checks the expiry and `active = 1`. No match means a redirect to `/console/login`.
8. `requireUser(capability)` redirects any role without that capability to `/console?denied=1`. Role changes clear the affected account sessions.
9. `logout()` deletes the session row and the cookie. The route `POST /api/console/logout` calls it.

## Key code
| Where | What |
|---|---|
| `auth.ts:login` | Check password, lockout, create session |
| `auth.ts:currentUser` | Read the cookie and return the user, or null |
| `auth.ts:requireUser` | Page guard, with optional admin check |
| `auth.ts:logout` | End the session |
| `password.ts:hashPassword`, `verifyPassword` | scrypt (32 bytes) with a 16-byte random salt. Compare uses `timingSafeEqual`. |

## Data it reads and writes
Tables `users`, `sessions`, `login_attempts` (created in `db.ts`). The `email` column of `login_attempts` now holds `email|address`. A column `updated_at` was added (added by `db.ts` if missing; old rows are kept until the 24 hour purge). All writes are automatic. The cookie is `httpOnly`, `sameSite: lax`, and `secure` only when `NODE_ENV` is `production`.

## Rules, guards and edge cases
- Session length: 12 hours. Lockout: 5 failures, 15 minutes, per email and address.
- Slow-down: a second row `slow|<email>` in `login_attempts` counts tries per email in a 15 minute window. From the 6th try, every answer waits min(2^(n-5), 8) seconds (1, 2, 4, 8, 8...). It never hard-locks, so nobody can lock the admin out, and rotating addresses does not help a guesser. A good sign-in clears it. Many parallel tries can still be answered at the same time, each after its own wait.
- Session tokens are stored as sha256 hashes. Rows saved before 2026-12-01 hold the raw token and no longer match, so those users sign in again. Nothing was deleted.
- The backend checks the same cookie through `backend/core/auth.py` (`session_user`), which hashes it the same way.
- Old expired session rows are not deleted anywhere I could see. Unclear.
- The backend reads the same `cp_session` cookie. The proxies pass it on, and the backend checks it against the same database.
- `verify_buyer_connection.py` and the `tests/serve_*` / `verify_*_live.py` manual scripts still seed raw tokens. They need updating to hashes before use.
- First-run users and their passwords come from `seed.ts` (see [db-and-seed.md](db-and-seed.md)).

## Tests
No unit tests found. The Playwright scripts in `frontend/scripts/` (for example `regression-browser.mjs`) sign in. Whether they cover lockout is unclear.

## Change notes
- 2026-12-01: Security fixes. Forwarded address trusted only with `TRUSTED_PROXY_HOPS`. Per-email slow-down. Dummy hash for unknown emails. Session tokens stored as sha256. Backend tests in `backend/tests/test_security_hardening.py`.
- 2026-11-25: First write-up.
