# Buyer Intent — Source scanning

> Last verified against code: 2026-11-25

## Purpose
Decides which records may be analysed, who may see them, and how a change in a record is noticed.

## How it works, step by step
1. A source is one of four kinds: `enquiry`, `rfq`, `buyer_event`, `buyer_reply`. `sources.py:load` reads one record and turns it into a `Source` (text, structured fields, buyer, dates).
2. Rejects:
   - An enquiry with subject "selling request" (a supplier message, not a buyer).
   - A closed or rejected RFQ.
   - A buyer marked as demo.
   - A text over 500,000 bytes.
   - A record owned by another sales user.
3. For an enquiry, the buyer is matched by contact email. If the email matches more than one buyer, no buyer is linked.
4. For an RFQ, it also loads the non-rejected extractions (using the reviewed values) and the clarification replies. The source is marked "Approved source requirements" only if every extraction is approved.
5. If the buyer has approved discovery leads linked to it, those are added as identity context only. Discovery leads that are not linked are never used as intent input.
6. The version of the source is a SHA-256 fingerprint of its content plus a revision number. Database triggers raise the revision number when an enquiry, RFQ, RFQ extraction, RFQ correction, buyer event or sendout message changes or is deleted.
7. `eligible` lists up to 100 loadable sources across the four kinds. It is used by `GET /sources`.
8. The worker scan (only when `event_processing` is on): it reads 100 rows at a time of one kind, using a saved cursor (`buyer_intent_scan_cursor`: kind number and position). When a kind runs out, it moves to the next kind. The cursor survives restarts. It then queues jobs for new versions, up to `analysis_limit` per loop.

## Key code
| Where | What |
|---|---|
| `sources.py:load` | Read and check one source |
| `sources.py:buyer_access` | Admin sees all; others only buyers where they are the account manager |
| `sources.py:eligible` | List analysable sources |
| `sources.py:LOOKUPS` | The four list queries, in scan order |
| `service.py:worker` | Cursor scan and queueing |
| `schema.sql` (triggers) | Revision counters |

## Data it reads and writes
- Reads: `enquiries`, `contacts`, `buyers`, `buyer_rfqs`, `buyer_rfq_workflow`, `buyer_rfq_extractions`, `buyer_rfq_replies`, `buyer_rfq_clarifications`, `buyer_events` (kind "rfq"), `sendout_messages` (status "replied"), `sendouts`, `buyer_discovery_leads`.
- Writes: `buyer_intent_source_versions` (by triggers) and `buyer_intent_scan_cursor` (by the worker).
- Queued jobs are created automatically when `event_processing` is on. The results still need human review.

## Rules, guards and edge cases
- A source without a linked buyer is only visible to admins.
- A buyer reply uses the original send time, because the real receipt time is not stored. The record says so.
- Scanning is off by default (`event_processing` is false).
- If a record fails to load during a scan (for example it is closed), it is skipped quietly.

## Tests
`test_buyer_intent.py`. Which trigger cases are tested: not confirmed.

## Change notes
- 2026-11-25: First written from the current code.
