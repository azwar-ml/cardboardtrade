# Supplier Stock Monitor — Resend mail and webhooks

> Last verified against code: 2026-11-29

## Purpose
Resend is the outside email service. This part sends enquiries through it (or to a local test folder), receives supplier replies, and learns about delivery results through a webhook.

## How it works, step by step
**Sending**
1. An approved enquiry is turned into an email by `mail.content`. It adds a reference code (like `CPST-...`) to the bottom of the body and sets a `Message-ID` and an `X-Cardboard-Thread` header, so replies can be matched later.
2. In mock mode `MockOutbound` writes an `.eml` file. In live mode `ResendOutbound` posts to Resend's fixed address with a stable Idempotency-Key. It uses a 20 second timeout and **zero retries**.
3. Only HTTP 200 or 201 with a valid id counts as accepted. Other results become errors. Network errors and bad answers mean "acceptance uncertain".

**Receiving (webhook)**
1. Resend calls POST `/api/v1/stock-hooks/resend`. This route has no login. It relies on the signature.
2. If `STOCK_WEBHOOK_SECRET` is not set, it returns 503.
3. The signature is checked (see below). A bad signature gives 401.
4. The body must be JSON with a `type` and `data.email_id` (letters, digits, dashes). Otherwise 400.
5. If the same event id was already stored in `stock_delivery_events`, it replies `duplicate` and does nothing.
6. For `email.received`: inbound must be enabled. The module then fetches the full email from Resend (webhooks carry only metadata), runs `communications.ingest`, records the event, and fetches attachments (see attachments.md).
7. For delivery events (`email.sent`, `delivered`, `delivery_delayed`, `bounced`, `complained`, `failed`): the event id is stored, and the matching outgoing message (found by provider id) gets a new status. Bounce, complaint or failure marks the contact "do not contact", sets the request to "Delivery Failed", and cancels unsent follow-ups. Old positive events cannot overwrite a failure status.
8. Free-form drafts do not get their status changed here. Their delivery result is read later from `stock_delivery_events` by `drafts.delivery_evidence`.

## Webhook signature check (`mail.verify_webhook`)
This follows the Svix scheme that Resend uses.
1. It reads three headers: `svix-id`, `svix-timestamp`, `svix-signature`. Missing secret, id or timestamp means failure.
2. The timestamp must be within 5 minutes of now (blocks replays).
3. The secret has its `whsec_` prefix removed and is decoded from base64 to get the key.
4. It computes an HMAC-SHA256 over `id + "." + timestamp + "." + raw body`, base64 encodes it, and compares it in constant time with each `v1,...` value in the header (several are allowed).
5. If none match, it fails with a generic message. On success it returns the event id, which is used to detect duplicates.
The check uses the raw body bytes, so the body must not be changed before this step. `StockBodyLimit` buffers and replays it unchanged (maximum 256 KB; 21 MB for attachment uploads).

## Who sent it? (`authenticated_sender`)
A valid signature proves Resend sent the webhook, not who wrote the email. So the module also checks the sender:
- If Resend gives an `authentication` block, the sender counts as authenticated only if DMARC passes and SPF or DKIM passes.
- Otherwise it looks at the `Authentication-Results` header, but only if `STOCK_TRUSTED_AUTHSERV_ID` is set and the header's server name, DMARC result and `header.from` domain all match.
- If neither works, the result is "not authenticated", and the email is quarantined.

## Matching a reply to a request (`communications.ingest`)
It looks at `In-Reply-To` / `References` ids, the `X-Cardboard-Thread` header, and the `CPST-` code in the text. The reply is trusted only when exactly one request matches **and** the request is open, the sender is the confirmed contact, the email is authenticated, the recipient is our sender or reply-to address, and the supplier is still eligible. Anything else is saved as "Quarantined" and waits for an Admin.

## Key code
| Where | What |
|---|---|
| `mail.py:content` | Builds the outgoing email |
| `mail.py:MockOutbound` / `ResendOutbound` | Local file / Resend API |
| `mail.py:verify_webhook` | Signature check |
| `mail.py:ResendInbound.receive` | Fetches email content from Resend |
| `api.py:webhook` | The webhook route |
| `communications.py:ingest` | Matches and stores replies |

## Data it reads and writes
Writes `stock_messages`, `stock_delivery_events` (id, provider id, kind, hash of payload), `stock_requests`, `stock_contacts` (do_not_contact), `stock_jobs`, `stock_audit`. Webhook writes are automatic. Quarantine release is a human step.

## Rules, guards and edge cases
- Resend host names are fixed in code. Attachment downloads must come from `inbound-cdn.resend.com` over HTTPS with no redirects.
- Inbound replies with a future timestamp (more than 5 minutes ahead) are refused.
- `STOCK_WEBHOOK_SECRET` and `RESEND_API_KEY` are never returned to the browser. `config()` only reports whether they are set.
- Event types not in the status list (for example `email.suppressed`) are stored in the event table but do not change any message.

## Tests
`backend/tests/test_resend_integration.py` covers signatures, malformed events, duplicate events, forged headers, HTML-only mail and quarantine. Webhook timestamp expiry specifically: unclear whether tested.

## Change notes
- 2026-11-25: First written from the code.
