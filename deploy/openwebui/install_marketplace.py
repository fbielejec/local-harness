#!/usr/bin/env python3
"""Install or update marketplace search in Open WebUI. Safe to re-run.

Usage:  python3 deploy/openwebui/install_marketplace.py     (or: make install-marketplace)

Three steps, each create-or-update:
  1. the `household` group, with the accounts named in HOUSEHOLD_MEMBERS (comma-separated
     user names or emails; added, never removed — manage removals in Admin → Users → Groups)
  2. the `marketplace` MCP tool server → marketplace-mcp.service, allow-listed to the two
     search tools, readable by the group only
  3. the `marketplace` model (models/marketplace.json) on the local llama-server model,
     readable by the group only
The guest account sees neither the tool server nor the model.

Needs OPENWEBUI_API_KEY (admin) and HOUSEHOLD_MEMBERS, from the environment or
deploy/openwebui/.env — member names stay out of git, like the postcode does.
Design: docs/plans/2026-11-27-marketplace-search-openwebui-design.md
"""
import json
import sys
import urllib.request
from pathlib import Path

import owui

HERE = Path(__file__).parent
GROUP = "household"
SERVER_ID = "marketplace"
MCP_URL = "http://localhost:8083/mcp"
# The server registers nothing else; this repeats the allow-list on Open WebUI's side.
SEARCH_TOOLS = ["search_ebay", "search_2dehands"]
LLAMA_MODELS_URL = "http://localhost:8080/v1/models"


def group_read(group_id: str) -> list[dict]:
    return [{"principal_type": "group", "principal_id": group_id, "permission": "read"}]


def member_ids(users: list[dict], members: list[str]) -> list[str]:
    """Ids of the users named in `members` (by name or email). Exits on an unknown or ambiguous one."""
    ids = []
    for member in members:
        matches = [u["id"] for u in users if member in (u.get("name"), u.get("email"))]
        if len(matches) != 1:
            sys.exit(f"HOUSEHOLD_MEMBERS: {member!r} matches {len(matches)} accounts, need exactly 1")
        ids.append(matches[0])
    return ids


def with_connection(connections: list[dict], connection: dict) -> list[dict]:
    """`connections` with `connection` replacing the one of the same id, or appended."""
    same = lambda c: (c.get("info") or {}).get("id") == connection["info"]["id"]
    if any(same(c) for c in connections):
        return [connection if same(c) else c for c in connections]
    return [*connections, connection]


def ensure_group(members: list[str]) -> str:
    groups = owui.ok(*owui.call("GET", "/api/v1/groups/"), "list groups")
    group = next((g for g in groups if g["name"] == GROUP), None)
    if group is None:
        form = {"name": GROUP, "description": "The household's own accounts (not guests)."}
        group = owui.ok(*owui.call("POST", "/api/v1/groups/create", form), "create group")
        print(f"created group {GROUP}")
    listing = owui.ok(*owui.call("GET", "/api/v1/users/?page=1"), "list users")
    # A page of users is wrapped as {"users": [...], ...}; accept a bare list as well.
    users = listing.get("users", listing) if isinstance(listing, dict) else listing
    ids = member_ids(users, members)
    owui.ok(*owui.call("POST", f"/api/v1/groups/id/{group['id']}/users/add", {"user_ids": ids}),
            "add group members")
    print(f"group {GROUP} includes {', '.join(members)}")
    return group["id"]


def ensure_tool_server(group_id: str) -> None:
    connection = {
        "type": "mcp",
        "url": MCP_URL,
        "path": "",
        "auth_type": "none",
        "key": "",
        "config": {
            "enable": True,
            "function_name_filter_list": ",".join(SEARCH_TOOLS),
            "access_grants": group_read(group_id),
        },
        "info": {
            "id": SERVER_ID,
            "name": "Marketplace search",
            "description": "Live listings on 2dehands and eBay (search only).",
        },
    }
    current = owui.ok(*owui.call("GET", "/api/v1/configs/tool_servers"), "read tool servers")
    form = {"TOOL_SERVER_CONNECTIONS": with_connection(current["TOOL_SERVER_CONNECTIONS"], connection)}
    owui.ok(*owui.call("POST", "/api/v1/configs/tool_servers", form), "update tool servers")
    print(f"tool server {SERVER_ID} → {MCP_URL} allows {', '.join(SEARCH_TOOLS)}")


def local_model_id() -> str:
    """The id llama-server reports, which Open WebUI uses as the model id. Looked up rather than
    stored: it is the GGUF path, and its snapshot hash changes with every model update."""
    with urllib.request.urlopen(LLAMA_MODELS_URL, timeout=10) as response:
        return json.load(response)["data"][0]["id"]


def install_model(group_id: str) -> None:
    form = {
        **json.loads((HERE / "models/marketplace.json").read_text()),
        "base_model_id": local_model_id(),
        "is_active": True,
        "access_grants": group_read(group_id),
    }
    owui.upsert("models", form["id"], form, f"/api/v1/models/model?id={form['id']}",
                "/api/v1/models/model/update")


def main() -> None:
    members = [m.strip() for m in owui.setting("HOUSEHOLD_MEMBERS").split(",") if m.strip()]
    group_id = ensure_group(members)
    ensure_tool_server(group_id)
    install_model(group_id)
    print("done. Pick 'Marketplace' in the model menu.")


if __name__ == "__main__":
    main()
