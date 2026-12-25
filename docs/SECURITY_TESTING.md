# Security and technical testing

Run of 2026-12-24 on `feature/phase-7-8-edge-hardening`. This is an internal test by the development
assistant, not an independent penetration test or certification.

## What runs automatically

- `ci.yml`: unit and integration tests, web lint/type check/tests/build, Docker stack start, login through
  Nginx, real OCR on the samples, backup and restore, Nginx after an API container is recreated.
- `security.yml` (also weekly): bandit, pip-audit, semgrep, npm audit, image scan (report only).
- `apps/api/tests/test_security.py`: regression tests for the findings below.

## Run by hand once

Attack script against a throwaway instance (anonymous access to every operation, forged and revoked tokens,
cross-organisation and cross-branch access, role limits, stored secrets, malformed input, malicious uploads,
password guessing, race conditions, headers), schemathesis fuzzing (about 4,900 generated requests),
and a small load test.

## Findings, all fixed

| Severity | Finding |
|---|---|
| High | A 106 KB image made the server use 5 GB of memory |
| High | Nginx kept the old API address after a container was recreated (502 until restart) |
| Medium | Parallel requests got past the login attempt limit |
| Medium | Current password could be guessed without limit on password change |
| Low | NUL characters and very large numbers caused HTTP 500 |
| Low | Edge endpoint validated the body before checking the API key |
| Low | Engine errors showed server folder paths |
| Low | Dashboard sent no CSP or framing protection; docs were reachable in production |
| Low | Unused package managers with advisories in the web image |

## Accepted or open

- Dashboard tokens are stored in `localStorage` (CSP now limits script sources but allows inline scripts).
- A user with `camera:write` can make the server connect to any host over rtsp/http.
- The login limit is per account *and* address: guessing from many addresses is not stopped. No MFA.
- Tenant separation is enforced by the application, not by PostgreSQL Row Level Security.
- Pillow advisory GHSA-rr9w-vmjp-9cg9 has no release yet; the affected function (ImageMath) is not used.
- Nginx passes the client's Host header on (the site name is not fixed in advance).

## Load (2 CPU cores, one API process, no recognition)

| Request | Concurrency | Requests/s | p95 |
|---|---|---|---|
| Health | 50 | 779 | 0.17 s |
| Vehicle list | 50 | 249 | 0.45 s |
| Overview statistics | 50 | 173 | 0.59 s |
| Manual passage (write) | 50 | 137 | 0.83 s |
| Overview statistics | 200 | 161 | 3.6 s |

No failed requests. The database was nearly empty, so these are not capacity figures.

## Not tested

Real camera streams, barrier hardware, recognition throughput and accuracy, GPU, a deployed production
host (firewall, TLS certificates, operating system), Windows, long-running stability, denial of service
by network flooding.
