# Security

**Last updated:** 2026-11-25

---

## Credential Handling

| Rule | Implementation |
|------|---------------|
| `.env` never committed | `.gitignore` entry verified by security test |
| API key never logged | `_redact_url()` in `app/providers/keepa/client.py` |
| API key never in request hash | `_request_hash()` excludes the `key` parameter |
| API key never stored in DB | `provider_request.request_url_redacted` stores redacted URL only |
| Placeholder key → no credentials | `Settings._reject_placeholder()` validated |

## Live Mode Triple-Lock

Live Keepa API requests are blocked unless ALL THREE conditions are true:
1. `KEEPA_LIVE_MODE=true`
2. `KEEPA_TOKEN_BUDGET > 0`
3. `KEEPA_API_KEY` is set to a non-placeholder value

## Raw Payload Storage

`STORE_RAW_PAYLOADS=false` by default.

Keepa terms (2026-08-27) require deletion of raw stored data within 60 days of
subscription termination. Enabling this setting requires confirmed licensing approval.
The `raw_payload.retention_expires_at` column supports automated deletion enforcement.

## Network Exposure

- Streamlit binds to `127.0.0.1` only (enforced in `docker-compose.yml` and `.env.example`).
- PostgreSQL is not exposed outside the Docker network.
- For VPS deployment: use Tailscale, SSH tunneling, or an authenticated reverse proxy + HTTPS.

## Git-Ignored Sensitive Files

The following are excluded from version control:
```
.env, .env.*          (credentials)
backups/              (database dumps)
*.dump, *.pgdump      (database dumps)
raw_responses/        (live Keepa data)
poe_exports/          (authorized POE downloads)
*.keepa.json          (live Keepa data)
installers/           (setup artifacts)
.tools/               (local tools)
```

## Third-Party AI Usage

Real marketplace data must not be transmitted to external AI services by default.
Aggregate, non-credential diagnostic information may be shared for technical review
only where permitted by applicable provider terms.
