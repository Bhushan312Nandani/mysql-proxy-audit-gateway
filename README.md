## MySQL Proxy + Lambda Audit Gateway

This project implements a MySQL Workbench proxy that forwards read queries directly to a production database but intercepts write/DDL commands and forwards them to an AWS Lambda endpoint for auditing, approval, and controlled execution.

Key components
- `lambda-function.py` — AWS Lambda handler that parses incoming SQL, enforces admin checks, logs write requests to `PendingRequests`, and optionally executes admin-approved queries.
- `workbench_adapter.py` — a MySQL proxy server (uses `mysql_mimic`) that exposes a local MySQL endpoint and forwards queries to the Lambda API. It returns fake OK responses for intercepted (logged) write queries to keep the client connection smooth.
- `policies.json` — example IAM policy snippets (needs least-privilege hardening before production).
- `SQL-Command.txt` — example requests, PowerShell snippets and test queries.

Quick start (local proxy)
1. Install Python dependencies:

```powershell
pip install pymysql requests mysql-mimic
```

2. Edit `workbench_adapter.py` and set `API_URL` to your Lambda API Gateway endpoint, or change the code to read it from an environment variable.

3. Run the proxy locally:

```powershell
python workbench_adapter.py
```

4. Connect a MySQL client to `127.0.0.1:3307` to test.

Lambda environment variables (required)
- `DB_ENDPOINT`, `DB_NAME` — database connection info
- `DB_USER`, `DB_PASSWORD` — proxy DB credentials used for read-only operations
- `PENDING_DB_USER`, `PENDING_DB_PASSWORD` — (if used) admin/pending DB creds — unify names in code
- `ADMIN_SECRET_KEY` — admin secret expected in `X-Admin-Secret` header for admin-only ops

Security notes & findings
- No live API URLs or AWS secrets were found in the repository. The code contains placeholders and examples that must be replaced before deployment:
  - `API_URL = "LAMBDA API GATEWAY URL HERE"` in `workbench_adapter.py`
  - `Invoke-WebRequest -Uri "LAMBDA API GATEWAY URL HERE"` in `SQL-Command.txt`
  - Example admin secret `IamTheAdmin` appears only in `SQL-Command.txt` (test payload). Do not commit real secrets.
- `lambda-function.py` uses a simple SQL intent parser — treat that only as an intent detector. Do not rely on it as a security boundary.
- Ensure `workbench_adapter.py` only forwards `X-Admin-Secret` from trusted, authenticated clients (or move admin flows to a separate secure channel).
- Harden `policies.json` to least-privilege ARNs and only required actions for the deployment role.

Recommended next steps
- Unify environment variable names in `lambda-function.py` (use `DB_USER` / `DB_PASSWORD` consistently).
- Replace placeholders with environment-backed configuration and secrets manager (AWS Secrets Manager / Parameter Store) for production.
- Add automated tests for parsing and the proxy behavior.

Contact / Demo
If you want, I can: add a `requirements.txt`, create a minimal deployment guide for Lambda + API Gateway, or shorten this README for a GitHub repo description.
