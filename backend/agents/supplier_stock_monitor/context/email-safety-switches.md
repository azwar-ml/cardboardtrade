# Supplier Stock Monitor — Email safety switches

> Last verified against code: 2026-11-29

## Purpose
Real email to suppliers can harm the business if sent by mistake. This part explains every switch that must line up before the system sends a real email through Resend. By default, nothing real is sent.

## How it works, step by step
1. `mail.config()` reads the environment each time it is called. It builds a `live_ready` flag.
2. `live_ready` is true only when **all five** of these are true:
   - `STOCK_ENVIRONMENT` is exactly `production`
   - `STOCK_EMAIL_MODE` is exactly `resend`
   - `STOCK_RESEND_DOMAIN_VERIFIED` is exactly `true`
   - `STOCK_LIVE_SEND_AUTHORIZATION` is exactly `authorized`
   - `RESEND_API_KEY` is not empty
3. Even when `live_ready` is true, each single send also needs the typed phrase `SEND LIVE` from the Admin.
4. `STOCK_EMAIL_MODE` defaults to `mock`. In mock mode, an approved enquiry is written as a `.eml` file in `outbox/stock-monitor/` and the message status becomes "Mock Sent". No network call is made.
5. Inbound email has its own switch: `inbound_enabled` is true only when `STOCK_INBOUND_AUTHORIZED` is `true` **and** `STOCK_WEBHOOK_SECRET` is set.

## The guards, in the order a stock enquiry meets them
For `communications.dispatch` (route POST `/api/v1/stock/messages/{id}/review` with action `dispatch`):
1. The message must be an outgoing enquiry, status "Approved", approved by an individual Admin.
2. The version number sent by the screen must match the draft (stale screens are refused).
3. The request must still be open. The supplier and contact must still pass `eligibility` (see stock-requests-policies.md).
4. Follow-ups are refused if the supplier already replied. The recipient must equal the confirmed contact.
5. `disclosure_check` runs again (see below).
6. The supplier contact-frequency limit (default 7 days) blocks a new first enquiry.
7. The daily limit (`daily_limit` setting, default 10) counts messages sent or being sent today.
8. If mode is **not** `mock`: `live_ready` must be true **and** the typed `live_authorization` must be `SEND LIVE`. Otherwise it stops with "Live delivery remains disabled".
9. If mode is not `mock`, a draft that contains a price or amount is refused here. Priced offers must go through the quote draft workflow.
10. `operations.enforce_action('commercial_outbound', ...)` is called. This is a separate policy check owned by the Operations module (its rules are not described here).
11. The message is marked "Dispatching" in the database **before** any send. Then `ResendOutbound.send` checks `live_ready` and `SEND LIVE` a second time, and `submit` checks them a third time.

For free-form drafts (route POST `/api/v1/stock/drafts/{id}/approvals`, action `send`):
- The confirmation text must be `SEND LIVE`.
- The draft must have an Approved approval for the exact revision (the content hash must match).
- The Operations `commercial_outbound` check runs.
- `live_ready` must be true, or the route returns 503.
- Fewer than 10 submissions in the last 24 hours (fixed number, not a setting).
- `ResendOutbound.submit` checks `live_ready` and `SEND LIVE` again.
- There is no mock path here. In mock mode (the default) a draft cannot be sent.

## Other guards
- **Dry-run monitoring:** the monitoring cycle only makes drafts. Its own result message says "No email was sent."
- **Provider ready:** `workflow.cycle_scope` treats the provider as ready if mode is `mock` or `live_ready` is true. If not ready, the cycle skips and the dashboard shows "Provider Unavailable".
- **Disclosure check (`mail.disclosure_check`):** blocks drafts that contain words such as markup, internal margin, system prompt, supplier ranking, internal quotation, or any buyer name or contact email stored in the database.
- **Header safety:** line breaks in subjects or headers are refused (`safe_header`).
- **Simulated replies:** POST `/inbound/simulate` works only when mode is `mock`.
- **Failure handling:** if a send fails or times out, the message becomes "Dispatch Uncertain" and the system **never retries on its own**. The Admin must check Resend first. The same Idempotency-Key is used so a deliberate retry cannot double-send.
- **Webhook without inbound switch:** delivery events (sent, delivered, bounced) are accepted whenever the webhook secret is set. Only `email.received` needs `STOCK_INBOUND_AUTHORIZED`.

## Key code
| Where | What |
|---|---|
| `mail.py:config` | Builds `live_ready` and `inbound_enabled` |
| `communications.py:dispatch` | Stock enquiry guards |
| `mail.py:ResendOutbound.send` / `submit` | Last two checks before the network call |
| `drafts.py:approval_action` | Free-form draft guards |
| `workflow.py:cycle_scope` | Provider-ready check for the monitoring cycle |
| `mail.py:disclosure_check` | Blocks internal or buyer data in emails |

## Data it reads and writes
Writes `stock_messages.status` (Dispatching, Mock Sent, Sent, Dispatch Uncertain), `stock_audit`, `email_send_attempts`, `email_approvals`. All sends need a human click; nothing here is automatic.

## Rules, guards and edge cases
- Any value other than the exact strings above (for example `True` or `Production`) counts as off.
- If `STOCK_EMAIL_MODE` is set to something other than `mock` or `resend` (a typo), `dispatch` takes the Resend path and is blocked because `live_ready` needs exactly `resend`. This fails safe.
- `proposed_reply_to` in the config is a fixed value, only for display.
- The Resend endpoint address is hard-coded in `mail.py` and cannot be changed by settings.

## Tests
`test_resend_integration.py` (config keeps secrets private and modes separate; dispatch records error and never resends) and `test_stock_monitor.py` cover this. Whether every single guard above has its own test is unclear.

## Change notes
- 2026-11-25: First written from the code.
