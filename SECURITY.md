# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `main` (Latest Production) | Yes |

## Built-in Security Controls

StudyFlow implements defense-in-depth protections across authentication, data access, and AI resource consumption:

* **Password Storage:** User passwords are hashed with **PBKDF2-HMAC-SHA256** and unique per-user cryptographic salts; plaintext credentials are never persisted or logged.
* **Stateless Token Authentication:** API sessions use time-limited HMAC-signed bearer tokens (`itsdangerous.URLSafeTimedSerializer`) verified on every protected route.
* **Strict Tenant Isolation:** Every deck, flashcard, exam, and review record is scoped to `user_id` at the SQL query layer, preventing cross-tenant IDOR access.
* **SQL Injection Prevention:** All SQLite and PostgreSQL queries in `core/db.py` use parameterized placeholders (`?` / `%s`) without string interpolation of user input.
* **Atomic AI Quota & Upload Guardrails:** Daily per-user AI usage is enforced atomically (`BEGIN IMMEDIATE` + thread locks) to prevent race-condition abuse, and uploaded files undergo magic-byte (`%PDF-`) and corruption validation before parsing.

## Reporting a Vulnerability

If you discover a security vulnerability, please **do not open a public GitHub issue**. Instead:

1. Contact the maintainer privately via GitHub security advisories or direct profile contact.
2. Include steps to reproduce, affected endpoints, and potential impact.
3. You will receive an acknowledgment within **48 hours** along with a remediation timeline.