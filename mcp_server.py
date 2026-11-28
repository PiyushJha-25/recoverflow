import os
from typing import Any
from urllib.parse import urlsplit

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field

from services import ClaimInput, Status, create_claim, get_claim, list_claims, summary

hosts = ["localhost", "127.0.0.1", "[::1]"]
for entry in (os.getenv("PUBLIC_BASE_URL"), os.getenv("RENDER_EXTERNAL_URL")):
    if entry:
        parsed = urlsplit(entry)
        if parsed.netloc:
            hosts.append(parsed.netloc)
if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    hosts.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
hosts.extend(host.strip() for host in os.getenv("MCP_ALLOWED_HOSTS", "").split(",") if host.strip())

mcp = FastMCP(
    "RecoverFlow",
    instructions="Public fictional-data sandbox. Store only fictional expense evidence. New claims require human review.",
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[entry for host in hosts for entry in (host, f"{host}:*")],
        allowed_origins=[f"{scheme}://{entry}" for scheme in ("http", "https")
                         for host in hosts for entry in (host, f"{host}:*")],
    ),
)


@mcp.tool()
def create_recovery_claim(details: ClaimInput) -> dict[str, Any]:
    """Save a fictional INR expense with contract clause, excerpt, justification, receipt reference, and eligibility. Creates a Draft for human review."""
    return create_claim(details, source="Claude MCP")


@mcp.tool()
def list_recovery_claims(
    search: str = Field(default="", max_length=150),
    status: Status | None = None,
    limit: int = Field(default=25, ge=1, le=100),
    offset: int = Field(default=0, ge=0),
) -> list[dict[str, Any]]:
    """Find claims by client, project, title, merchant, ID, or status. Returns newest first."""
    return list_claims(search, status, limit, offset)


@mcp.tool()
def get_recovery_claim(claim_id: str) -> dict[str, Any]:
    """Get an individual recovery claim, including its contract evidence and status."""
    return get_claim(claim_id)


@mcp.tool()
def get_recovery_summary() -> dict[str, Any]:
    """Get confirmed INR totals, overdue amounts, recovery rate and the breakdown by client."""
    return summary()
