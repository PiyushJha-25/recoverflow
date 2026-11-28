# RecoverFlow

**Recover every rupee your business is owed.**

RecoverFlow is a public demonstration sandbox for fictional data. Visitors share the same workspace and can read and change its claims. Upload only the bundled fictional documents to the Claude conversation and send only fictional information to this app.

## Run locally

Use Python 3.11.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

On macOS or Linux use `.venv/bin/python` in place of the Windows executable. The dashboard is at http://127.0.0.1:8000/, health at http://127.0.0.1:8000/health, REST docs at http://127.0.0.1:8000/docs, and Streamable HTTP MCP at http://127.0.0.1:8000/mcp. The MCP endpoint expects an MCP client. SQLite persists in `recoverflow.db` by default. Copy `.env.example` to `.env` for local overrides. Set `SEED_DEMO=false` before first startup for an empty workspace.

## Deploy on Render with Supabase

1. Push this directory to a repository you control and create a Render Blueprint from that repository. The included blueprint defines one Python web service, its build and start commands, and the health check.
2. In Supabase, copy the PostgreSQL Session pooler connection string from **Connect**. Set it as the Render **DATABASE_URL** secret. Include `sslmode=require` in its query string and percent-encode reserved characters in the password. The application maps PostgreSQL URLs to the Psycopg dialect. The session pooler is appropriate for an IPv4 connection.
3. Deploy and open the Render HTTPS URL. Verify `/health` and copy the endpoint from **Claude Integration**. Render supplies the public hostname for MCP transport validation. For a custom domain set `PUBLIC_BASE_URL` to its HTTPS origin and use `MCP_ALLOWED_HOSTS` for any extra comma-separated hostnames.
4. The Blueprint requires a PostgreSQL URL at startup. Use a dedicated fictional-data Supabase project. RecoverFlow connects directly to PostgreSQL, so the Supabase Data API can be disabled if the project has no other consumers.

Build command runs `pip install -r requirements.txt`. Start command runs `uvicorn main:app --host 0.0.0.0 --port $PORT`. The service creates the demo schema at startup.

## Claude walkthrough

In Claude, open **Customize → Connectors**, add a custom connector named RecoverFlow and paste the deployed HTTPS URL ending in `/mcp`. Enable it in a conversation and attach [contract.txt](demo/contract.txt) and [receipts.txt](demo/receipts.txt). Claude's hosted connector must be able to reach the deployment. [Claude custom connector setup](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)

> Using the fictional attachments, assess each receipt against the contract. Quote the relevant clause, explain the amount eligible under any cap and call create_recovery_claim once per eligible receipt. In chat, explain the excluded expenses and state the sum of the draft amounts.

The three potentially recoverable receipts total INR 14,350. Seed records include distinct sample statuses and additional clients. The new Claude drafts do not affect confirmed totals until reviewed.

The official MCP SDK exposes `create_recovery_claim`, `list_recovery_claims`, `get_recovery_claim`, and `get_recovery_summary`. Send a `details` object when creating a claim. RecoverFlow runs without AI models, AI API calls or AI keys. Claude processes the attachments in the user's account. The app stores structured evidence and receipt references.

## Review and payment

Open a claim, verify the evidence, set its eligibility and mark it Ready. Create a client link to move it to Sent. The client can acknowledge or dispute it once with an optional comment. Mark the claim Recovered after recording payment. Editing a reviewed claim returns it to Draft and revokes its old client link and response. Recovered claims are locked to preserve the recorded payment.

The dashboard counts only reviewed eligible claims. Outstanding includes confirmed claims awaiting payment. Unpaid claims with a due date earlier than today count as overdue. Due dates are entered manually. Reports and client balances use the same database calculations as MCP.

## Test

```powershell
.\.venv\Scripts\python.exe tests/smoke_test.py
```

The test starts Uvicorn against a disposable SQLite database, calls all four tools through the official MCP client, validates the REST and sharing workflow, then restarts Uvicorn to check durability.

## Production requirements

Before accepting real data, add application authentication, an OAuth authorization flow for Claude's MCP client, token issuer/audience/scope validation, role-based permissions, and tenant isolation across all database reads and writes. Bind MCP grants to a user and tenant. Add rate limits, audit history, migration tooling, backups, retention policies, and share-link expiration and revocation controls. The public assignment sandbox has none of the account or tenant controls. Keep `.env` and database credentials out of source control.
