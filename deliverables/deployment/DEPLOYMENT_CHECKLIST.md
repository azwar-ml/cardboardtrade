# Deployment acceptance checklist

- [ ] Put staging on one Linux host behind private HTTPS access.
- [ ] Build images from approved revision and lockfiles, record image digests.
- [ ] Confirm data volume ownership, initialize a fresh DB and rehearse the
      existing DB upgrade, restart, backup, restore and rollback against copies.
- [ ] Verify identity, application health, worker readiness and proxy forwarding.
- [ ] Complete target-role denials, upload scanning, secret/log checks and alerts.
- [ ] Review historical Git backup exposure and rotate credentials if confirmed.
- [ ] Approve discovery scopes, paid/free limits and valid margin policy.
- [ ] Run separate live checks for Gemini output, Resend delivery/inbound and
      authenticated Cloudinary archive on synthetic records.
- [ ] Sign off on complete internal lifecycle before production reconsideration.
