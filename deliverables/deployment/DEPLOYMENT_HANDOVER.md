# Cardboard Trade deployment handover

Release candidate based on `6c196d1`, reviewed on 2026-12-14. Private single-host
staging is **CONDITIONAL GO** with provider and email gates closed. Public production
and distributed deployment are **NO-GO** pending the gates in
[Deployment checklist](DEPLOYMENT_CHECKLIST.md).

Use [installation](INSTALLATION_GUIDE.md), [Compose](DOCKER_DEPLOYMENT.md),
[environment configuration](ENVIRONMENT_VARIABLES.md) and
[backup and rollback](BACKUP_AND_ROLLBACK.md) for the deployment. Review
[final QA](FINAL_QA_REPORT.md), [security](SECURITY_STATUS.md) and
[live integrations](LIVE_INTEGRATION_RESULTS.md) before enabling providers.

SQLite stays on one host. Next.js and FastAPI share the local data directory
and the same installation identity. The release initializer makes a verified
SQLite backup before changes and handles the supplier portal and export schemas.
The Cloudinary archive is optional. Its live authenticated-upload and restore evidence is in the integration report.
