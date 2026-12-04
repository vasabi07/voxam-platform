#!/usr/bin/env bash
# Renew the Let's Encrypt certificate if it is due, then reload nginx so it serves the new one.
# Run twice a day by /etc/cron.d/voxam-certbot (installed from deploy/README.md). certbot only renews when fewer
# than 30 days are left, so most runs do nothing; a failed run has ~60 more chances before the 90-day expiry.
# `nginx -s reload` is graceful (new workers take the new certificate, old ones finish their requests).
# Pass --dry-run to test against Let's Encrypt's staging server without touching the real certificate.
set -euo pipefail
cd /opt/voxam/deploy
echo "== $(date -u +%FT%TZ) renew ${1:-}"
docker compose -f docker-compose.prod.yml run --rm certbot renew --webroot -w /var/www/certbot --non-interactive ${1:-}
docker exec voxam-nginx-1 nginx -s reload
echo "== done"
