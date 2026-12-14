# Resend setup

Set private backend values for the API key, sender, reply-to address and
webhook signing secret. Use mock mode first. Real supplier invitations require
the supplier Resend mode and a verified sender. Buyer invitation setup currently
issues an authenticated, time-limited access link for staff to share. A buyer
invite auto-send path has not been accepted. RFQ and quote emails retain the
approved revision, recipient and explicit send gate. Do not treat provider
acceptance as delivery.

The domains metadata request returned HTTP 200 with two verified domains.
Confirm the configured sender belongs to the intended domain and prove delivery
to an explicitly approved internal recipient. Record delivered events and
webhook signature/replay handling, and verify inbound routing and quarantine.
The mock suite covers attachment handling, idempotency, provider errors and
inbound trust decisions. Live delivery and inbound routing remain unverified.
