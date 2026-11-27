# Marketplace search in Open WebUI — design

2026-11-27. Status: building.

## Goal

From a browser chat, search second-hand and retail marketplaces for occasions, offers and very
specific items (model numbers, part numbers). General web search (Exa, DeepSeek) is poor at
this: it finds articles about products, not live listings with a price and a location.

Who: the two household accounts (admin + spouse). Not the guest account.

## Shape

```
browser ─▶ Open WebUI (host network)
              "Marketplace" preset (Qwen, native function calling)
                  │  tool server "marketplace" (MCP, Streamable HTTP)
                  ▼
           127.0.0.1:8083/mcp  ── marketplace-mcp.service (node, MyClawBot dist/http.js)
                  │                 search tools ONLY
                  ├─▶ 2dehands.be public search  (/lrp/api/search)
                  └─▶ eBay Buy Browse API         (application token, all EU sites)
```

The server code lives in the sibling repo **MyClawBot** (the eBay/2dehands MCP server). This
repo owns the deployment: the unit template, the build step, and the Open WebUI install.

## Decisions

- **Search tools only, enforced by the server.** MyClawBot's stdio server has 24 tools, eight
  of which change live listings, guarded only by a "CHECKPOINT" line in their descriptions.
  Open WebUI has no approval step for tool calls, so the HTTP entry point registers
  `search_ebay` and `search_2dehands` and nothing else. Open WebUI's per-connection
  `function_name_filter_list` repeats the allow-list as a second layer.
- **eBay search uses an application token, not the seller's user token.** Verified
  2026-11-27: Buy Browse answers with a client-credentials token. So searches are not tied to
  the seller account, and they keep working when the 18-month refresh token lapses.
- **Streamable HTTP, stateless.** Open WebUI v0.10.2's MCP client speaks only Streamable HTTP
  (no stdio), and opens a fresh MCP session on every chat turn — so the server keeps no
  session state: one `McpServer` + transport per request.
- **A model preset, not a per-chat switch.**
  - Function-calling mode is per model entry. Plain Qwen has no entry, so it gets Open WebUI's
    *default* mode: a separate "do you want a tool?" request before every answer, which costs
    a round trip and (one llama-server slot) should also evict the chat from the warm cache.
    The preset sets `function_calling: native`.
  - In native mode the tool specs sit at the start of the prompt. Toggling a switch mid-chat
    changes the start and re-prefills the whole chat; in a preset they are there from turn one.
  - The shopping instructions (search in each site's language, exact model numbers, compare
    including shipping, 2dehands is pickup-only, link every ad) belong to this preset alone.
  - Discoverable for a non-technical user: pick "Marketplace" in the model menu.
  - Cost: switching between the preset and plain Qwen re-prefills that chat once — seconds,
    because Open WebUI chats are short.
- **Result size is capped in the server.** Measured: 2dehands at its old default of 30 ads
  ≈ 5.2k tokens ≈ 60 s of prefill at ~86 t/s, per site. Defaults are now 10 results, and the
  HTTP entry point clamps any requested `limit` to 20.
- **Home postcode from the box's environment.** 2dehands distances need a postcode, the model
  does not know it, and a postcode identifies the household. It lives in MyClawBot's
  gitignored `.env` (`TWEEDEHANDS_HOME_POSTCODE`) and is never written into the preset or this
  repo.
- **Access through a group.** An Open WebUI group `household` holds the two accounts; both the
  tool-server connection and the preset grant read to that group. Members are named in the
  gitignored `deploy/openwebui/.env` (`HOUSEHOLD_MEMBERS`), not in git.
- **Always on.** `marketplace-mcp.service`, a system unit like `rag-mcp`: rendered from
  `deploy/marketplace-mcp.service`, `Restart=always`, enabled at boot, loopback only.
  `EnvironmentFile=` points at MyClawBot's `.env`, so the eBay keys never enter this repo.

## Privacy

Searches leave the LAN from the home IP — the same exposure as Open WebUI's Exa page fetches.
eBay sees the developer application's key, not the seller account. 2dehands sees an anonymous
request. Chat content never leaves: only the search arguments the model writes.

## Rejected

- **A Python Open WebUI Tool** for 2dehands: no new service, but it duplicates MyClawBot's
  parsing, and eBay's OAuth is not worth rewriting in Python.
- **`mcpo`** (MCP → OpenAPI proxy): one more moving part for what the SDK's own HTTP transport
  does.
- **Exposing the stdio server's full toolset** with a client-side allow-list only: the
  enforcement would live in the one component with no approval step.

## Later

- Read-only seller tools (`get_item`, `get_active_listings`, price suggestions) — not for the
  browser; for Qwen-Code, which can ask before acting.
- More marketplaces: each one is another search tool in MyClawBot's `search.ts`.
- Saved searches / alerts for new listings matching a query.

## Operating

```bash
make build-marketplace        # npm ci (first time) + tsc in ../MyClawBot
make deploy-units             # render + install marketplace-mcp.service (needs sudo)
UNITS=marketplace-mcp make restart-server   # start/restart ONLY this unit (keeps the KV cache)
make install-marketplace      # Open WebUI: group, tool server, preset (idempotent)
journalctl -fu marketplace-mcp
```
