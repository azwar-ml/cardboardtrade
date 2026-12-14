# Server requirements

Start staging with a Linux x86-64 host, 4 vCPU, 8 GiB RAM and SSD storage sized
for local assets, two complete generations of backups and growth. This is a
starting configuration for measurement. Run a load and capacity rehearsal
before using it as a production sizing decision.

Install Docker Engine and Compose v2 with optional env-file support, a trusted
TLS reverse proxy, firewall, log rotation and a restricted backup destination.
Expose 443 and optionally 80 for HTTPS redirect. Keep Next.js loopback port
3000 and FastAPI port 8000 on its container network. Restrict SSH to operators.
Containers use UID 10001. Ensure restored files and the persistent local SQLite
directory are readable and writable by that UID.
