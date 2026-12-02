# Sendouts, matching and email files

> Last verified against code: 2026-11-29

## Purpose
A "sendout" is one round of offer emails to buyers. Staff pick stock listings. The system finds buyers who may want them, writes one email per buyer with an Excel price list, and then "sends" them. Right now "send" only writes `.eml` files to a local outbox. No real email leaves the machine.

## How it works, step by step
1. Page `/console/sendouts/new` calls `createDraft(uploadIds, userId)` in `sendout.ts`. It makes a sendout row named like `CW<week> · <vendors> · N listings`, with default subject, body and options.
2. `matchBuyers` in `match.ts` calls `listingItems` for the chosen uploads. An item is only listed if it is online, has quantity, has a real price, has not expired, and its vendor is `active` (prospect, onboarding and blocked vendors are skipped). It also needs a `stock_watch` row, an approved stock proposal, an enabled stock policy and a real incoming vendor message. Finally it drops items where `stockRequiresConfirmation` is true, which includes items with no freshness record. See [uploads-catalog.md](uploads-catalog.md).
3. For each buyer, it keeps items that fit the buyer's interests, past purchases and RFQs, choice preference (1st, 2nd, mixed) and minimum order.
4. It scores the buyer: bought this line +35, past RFQ +25, stated preference +15, choice fit +10, freight lane known +10, plus up to 15 for coverage and 5 base. Capped at 100.
5. It marks a buyer as excluded if the buyer is blocked, is outside the target market, has no non-bounced contact, or was emailed in the last 7 days (`CAP_DAYS`). "Outside the target market" means the country is not one of the Gulf (GCC), USA or EU-27 countries (D-008), or it is blank or not recognised (`buyerMarket` in `geography.ts`, which mirrors the backend list). The reason shows in grey in the buyer picker. The prospect or active status of a buyer is not checked (see OQ in `docs/OPEN_QUESTIONS.md`).
6. `generateMessages` builds one message per included buyer using `composeFor` in `mail.ts`. The greeting and sign-off follow the contact's language (EN, DE, FR, AR) and register. Messages that staff edited by hand are kept unless forced.
7. `sendAll` (in `sendout.ts`) goes through queued messages. It re-checks the buyer match and contact. It builds the Excel list with `buildAttachment`, then calls `deliver`.
8. `deliver` builds the email with nodemailer's stream transport and writes `data/outbox/sendout-<id>/<messageId>-<email>.eml`. The message status becomes `outbox`.
9. `sendTest` does the same for one message, addressed to the signed-in user, with `[TEST]` in the subject.
10. Staff download `.eml` files from `/api/console/files/outbox/...`.

## Key code
| Where | What |
|---|---|
| `match.ts:matchBuyers` | Find and score buyers |
| `match.ts:listingItems` | Online items for the chosen uploads |
| `mail.ts:composeFor` | Subject and body for one buyer |
| `mail.ts:buyerDescription` | Cleans item text: removes vendor names, codes, emails and supplier prices |
| `mail.ts:buildAttachment` | Excel "Material list" with prices CFR or FOB |
| `mail.ts:deliver` | Writes the `.eml` file |
| `sendout.ts:generateMessages`, `sendAll`, `sendTest` | Build, send, test |

## Data it reads and writes
Reads `items`, `vendors`, `buyers`, `contacts`, `buyer_events`, `freight_lanes`, `users`, `sendout_messages`. Writes `sendouts` and `sendout_messages`, plus Excel files under `data/files/` and `.eml` files under `data/outbox/`. Writes are automatic once a staff member clicks. Message text is editable by staff before sending.

## Rules, guards and edge cases
- Live SMTP is off. The comment in `mail.ts` says "live SMTP delivery is disabled by policy". The send page has a fixed `smtp = false` and shows "Draft-only mode". The comment above `sendAll` says "SMTP if configured", which is out of date. No SMTP setting is read anywhere. `MAIL_FROM` only sets the From line.
- Vendor names, SKUs and cost prices must never reach buyers. `buyerDescription` strips them. Prices shown to buyers include the margin (see [pricing.md](pricing.md)).
- If no contact or no matching items remain, the message fails and can be retried.
- Status values for messages: queued, sent, outbox, failed, replied. `sent` is never set by the current code path; `outbox` is used. Unclear if `sent` is used by anything else.
- The separate backend "email drafts" feature (stock monitor) is a different flow. It is not described here.

## Tests
No unit tests found. Playwright scripts such as `regression-browser.mjs` and `attachment-acceptance.mjs` look related. They were not run.

## Change notes
- 2026-11-29: Step 2 now matches the code. Added the country check (step 5). The compose and send pages now only change messages that belong to the sendout in the URL. Compose only changes drafts, and the sender must be an active user. The `.eml` download route is admin only.
- 2026-11-25: First write-up.

## Change notes (2026-12-01)
- `sendAll` now claims each queued message before delivering: `UPDATE ... SET sent_at=now WHERE id=? AND status='queued' AND (sent_at IS NULL OR older than 10 minutes)`, and only delivers when one row changed. The table only allows the statuses queued/sent/outbox/failed/replied, so no new "sending" status was added (the shared database must not be changed). A failed message clears `sent_at` so it can be retried. Final statuses are unchanged.
