"""Run with python tests/smoke_test.py from the project root."""
import asyncio
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from decimal import Decimal
from datetime import date, timedelta

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
# Closing stdin reaches the server even when Windows launches it through a venv redirector.
RUN_SERVER = """
import sys
from threading import Thread
import uvicorn

server = uvicorn.Server(uvicorn.Config("main:app", host="127.0.0.1", port=int(sys.argv[1])))

def stop_on_eof():
    sys.stdin.read()
    server.should_exit = True

Thread(target=stop_on_eof, daemon=True).start()
server.run()
"""


@contextmanager
def server(db):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{db.as_posix()}", SEED_DEMO="false", REQUIRE_POSTGRES="false",
               RENDER_EXTERNAL_HOSTNAME="recoverflow-test.onrender.com",
               RENDER_EXTERNAL_URL="https://recoverflow-test.onrender.com",
               PUBLIC_BASE_URL="", MCP_ALLOWED_HOSTS="")
    log = db.with_suffix(".log")
    with log.open("w", encoding="utf-8") as output:
        child = subprocess.Popen([sys.executable, "-c", RUN_SERVER, str(port)], cwd=ROOT, env=env,
                                 stdin=subprocess.PIPE, stdout=output, stderr=output)
        try:
            yield url
        except Exception:
            print(log.read_text(encoding="utf-8"), file=sys.stderr)
            raise
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise


def report(message):
    print(f"PASS {message}", flush=True)


async def wait_for_health(client):
    for _ in range(80):
        try:
            response = await client.get("/health")
            if response.status_code == 200:
                assert response.json() == {"status": "ok"}
                return
        except httpx.TransportError:
            pass
        await asyncio.sleep(0.15)
    raise AssertionError("Server did not become healthy")


def checked(response):
    assert response.is_success, (response.status_code, response.text)
    return response.json()


async def exercise(db):
    details = dict(client_name="Fictional Test Client", project_name="Sandbox campaign",
                   expense_title="Approved advertising", merchant="Meta", amount="12000.00",
                   category="Advertising", expense_date="2026-11-01", contract_clause="§ 1",
                   contract_excerpt="Approved advertising expenses are reimbursable.",
                   justification="The fictional client approved this campaign.",
                   receipt_reference="SMOKE-001", eligibility="Eligible",
                   due_date=(date.today() - timedelta(days=1)).isoformat())
    with server(db) as url:
        async with httpx.AsyncClient(base_url=url, trust_env=False) as rest:
            await wait_for_health(rest)
            assert (await rest.get("/")).status_code == 200
            assert (await rest.get("/static/app.js")).status_code == 200
            assert (await rest.get("/demo/contract.txt")).status_code == 200
            report("Health, dashboard assets and demo file served")
            assert checked(await rest.get("/api/config"))["public_base_url"] == "https://recoverflow-test.onrender.com"
            assert (await rest.get("/mcp", headers={"Host": "other.example"})).status_code == 421
            assert (await rest.get("/mcp", headers={"Origin": "https://other.example"})).status_code == 403
            remote_headers = {"Host": "recoverflow-test.onrender.com",
                              "Origin": "https://recoverflow-test.onrender.com"}
            async with httpx.AsyncClient(headers=remote_headers, trust_env=False) as remote:
                async with streamable_http_client(url + "/mcp", http_client=remote) as (reader, writer, _):
                    async with ClientSession(reader, writer) as session:
                        assert (await session.initialize()).serverInfo.name == "RecoverFlow"
            report("Configured Render host and origin accepted, unexpected host and origin rejected")
            async with streamable_http_client(url + "/mcp") as (reader, writer, _):
                async with ClientSession(reader, writer) as session:
                    initialized = await session.initialize()
                    assert initialized.serverInfo.name == "RecoverFlow"
                    report("Official MCP client initialized over Streamable HTTP at /mcp")
                    tools = await session.list_tools()
                    assert {tool.name for tool in tools.tools} == {
                        "create_recovery_claim", "list_recovery_claims", "get_recovery_claim",
                        "get_recovery_summary"
                    }
                    assert next(tool for tool in tools.tools if tool.name == "create_recovery_claim").inputSchema["properties"]["details"]
                    report("Exactly four tools discovered with structured schema")
                    result = await session.call_tool("create_recovery_claim", {"details": details})
                    assert not result.isError, result
                    claim = result.structuredContent
                    assert claim["status"] == "Draft" and claim["source"] == "Claude MCP"
                    claim_id = claim["id"]
                    lookup = await session.call_tool("get_recovery_claim", {"claim_id": claim_id})
                    assert lookup.structuredContent["id"] == claim_id
                    listed = await session.call_tool("list_recovery_claims")
                    assert not listed.isError and listed.structuredContent["result"][0]["id"] == claim_id
                    totals = await session.call_tool("get_recovery_summary")
                    assert Decimal(totals.structuredContent["total"]) == 0
                    report("MCP persisted a Draft and all four tools ran")
            assert (await rest.get("/mcp/mcp")).status_code == 404
            path = f"/api/claims/{claim_id}"
            assert checked(await rest.get(path))["expense_title"] == details["expense_title"]
            assert [row["id"] for row in checked(await rest.get("/api/claims", params={"status":"Draft", "search":"advertising"}))] == [claim_id]
            assert Decimal(checked(await rest.get("/api/summary"))["total"]) == 0
            assert (await rest.post(path + "/share")).status_code == 409
            report("MCP claim visible in filtered REST results and excluded from confirmed totals")
            details.update(amount="12500.25", expense_title="Reviewed advertising")
            assert checked(await rest.put(path, json=details))["expense_title"] == details["expense_title"]
            assert checked(await rest.post(path + "/ready"))["status"] == "Ready"
            sent = checked(await rest.post(path + "/share"))
            share = sent["share_path"]
            assert share.startswith("/claim/") and len(share.removeprefix("/claim/")) >= 32
            assert (await rest.get(share)).status_code == 200
            portal = "/api/shared/" + share.rsplit("/", 1)[1]
            assert checked(await rest.get(portal))["expense_title"] == details["expense_title"]
            assert (await rest.get("/api/shared/missing")).status_code == 404
            client_reply = {"decision":"Acknowledged","comment":"Received the claim."}
            assert checked(await rest.post(portal, json=client_reply))["status"] == "Acknowledged"
            assert (await rest.post(portal, json=client_reply)).status_code == 409
            assert checked(await rest.get(path))["response_comment"] == client_reply["comment"]
            report("Edited, reviewed, shared and acknowledged a claim with comment")
            totals = checked(await rest.get("/api/summary"))
            assert Decimal(totals["outstanding"]) == Decimal("12500.25")
            assert Decimal(totals["recovered"]) == 0 and totals["overdue_count"] == 1
            assert checked(await rest.post(path + "/recover"))["status"] == "Recovered"
            totals = checked(await rest.get("/api/summary"))
            assert Decimal(totals["total"]) == Decimal(totals["recovered"]) == Decimal("12500.25")
            assert Decimal(totals["outstanding"]) == 0 and totals["overdue_count"] == 0 and totals["recovery_rate"] == 100
            assert totals["clients"][0]["client_name"] == details["client_name"]
            report("Payment updates totals, overdue count, recovery rate and client breakdown")

            details.update(eligibility="Ineligible", expense_title="Office supplies")
            manual = checked(await rest.post("/api/claims", json=details))
            manual_path = "/api/claims/" + manual["id"]
            assert (await rest.post(manual_path + "/ready")).status_code == 409
            details["eligibility"] = "Eligible"
            checked(await rest.put(manual_path, json=details))
            checked(await rest.post(manual_path + "/ready"))
            manual_share = checked(await rest.post(manual_path + "/share"))["share_path"]
            manual_portal = "/api/shared/" + manual_share.rsplit("/", 1)[1]
            assert checked(await rest.post(manual_portal, json={"decision":"Disputed","comment":"Please revise."}))["status"] == "Disputed"
            details["expense_title"] = "Corrected title"
            assert checked(await rest.put(manual_path, json=details))["status"] == "Draft"
            assert (await rest.get(manual_portal)).status_code == 404
            report("Ineligible review rejected, dispute persisted, and revised claim revoked old link")

    with server(db) as url:
        async with httpx.AsyncClient(base_url=url, trust_env=False) as rest:
            await wait_for_health(rest)
            persisted = checked(await rest.get(path))
            assert persisted["status"] == "Recovered"
            assert persisted["response_comment"] == client_reply["comment"]
            assert persisted["share_path"] == share
            assert Decimal(checked(await rest.get("/api/summary"))["total"]) == Decimal("12500.25")
            report("Claim, response, share token and totals survived process restart")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="recoverflow-smoke-") as temp:
        asyncio.run(exercise(Path(temp) / "smoke.db"))
