# CLAUDE.md — local_coding_harness

Orientation for agents. Read this, then `program.md` (the optimization loop) and
`docs/plans/2026-07-06-local-coding-harness-design.md` (the full design).

## ⚠️ THIS REPO IS PUBLIC — github.com/fbielejec/local-harness

**Nothing identifying the household goes in a commit.** This bit the project once
(2026-07-16: a design doc recorded the home public IPv4 + IPv6 prefix, and it reached public
`main` before anyone noticed). The repo is tied to a real name and email, so a home IP here is
a **deanonymisation** vector — name → ISP → geolocation — which matters more than any port,
given the MEP-office documents this project handles. Redacted in place; history rewritten.

**Never commit:** home public IPs (v4/v6, prefixes), **the DDNS hostname** (it *resolves* to
the home IP — publishing it undoes the redaction), MAC addresses, WireGuard/SSH **private**
keys, API tokens (deSEC, Exa), `.env` files, or router credentials. Use placeholders —
`<HOME_IPV4>`, `<HOME_V6_PREFIX>`, `<DDNS_HOST>` — and keep the real values on the boxes.

**Safe to commit:** LAN addresses (`192.168.1.22`, `10.10.0.x`) — RFC1918, meaningless
off-network. ISP names and RIPE allocation ranges — they identify a company across thousands
of customers, not a house.

**Before writing any measured network fact into a doc, run `git remote -v` first.**

## What this project is

A self-hosted agentic coding setup: an open-weights coding model served locally, driven by
the Qwen-Code CLI. Motivation is security/self-sovereignty (Vitalik's *Secure LLMs*) —
nothing leaves the local network. The same server also backs a LAN chat (Open WebUI), which now
gets most of the use, so since 2026-11-28 the model is a generalist (Qwen3.6), not a coder.

```
laptop (this machine)                         remote: weebeastie 192.168.1.22
  Qwen-Code CLI  ──ssh tunnel──▶ localhost:8080 ──▶ llama-server (llama.cpp)
  local git repos                                     Qwen3.6-35B-A3B GGUF
```

## Hardware (remote `weebeastie`)

- CPU: Intel i9-10850K — 10 physical cores / 20 threads. **The real inference engine.**
- RAM: DDR4 dual-channel, runs at **2400** (≈38 GB/s theoretical); generation is
  memory-bandwidth-bound here. Was 4×16 GB; **2 sticks found faulty 2026-11-27** (silent bit
  flips, non-ECC, nothing in the kernel log), now **2×16 GB** until a replacement pair arrives.
  Measured, the box delivers only **~13–14 GB/s effective** to inference (see the ThinkingCap
  TODO). 32 GB fits llama-server + Open WebUI + desktop, but there's no swap and an OOM kills
  llama-server first. Tester: `~/ramtest/ramtest <GiB> <passes>` (exit 0 = clean).
- GPU: GTX 1050 Ti, **4 GB VRAM**, Pascal (sm_61). Too small for experts; used only for
  attention + KV cache offload.
- OS: Linux Mint 22.1 (Ubuntu 24.04 base), kernel 6.8.

## Stack / where things live

| Thing                                 | Location                                                                                                                                           |
|---------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------|
| llama.cpp (built, CUDA 12.6, sm_61)   | remote `~/Programs/llama.cpp-2611` (commit `8e23278`, live since 2026-11-28), binaries in `build/bin/`; the old `~/Programs/llama.cpp` is the rollback |
| Model weights (GGUF, via `-hf` cache) | remote `~/models/` (`export LLAMA_CACHE=$HOME/models`)                                                                                             |
| Model                                 | `unsloth/Qwen3.6-35B-A3B-MTP-GGUF:UD-IQ4_XS` (16.96 GiB, MoE 35B / ~3B active, MTP on, thinking off by default) since 2026-11-28 — see TODO *Base model change*; before: `unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:IQ4_XS` |
| Server log                            | `journalctl -fu llama-server` (`~/llama-server.log` only for manual launches)                                                                       |
| Qwen-Code scratch workspace           | laptop `~/qwen-scratch`                                                                                                                            |
| RAG workspace (Rust) + `rag-mcp`      | sibling repo `../MyClawBot/rag` (moved there 2026-11-27) → `~/.cargo/bin/rag-mcp` → `rag-mcp.service`, `127.0.0.1:8082`; Qdrant compose stays in `deploy/qdrant/`. **Not deployed since 2026-11-28** (opt-in: `make build-rag && UNITS=rag-mcp make deploy-units`) |
| Marketplace search MCP (Node)         | sibling repo `../MyClawBot` (`dist/http.js`, search tools only) → `marketplace-mcp.service`, `127.0.0.1:8083/mcp`; keys + home postcode in MyClawBot's gitignored `.env` |
| Chat frontend (Open WebUI, Docker)    | remote `~/openwebui/` (compose + gitignored `.env`); UI at `http://192.168.1.22:3000`; config in `deploy/openwebui/`                               |

## Operating the server

SSH: `ssh filip@192.168.1.22`

**Production server = systemd unit**, a **system-level service** on weebeastie: auto-starts at
boot, `Restart=always` on crash. Since 2026-11-28 it serves Qwen3.6-35B-A3B UD-IQ4_XS from
`~/Programs/llama.cpp-2611`: CPU experts + GPU attention/KV, one warm slot, MTP
self-speculation (2 drafts), thinking off by default, VRAM ~3.9 GB of 4. The template
`deploy/llama-server.service` is rendered into `/etc/systemd/system/` by `make deploy-units`:
edit the template, never the installed copy. It points at the **local GGUF path** (not `-hf`),
so boot has zero network dependency.

```bash
sudo systemctl restart llama-server        # restart (also: stop / start / status — all need sudo except status)
systemctl status llama-server              # state (no sudo)
journalctl -fu llama-server                # live logs (replaces `tail -f ~/llama-server.log`)
systemctl is-enabled llama-server          # 'enabled' = survives reboot
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv   # VRAM
```

⚠️ **Benchmarking gotcha:** the service has `Restart=always`, so a bare
`pkill -f build/bin/llama-server` (as the autoperf loop does) makes systemd **respawn it**
and re-grab port 8080. Before any manual/benchmark launch, first
`sudo systemctl stop llama-server`; re-enable production with `sudo systemctl start llama-server`.

**Manual launch (reference / one-off benchmarking only** — stop the service first, see above**):**

```bash
export LLAMA_CACHE=$HOME/models
nohup ~/Programs/llama.cpp-2611/build/bin/llama-server \
  -hf unsloth/Qwen3.6-35B-A3B-MTP-GGUF:UD-IQ4_XS \
  --host 127.0.0.1 --port 8080 \
  --threads 10 --parallel 1 --ctx-size 32768 \
  --n-gpu-layers 99 --cpu-moe \
  -fa on --cache-type-k q8_0 --cache-type-v q8_0 \
  --load-mode none --jinja \
  --spec-type draft-mtp --spec-draft-n-max 2 \
  --chat-template-kwargs '{"enable_thinking":false}' \
  > ~/llama-server.log 2>&1 &
```
Sampling flags: copy them from the unit. This build has no `--no-mmap` (use `--load-mode none`),
and `--fit` is on by default.

**Tunnel (laptop):** `ssh -fN -L 8080:127.0.0.1:8080 filip@192.168.1.22` (kill: `pkill -f "ssh -fN -L 8080"`)

**Install the client (laptop):** `make install-client` — node gate, qwen CLI, `~/.qwen/settings.json`,
smoke fixture. Idempotent, and it *merges* the settings rather than replacing them, so hand-added MCP
servers survive. `make test-install` unit-tests the install scripts without installing anything.
Scripts live in `deploy/install/`.

**Install the server (weebeastie):** `make install-server` — `build-llama` (CUDA arch auto-detected)
→ `fetch-model` (the ~17 GiB pull, made explicit) → `build-marketplace` (`npm ci` + `tsc` in `../MyClawBot`) → `deploy-units`
(render the unit templates, `systemd-analyze verify` them, install, `daemon-reload`). Every tier is separately runnable
and skips when its work is done. `rag-mcp` is opt-in since 2026-11-28: `make build-rag` (`cargo install --locked` from
`../MyClawBot/rag`) then `UNITS=rag-mcp make deploy-units`, which also brings up the Qdrant stack.

⚠️ **A deploy is inert, on purpose.** `install-server` never restarts a live service — it reports
which unit files changed. `make restart-server` is the only step that takes downtime, and it drops
the warm KV cache: qwen-code's ~16k prompt then re-prefills, roughly 2 min at Qwen3.6's
107–154 t/s (estimated; it was ~190 s on the coder). `DRY_RUN=1 make deploy-units` previews without writing.

⚠️ **Nothing from `~/.bashrc.d/` is on the non-interactive `PATH` — not `cargo`, not `node`.**
`ssh weebeastie 'make install-server'` runs a non-interactive shell, so `~/.bashrc` returns early at
its `case $- in *i*` guard and neither `~/.cargo/bin` nor nvm ever loads. The install scripts resolve
cargo explicitly (`$CARGO` → `PATH` → `~/.cargo/bin/cargo`) and source nvm before using node; anything
else run over `ssh` needs `bash -lc`. **This misleads you into thinking software is missing**: on
2026-09-03 `command -v node` over `ssh` found nothing on a box with four nvm-installed node versions,
and the first conclusion drawn was that setup-desktop's node step had failed. It had not.

⚠️ **`deploy/*.service` are templates, not copies.** They carry `@VAR@` placeholders and are rendered
with this machine's user, paths and the *resolved* GGUF snapshot path. `render` refuses to emit a unit
with a surviving placeholder, so a missing export fails at install time rather than at service start.

**Run the harness (laptop):**
```bash
cd ~/qwen-scratch
export OPENAI_BASE_URL="http://localhost:8080/v1" OPENAI_API_KEY=dummy \
       OPENAI_MODEL="unsloth/Qwen3.6-35B-A3B-MTP-GGUF:UD-IQ4_XS"
qwen -p "Use your tools to read notes.txt and tell me the secret word."   # expect: artichoke
```

## Operating the chat frontend (Open WebUI)

LAN web chat UI at **`http://192.168.1.22:3000`** (any device on the home LAN). Runs as a Docker
Compose service on weebeastie; `restart: unless-stopped` + docker `enabled` at boot ⇒ survives
reboots (no systemd unit needed). Config is version-controlled at `deploy/openwebui/`
(compose + `.env.example`); secrets in a gitignored `deploy/openwebui/.env`. Design + rationale:
`docs/plans/2026-07-08-lan-chat-frontend-openwebui-design.md`.

```bash
cd ~/openwebui                          # on weebeastie
docker compose ps | logs -f | restart | down
docker compose pull && docker compose up -d   # update after bumping the pinned image tag
```

- **Host networking is required** — llama-server is loopback-only, so the container reaches it
  via `localhost:8080` and exposes port 3000 to the LAN. The model stays private; only the UI
  is on the network.
- **Document RAG is off** (no embedder downloaded — `RAG_EMBEDDING_ENGINE=openai` + bypass).
  Enable later via the Admin Panel (Documents).
- **Three per-chat switches (Integrations menu, all off in new chats, all accounts)** — added
  2026-11-09: *Web Search* = Exa (built-in engine) · *DeepSeek Search* = toggle Filter
  `deploy/openwebui/functions/deepseek_search_filter.py` (DB id `deepseek_search`, Active +
  Global; key via `DEEPSEEK_API_KEY` env, not a ConfigVar) · *Code Interpreter* = pyodide (runs in
  the user's browser). Exa's consent prompt fires **once per chat, browser-side only** — not per
  query, and the server never enforces it.
- **Thinking switch** (2026-11-27) — toggle Filter `deploy/openwebui/functions/thinking_filter.py`
  (DB id `thinking`, Active, **not Global**: attached per model via `meta.filterIds`). Local model:
  sends `chat_template_kwargs.enable_thinking: true` + the card's thinking sampling. The server
  default must be thinking **off** (`--chat-template-kwargs '{"enable_thinking":false}'`), since
  llama-server merges request kwargs over the server's key by key. OpenAI preset: sends
  `reasoning.effort` (valve `openai_effort`, default `high`). It must never send llama keys
  there, because OpenAI rejects unknown parameters. Local vs cloud = base model id ends in `.gguf`.
  On by default only on the Interior Designer (`meta.defaultFilterIds`), off on Marketplace and
  the raw model. `make install-thinking` installs it and attaches it to the raw local model
  (**re-run after a model swap's re-grant**); presets carry it in `models/*.json`. Verified live:
  effort `none` → 0 reasoning tokens. Note that sol's *default* already reasons about as much
  as `high`, so on that preset "off" ≠ "no reasoning".
- **Functions are installed over the API**, not by hand:
  `python3 deploy/openwebui/install_function.py <file> <id>` — create-or-update, then Active +
  Global (stdlib only; name/description from the file's frontmatter). Under the hood:
  `/api/v1/functions/create` or `/id/<id>/update`, then `/id/<id>/toggle` and `/toggle/global`,
  which **flip** the stored value (the script reads state first). Auth = `OPENWEBUI_API_KEY`
  (an **admin** key) in the repo's `deploy/openwebui/.env`. Live ids: `deepseek_search`
  and `thinking` (installed by `install_thinking.py`, which calls `install_function.install(…,
  make_global=False)`). The EP RAG router filter (`query_router`) was deleted on 2026-11-27: it was global with no
  switch, so it ran on every turn of every model, presets included (EP text could reach OpenAI via
  the Interior Designer). If EP Q&A returns to the chat, make it a preset, not a global filter.
- ⚠️ **The two `.env` files are different, never copy one over the other.** `~/openwebui/.env`
  (deployed) holds `WEBUI_SECRET_KEY`; the repo's `deploy/openwebui/.env` holds
  `OPENWEBUI_API_KEY` and lacks the secret key. Both carry `EXA_API_KEY` + `DEEPSEEK_API_KEY`.
- **Interior Designer** (2026-11-16) — a model-menu preset for all accounts: `gpt-5.6-sol`
  (2nd OpenAI connection, allow-listed, **Responses API** — sol rejects tools+reasoning on
  `/chat/completions`) + skill `interior-design` + custom tool `render_design`
  (`gpt-image-1.5`, key in its valves). Install/update: `make install-designer`; tests:
  `make test-openwebui`. Sources in `deploy/openwebui/{skills,tools,models}/`. Design:
  `docs/plans/2026-11-16-interior-designer-openwebui-design.md`. **Global image generation stays
  off** on purpose — the tool doesn't need it, so Qwen chats get no image switch.
- **Marketplace** (2026-11-27) — a model-menu preset for the `household` group (admin + spouse,
  **not** guest): local Qwen, `function_calling: native`, tool server `server:mcp:marketplace` →
  `marketplace-mcp.service` (MyClawBot's `search_ebay` + `search_2dehands`, nothing that changes a
  listing — Open WebUI has no approval step). Install/update: `make install-marketplace` (group
  members from `HOUSEHOLD_MEMBERS` in `deploy/openwebui/.env`). Restart only this unit with
  `UNITS=marketplace-mcp make restart-server` — the bare target also bounces llama-server. Design:
  `docs/plans/2026-11-27-marketplace-search-openwebui-design.md`.
- **Per-user memory** is on; separate accounts ⇒ separate memories (agentic memory is
  model-dependent and may be flaky on Qwen; manual memory is reliable).
- ⚠️ **ConfigVar caveat:** the compose env only *seeds first boot*. After that the `open-webui`
  volume is authoritative — change settings in the Admin Panel (or wipe the volume to re-seed).

## Key findings so far (don't relearn these)

- **Run `hostname` first — the repo is also checked out ON weebeastie** (`~/CloudStation/LLMs/
  local-harness`), so "laptop (this machine)" above may be wrong for your session. On 2026-11-09
  an agent spent a turn on `ssh filip@192.168.1.22` failing host-key verification (that box has
  no known_hosts entry for itself) before noticing it was already on the server. When local,
  run `docker`/`systemctl` directly.
- **Open WebUI: one built-in web-search engine, global** (`WEB_SEARCH_ENGINE`, not per user or
  model; even `external` *replaces* Exa). A second provider must be a Tool or a Filter. Chose a
  **toggle Filter** for DeepSeek: it gets its own switch beside Web Search and runs
  deterministically, whereas a Tool depends on Qwen choosing to call it (the 2026-07 spike saw
  over-firing). Never name a Tool `search_web` — it silently hides the built-in.
- **Filters that inject context append to the last user message**, not a leading system
  message: changing the start of the prompt invalidates llama-server's warm KV cache (one slot,
  `--parallel 1`) and re-prefills the whole chat.
- **DeepSeek Search `summary` is ~3,600 chars per result** (measured 2026-11-09), not the
  documented 600–800 — the filter caps each at 1,000. Query limit is 128 chars (truncated).
  The privacy terms: PRC storage + PRC law, inputs kept for the account's lifetime.
- **Open WebUI fetches Exa's result pages itself, from the home IP** — live
  `web.search.bypass_web_loader` is `false`. The DeepSeek filter does not fetch pages.
- **Open WebUI's built-in image tools can't restyle an uploaded photo** (v0.10.2). Legacy mode
  sends the raw user message as the edit prompt; native `edit_image(prompt, image_urls)` needs a
  URL, but uploads reach the model as inline base64 — it has none to pass. Hence the custom
  `render_design` tool, which finds the image in the stored chat history itself.
- **A cloud-model preset must switch off built-ins:** `capabilities.builtin_tools: false` +
  `memory: false`. The defaults hand a native-FC model `search_chats`/`view_chat`, notes and
  memory tools and inject memories — an OpenAI model could read local Qwen chats. With built-ins
  off, an attached skill is also inlined in full rather than offered via `view_skill`.
- **A raw model with no DB entry is admin-only** in v0.10.2; users see a model only through a
  grant. Note Qwen's grants are per *user*, so a newly made account sees the Interior Designer
  (public `user:*` grant) but not Qwen until granted.
- **`/api/v1/models/model/update` replaces a model's grants, and a form without
  `access_grants` answers HTTP 500** (pydantic: `None` is not a list). To change only `meta`,
  send the stored grants back, reduced to `principal_type`/`principal_id`/`permission`
  (`install_thinking.grant_specs`). Found 2026-11-28.
- **Testing chats over the API:** a bare `/api/chat/completions` (no `chat_id`) streams tool
  calls back *unexecuted*. To run tools, do what the browser does: `parent_id: null`,
  `user_message` with `files: [{type: image, id, url: <file id>}]`, `id` (assistant id),
  `session_id` → server creates the chat; read the reply from the message's `output` items
  (`content` stays empty for tool-using turns). The image `url` must be the **bare file id** — a
  `/api/v1/files/<id>/content` path is not resolved and reaches OpenAI as a dead URL.

- **Open WebUI's MCP client (v0.10.2) is Streamable HTTP only** — no stdio, so a stdio MCP server
  needs an HTTP entry point (MyClawBot got `dist/http.js`). It opens a **new MCP session every chat
  turn**, so servers can be stateless. The model sees tools as `<server_id>_<tool>`
  (`marketplace_search_ebay`). A connection's `config.access_grants` gates it; **empty = admin-only**.
  `config.function_name_filter_list` is a per-connection tool allow-list.
- **A preset's `toolIds` are applied by the browser, not the backend** (`Chat.svelte` pre-selects
  them). An API test must send `tool_ids: ["server:mcp:<id>"]` itself, or the model gets no tools.
  And a preset created over the API answers `Model not found` on `/api/chat/completions` until
  something calls `/api/models` (the model cache refreshes there).
- **eBay's Browse API takes an application token** (client credentials) — no seller login. MyClawBot's
  `search_ebay` uses one, so searches are not tied to the seller account (verified 2026-11-27).
- **Tool results are prefill.** 2dehands at 30 ads ≈ 5.2k tokens ≈ 60 s before Qwen writes a word;
  hence MyClawBot's defaults of 10 and the HTTP server's hard cap of 20 results per call.
- **The live units run from THIS checkout** (`~/CloudStation/LLMs/local-harness` + sibling
  `~/CloudStation/LLMs/MyClawBot`) since 2026-11-27; the separate `~/local-harness` deploy clone was
  retired. `make deploy-units` renders paths from whichever clone runs it, so deploy from here. It
  is Synology-synced, so a laptop-side edit or `make build` lands in the live paths — and takes
  effect at the next restart of that unit.
- **`deploy-units` also runs `docker compose up` on `deploy/{qdrant,openwebui}`**, and those share
  project names with the live stacks in `~/qdrant` and `~/openwebui`. Qdrant is a no-op (identical
  compose). Open WebUI **refuses** — this checkout's `deploy/openwebui/.env` has no
  `WEBUI_SECRET_KEY` and the compose file requires it (`${WEBUI_SECRET_KEY:?}`) — which is what keeps
  the live chat stack untouched. Do not "fix" that warning by adding the key here; the deployed
  `~/openwebui/.env` is the authoritative one.
- **`sudo` cannot prompt from Claude Code's `!` prefix** (no TTY): `make deploy-units` /
  `restart-server` must be run from a real terminal.
- **`rag-mcp` reads `data/route_tree.json` AND `data/manifest.jsonl` before it binds a port,**
  relative to its `WorkingDirectory`. Only the route tree used to be tracked, so when the
  2026-09-03 deploy moved `WorkingDirectory` from the hand-assembled `~/ep-rag-mcp/` to the
  clone, it crash-looped 60 times at `RestartSec=3`. Both files are tracked now, and
  `deploy-units` checks for them before it writes anything. Note what did NOT catch it: the
  render was correct, every placeholder substituted, and `systemd-analyze verify` passed —
  it checks directives, not what the program goes on to read.
- **`rag-mcp` parses no arguments.** `rag-mcp --help` does not print usage; it BOOTS THE
  SERVICE — loads the tree, dials Qdrant, binds `127.0.0.1:8082`. Never use it as a liveness
  probe: on a healthy box it fails because the live unit holds the port, and on an idle one it
  starts a second server. `build-rag` guards on `-x` alone for exactly this reason.
- **`rag-mcp` exits at startup while llama-server isn't answering** (it resolves the model id
  first). After the 2026-11-27 restart it failed 41 times at `RestartSec=3` before coming up.
  Harmless with `Restart=always`, but if it's redeployed, add `After=`/`Wants=llama-server.service`
  or a retry.
- **`deploy/openwebui/.env` is gitignored,** so it exists only on the machine that made it. A
  fresh clone cannot bring that stack up (`WEBUI_SECRET_KEY` missing). `deploy-units` warns and
  carries on rather than failing a deploy whose units installed fine.
- **The Hugging Face cache uses a DOUBLE dash** for the org separator:
  `unsloth/Qwen3-…` → `models--unsloth--Qwen3-…`. And the `.gguf` under `snapshots/` is a
  SYMLINK into `blobs/`, so `find` without `-L` cannot see its size — a guard written either
  way silently re-downloads 16 GiB.

- **`--parallel 1` is essential.** With multiple slots each agent turn lands on a cold slot
  and re-prefills the entire ~16k Qwen-Code system prompt. One slot keeps the KV cache warm
  (`sim ~0.997`), so follow-up turns (and even new `qwen` sessions) prefill only new tokens.
- **GPU offload helps generation *at depth*.** On the coder at 16k context, gen was 3.1 t/s CPU-only vs
  **8.7 t/s** with attention/KV on GPU — the bottleneck at depth is attention-over-KV, which
  the GPU accelerates. (At ~0 context CPU looks faster — misleading; always measure at depth.)
- **Experts don't fit the 4 GB card** — `--cpu-moe` keeps expert FFNs in RAM. Naively
  offloading experts causes per-token PCIe ping-pong and tanks throughput.
- **First-turn prefill of qwen-code's ~16k prompt is a one-time cost per server restart**
  (~190 s on the coder at ~86 t/s; Qwen3.6 prefills at 107–154 t/s). The warm cache persists
  across sessions.
- `--threads-batch 20` did **not** help prefill. `-no-cnv` was removed from `llama-cli` in
  this build (use `llama-completion` for one-shot).
- **On the coder, model quant was the only throughput lever that moved tg** (autoperf 2026-07-07): IQ4_XS
  (4.25 bpw, 15.25 GiB) is +5% over Q4_K_M at identical coding quality (agent-pack 5/5).
  gen ∝ 1/expert-bytes, as expected for memory-bandwidth-bound expert reads. Q4_0 was +4.7%.
- **What did NOT help tg@16k** (all measured at `-d 16384`, all ties within noise): KV quant
  (q8_0→q4_0), partial expert offload (`--n-cpu-moe 44/46` — confirms the ping-pong), more
  threads (t20), and **draft-model speculation** (Qwen3-0.6B draft, vocab-compatible, on CPU:
  8.76 vs 8.80 — MoE routing gives weak batch-amortization + only moderate general-draft
  acceptance). The bottleneck is the per-token CPU expert read at ~13–14 GB/s effective.
- **MTP self-speculation is different, and it does help** (Qwen3.6, 2026-11-28): +20–35% gen
  in chat turns with 2 drafts, 62–89% acceptance, because the drafts come from the model's own
  prediction head. 3 drafts was erratic. On a dense 27B it gave 2.4×.

## Current goal

**A good generalist for the chat, at usable speed** (since 2026-11-28; see TODO *Base model
change*). Live: Qwen3.6-35B-A3B UD-IQ4_XS with MTP. **tg@16k 12.56** (`llama-bench -d 16384`,
MTP off), **16–18 t/s** in chat turns with MTP, pp 107–154. Now test-driving it in the chat,
watching tool calls (Marketplace, web search) and speed. The coding-quality gate (`evals/`,
agent-pack) has **not** been re-run on Qwen3.6: do that before relying on it for qwen-code.

Coder era (2026-07): the quality-gated autoperf loop (`program.md`) picked Qwen3-Coder IQ4_XS,
with tg@16k 8.80, pp 54.95 and agent-pack 5/5. Those runs used a GGUF that later turned out to
be corrupt (bad RAM, see *Hardware*). Results: `results.tsv` +
`docs/autoperf-reports/2026-07-06-autoperf-report.md`.

## TODOs

Running list of follow-ups (check off as done; newest at the bottom).

- [~] **Remote access to the local harness model** — reach `:8080/v1` from a travel laptop.
  **WORKING as of 2026-07-16** (verified from outside); two items pending, see *Left* below.
  Design: `docs/plans/2026-07-16-remote-model-access-design.md`; step-by-step:
  `docs/plans/2026-07-16-remote-model-access-implementation-plan.md`. Runbook: `README.md`
  §3 + §Remote access.
  - **Use it:** `make away` (off-LAN: wg up + all tunnels over it) · `make tunnels` (at home) ·
    `make wg-status` · `make away-stop`. `make away` **only works from OUTSIDE the house** —
    the endpoint is the home public IP and the b-box **doesn't hairpin**, so it fails fast (3 s)
    telling you to use `make tunnels`.
  - **Decided:** self-hosted **WireGuard** on weebeastie (one router rule: `UDP 51820 →
    192.168.1.22`; **`:22` deliberately NOT forwarded**) + **SSH over the tunnel**.
    `llama-server` binding is **UNCHANGED** — stays `127.0.0.1:8080`, never bound to any
    interface; the tunnel command is byte-identical to today's, only the host changes
    (`filip@10.10.0.1`).
  - **[x] Done (2026-07-16):** DHCP reservation · wireguard both ends (weebeastie
    `wg-quick@wg0` **enabled at boot**, laptop **deliberately not** — see below) · b-box
    UDP-51820 forward · deSEC DDNS + 5-min updater timer on weebeastie (A only, **AAAA deleted
    on purpose**, TTL 60) · `~/.ssh/config` with `weebeastie` (LAN) + `weebeastie-remote`
    (tunnel) aliases · root `Makefile` targets. **Verified from outside** via a NordVPN exit:
    handshake + `/v1/models` over both the raw IP and the DDNS hostname.
  - **[x] sshd hardened (2026-07-16):** `PasswordAuthentication no` · `PermitRootLogin no` ·
    `KbdInteractiveAuthentication no` (`/etc/ssh/sshd_config.d/99-hardening.conf`). The user key
    is **RSA-4096** (`~/.ssh/id_rsa`, sigs via `rsa-sha2-512`) — *not* ed25519; that's the
    **host** key. To verify hardening, probe behaviour rather than reading the file:
    `ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no filip@192.168.1.22`
    → `Permission denied (publickey)`; that parenthesised list is the only method accepted.
  - **[ ] Left:** Stage-2 verification from a **phone hotspot** (carrier CGNAT = a harder, more
    realistic test than a clean Nord datacenter exit) · prove DDNS **recovery** by forcing a new
    lease (today only proves the updater *runs*, not that it *heals*) · **GitHub support request**
    to GC the pre-redaction commits, still fetchable by SHA.
  - **Don't relearn:** public IPv4 `<HOME_IPV4>` is **not CGNAT** ⇒ port forwarding works.
    But RIPE marks it `Proximus … xDSL customers (dynamic)` — the IP is **sticky, not static**
    ⇒ DDNS (deSEC.io) is required, else you get **locked out** when the line resyncs while
    you're away (can't learn the new IP without access to the house). `wg-quick` resolves
    `Endpoint` **once at start and never re-resolves** — but the fix is just to bounce the
    tunnel (`make away-stop && make away`), which re-resolves. A `reresolve-dns` timer was
    considered and **rejected as YAGNI**: an IP change kills the SSH session anyway, so
    auto-healing the WireGuard layer rescues nothing, and the script's 135 s staleness
    threshold + 2 min timer make it *slower* (~4 min) than the manual bounce (~10 s). It would
    only earn its place for something unattended that must stay connected. Native IPv6 exists
    (`<HOME_V6_PREFIX>::/64`) but is a
    **fallback only**: café wifi is often IPv4-only, and both v6 addrs are dynamic.
  - **Rejected:** NordVPN Meshnet (closed-source **root daemon** on the box holding the models
    + RAG index; iptables conflict with Docker/Open WebUI; its only real win — NAT traversal —
    is unneeded given a public IP). Proton/Nord *as VPNs* are a category error: they solve
    egress privacy, this needs ingress. claude-code Remote Control is unusable — it hard-requires
    `api.anthropic.com` (disables itself if `ANTHROPIC_BASE_URL` differs) and persists the full
    transcript server-side. Its one good idea is the **dial-out topology**, only worth it if the
    scope ever widens to driving an agent at home from a phone.
  - **Gotchas paid for the hard way (don't relearn):**
    - **Never test the forward from the LAN** — the b-box has no NAT loopback, so an inside test
      against the public IP is a **false negative**. Use NordVPN (as a *test client* on the
      laptop — that's not a contradiction of rejecting it as *transport* on weebeastie) or a
      hotspot. A handshake from outside is also the carrier-NAT falsification test.
    - **Don't `systemctl enable wg-quick@wg0` on the laptop.** An auto-started tunnel is
      permanently broken *at home*, which is where the laptop mostly is: live `wg0`, dead
      `10.10.0.1`, `ssh` hanging for minutes on the one network where all is well. Hence the
      explicit `make away` + its 3-s reachability check. (The **server-side** enable is correct.)
    - **`pkill -f "ssh -fN …"` matches its own argv** and kills the shell running it. The root
      `Makefile` already uses the `[s]sh` regex trick — copy it.
    - Debian ships `reresolve-dns` under `/usr/share/doc/wireguard-tools/examples/`, not the
      upstream `/usr/share/wireguard-tools/` path.
    - **No `ip_forward`, no MASQUERADE.** Most WireGuard guides add them; they're for gateway
      use. `AllowedIPs = 10.10.0.1/32` terminates at the interface — blast radius stays one host.
- [~] **RAG(s)** — EP-committee RAG, maximal-Rust. Full design + status:
  `docs/plans/2026-07-10-ep-committee-rag-design.md`. Code: `../MyClawBot/rag/` (cargo workspace + its `Makefile`; moved from this repo's `rag/` on
  2026-11-27 — `rag/…` paths below are relative to MyClawBot).
  - **Goal:** grounded, cited Q&A over EMPL/REGI/IMCO EP committee PDFs (for spouse's MEP
    office) + a diagnostic rig for the RAG-debugging interview (Beat 3 / two drills).
  - **Stack:** Qdrant v1.18 (`deploy/qdrant/`, telemetry off) · BGE-small embeddings ·
    generator = the existing `llama-server` (OpenAI-compatible `:8080/v1`). Orchestrator-mediated
    RAG; Open WebUI later as a chat UI *in front of* the Rust pipeline, not as the retriever
    (integration design: `docs/plans/2026-07-11-openwebui-rag-integration-design.md`).
  - **[x] Ingestion (all Rust):** `core`·`fetch`·`parse`·`chunk`·`ingest` → `chunks.jsonl`.
    12 PDFs → 490 chunks, all ≤512 tok, 0 boilerplate leak. Both acceptance gates pass
    (pdf-extract≈pymupdf; candle==sentence-transformers **cosine 1.0** → one vector space).
  - **[x] `index` (2026-07-11):** candle passage-embed → Qdrant upsert with the **contract-stamped
    payload**. Collection `ep_committee_docs`, 490 points, single dense vector (384, cosine),
    deterministic UUIDv5 ids (idempotent re-index). Pure core unit-tested (`point_id`, `chunk_payload`).
  - **[x] `retrieve`+`generate` — hand-stitched (2026-07-11):** `rag/notebooks/rag_query.org`
    (org-babel, `llms_kernel`). Full loop works: embed_query(prefix) → Qdrant top-k → grounded
    prompt (cite `citation_id`, "I don't know") → Qwen → cited answer (~15 s warm). This notebook
    is the **executable spec** for the Rust `retrieve`/`generate` crates.
  - **[x] Drill 0 — index health (2026-07-11):** `rag/drills/drill0_index_health.org`. Integrity +
    separation/anisotropy + near-dups + self-retrieval probe. Index healthy.
  - **[x] `retrieve`/`generate` Rust crates (2026-07-11):** productized the notebook into
    workspace crates — `rag-retrieve` (bge query-prefix embed → Qdrant gRPC top-k) and
    `rag-generate` (grounded `assemble`, `<think>` strip, serve-time provenance/Sources join,
    UTF-8-safe streaming + non-streaming llama-server client). These are the substrate
    `rag-mcp` is built on.
  - **[x] `ep-rag-server` removed (2026-09-03):** an axum OpenAI-compatible RAG face on `:8081`
    (`/v1/models` + `/v1/chat/completions`, startup live-vs-stored contract assert, warm-on-boot,
    30 tests green). Built, reviewed, and **never deployed** — its one job was to be Open WebUI's
    second model, and the `/route` filter against `rag-mcp` shipped that instead. Keeping a
    second, unexercised front door to the same index was the worse trade, so the crate and its
    unit file are deleted. Recoverable from git; the build plan stays in `docs/plans/` as record.
  - **Don't relearn (key decisions + findings):**
    - **Naming: `rag-*` is generic, `ep-*` is corpus-specific** (renamed 2026-09-03, ahead of the
      papers and org-docs corpora below). The pipeline crates — `rag-core`, `chunk`, `parse`,
      `embed`, `retrieve`, `generate`, `ingest`, `index` — and the `rag-mcp` service know nothing
      about the European Parliament, so they no longer say so. What *is* EP-specific keeps the
      name and should: `ep-rag-fetch` (an ODP API client), the `ep_committee_docs` collection,
      the `search_ep_committee_docs` MCP tool, and the `R_USE_EP_RAG` route. A second corpus adds
      its own collection, tool and route beside them rather than renaming these. The routing tree
      is already opaque JSON loaded from `TREE_PATH`, so the router itself needs no change.
      Not yet parameterized: `COLLECTION` is a `const` in `index.rs` — that is the work the
      second corpus will force, and it is deliberately deferred until there is one.
    - Embed = **candle** (pure Rust), NOT fastembed — its ONNX prebuilt needs glibc ≥2.38, this
      box is 2.35 (`__isoc23_*` link error). candle links cleanly, no C++.
    - bge-small uses **CLS pooling** (not mean); query gets the instruction prefix, passages don't.
    - Parse = pure-Rust `pdf-extract` (no pdfium native dep).
    - **`make` runs use `--release`** — candle in debug is 10–50× slower (the 490-chunk index went
      44 min debug → ~1–2 min release).
    - **Self-retrieval probe detects *encoder* drift (pooling/model), NOT the dropped prefix** —
      with query=passage-text, dropping the prefix makes `q`≈`d` (self-query *more* perfect). The
      prefix bug shows only in **recall@k on real (different-text) queries**.
    - **Index is anisotropic** (mean pairwise cosine 0.68, single-domain; participation ratio
      ~45/384) → retrieval works but **don't threshold raw cosine** (relevant hits sit 0.68–0.73).
    - **Faithfulness has two axes:** content-groundedness vs citation-accuracy — observed a *correct
      but mis-attributed* citation (grounded in `:1`, model cited `:12`). A lexical check must
      **normalize whitespace** (pdf-extract emits `"four  months"`).
    - **Drill-2 substrate located:** `EMPL-PR-612058:1 ~ IMCO-PR-773060:1` at **cosine 1.000** —
      byte-identical draft-report preamble across two committees.
  - **[x] Undeployed (2026-11-28), kept in the repo:** the EP corpus saw no use (no Open WebUI
    client since the `/route` filter went on 2026-11-27, and qwen-code never called the tool).
    Removed from the default `deploy-units`/`restart-server`/`install-server` set, Qdrant stack
    tied to it (container stopped, volume `qdrant_qdrant_storage` kept), `ep-rag` dropped from
    `deploy/qwen/settings.json`. Unit disabled, and its unit file plus the old POC
    `ep-rag-mcp.service` were deleted from `/etc/systemd/system`, so the deploy scripts' guard
    against the two units sharing :8082 is gone too. The idea stands (a RAG index over MCP plus a lightweight skill):
    redeploy with a corpus that gets asked about (see the next corpus below).
  - **[x] Deployed (2026-09-03):** `rag-mcp.service` is live on weebeastie, `enabled`, serving
    `:8082` from `~/.cargo/bin/rag-mcp` with `WorkingDirectory=~/local-harness/rag` (moved to this
    checkout's `rag/` on 2026-11-27, then to `../MyClawBot/rag` the same day). Installed by
    `make install-server` and cut over deliberately: the POC unit `ep-rag-mcp.service` (ExecStart
    in a flat hand-copied directory) was `disable --now`d first, because both bind the same port.
    `/route` answers with cited context and the startup contract check passes. The rest of Phase 4
    is void — there is no `rag-server` to run as a unit and no second Open WebUI model to register.
  - **[ ] Eval harness** — recall@k/MRR **vs** groundedness + citation-accuracy. The one piece of
    the original Phase 4 plan still outstanding, and the reason "is retrieval getting better?"
    currently has no answer beyond eyeballing `/route` output.
  - **[x] Conditional/agentic retrieval — delivered by `rag-mcp`:** the problem was
    always-on RAG. RAG-*as-a-model* ran the retrieve loop **unconditionally** on every query with
    no relevance gate (by design: the index is anisotropic, so we "don't threshold raw cosine"),
    so off-topic questions still paid embed+search+~2k-token prefill before the grounding prompt
    made the model answer "I don't know" — mitigated only by the model picker. `rag-mcp` is
    the router that closes this: `/route` tree-classifies each turn before retrieving, and the
    same service exposes retrieval as an MCP tool an agent calls only when it needs it — the
    design's "tool-calling later" evolution, arrived at.
  - **Run:** `cd ../MyClawBot/rag && make pipeline` (qdrant-up → fetch → ingest → index) · `make parity` ·
    `make serve-mcp` (rag-mcp: MCP tool + `/retrieve` + `/route` on `:8082`) · drills/notebook in Emacs
    (`llms_kernel`) or `uv run --project drills python drills/…`.
  - [ ] org documents (my knowledge db) — later, same pipeline.
  - [ ] LLM papers db
  - [ ] **Next corpus: design and/or woodworking articles** (idea 2026-11-28): give the chat
    non-parametric knowledge (techniques, joinery, materials, proportions) through `rag-mcp` plus
    a lightweight skill that says when to search. Work it forces: parameterize the collection
    (`COLLECTION` is a `const` in `index.rs`) and add a collection + `search_<corpus>` tool beside
    the EP ones (naming rule above); an ingest path for HTML articles (today: PDFs via
    `pdf-extract`); an Open WebUI MCP connection to `rag-mcp`'s Streamable HTTP `/mcp` (like
    Marketplace) and a preset or skill. Decide which model gets it: local Qwen (stays on the LAN)
    or the Interior Designer (OpenAI: retrieved text leaves the house, fine for public articles).
    Check the articles' licences.
- [~] **Base model change → Qwen3.6-35B-A3B** — **live since 2026-11-28.** The chat gets far
  more use than qwen-code, so the goal is a generalist (text, translation, web search/RAG, tool
  calls). Now: test-drive it in the chat for a few days, watching **tool calls + speed**. No
  formal eval gate yet.
  - **Model:** `unsloth/Qwen3.6-35B-A3B-MTP-GGUF:UD-IQ4_XS` (16.96 GiB, rev `5bc3e238…`,
    sha256 `df27a780…`). The MTP variant carries multi-token-prediction heads (self-speculative);
    the same file also runs without MTP.
  - **Why this model (don't re-derive):** generation reads the *active* weights per token, so
    only a MoE with **≤4B active** is fast enough here. Dense models (Ministral 3 14B ≤5 t/s;
    the 24B Mistral Small 3.x) and Mistral Small 4 (119B/6B active, ~65 GB at Q4, doesn't fit)
    are out. Qwen3.6 has the same 3B active as the old coder but is a generalist, and its hybrid
    **Gated DeltaNet** attention holds up at depth (−15% tg from 0 to 16k). If translation
    quality disappoints, the challenger is Gemma 4 26B-A4B (~25% slower).
  - **llama.cpp:** a separate clone `~/Programs/llama.cpp-2611` (DeltaNet + MTP support); the
    old `~/Programs/llama.cpp` stays for rollback. A `-j20` CUDA build eats lots of RAM: stop
    llama-server first or use fewer jobs. `nvcc` lives in `/usr/local/cuda-12.6/bin`, which is
    not on the non-interactive `PATH`.
  - **Server flags** (in `deploy/llama-server.service`): `--spec-type draft-mtp
    --spec-draft-n-max 2` (MTP rules out `--mmproj` and `-np` >1) · `--chat-template-kwargs
    '{"enable_thinking":false}'` (the model thinks by default and has no `/think` soft switch;
    Open WebUI's Thinking switch turns it on per chat) · the model card's non-thinking sampling
    `--temp 0.7 --top-p 0.8 --top-k 20 --min-p 0 --presence-penalty 1.5`.
  - **Measured 2026-11-28** (llama.cpp `8e23278`, `-ngl 99 --cpu-moe`, q8_0 KV, service stopped,
    VRAM 3.4 GB without MTP / 3.9 GB with):
    - `llama-bench` (no MTP): **tg@16k 12.56**, tg@0 14.73, pp512 154, pp512@16k 107. The coder's
      8.80 / 55 were measured on the old build and the corrupt file, so this is not a clean A/B,
      but DeltaNet clearly holds up at depth (−15% tg from 0 to 16k).
    - Chat turns, thinking off, 4 prompts (translate, explain, reasoning, practical):
      | config | gen t/s | draft acceptance |
      |---|---|---|
      | MTP off | 12.4–13.8 | — |
      | **`--spec-draft-n-max 2`** | **15.9–18.4** | 62–89% |
      | `--spec-draft-n-max 3` | 13.1–19.9 (erratic; worse on short answers) | 42–82% |
      MTP 2 is +20–35%, so the unit keeps it. Unlike the old draft-model tie, MTP pays off here.
      All answers were correct with thinking off (train puzzle 10:23:25; formal NL translation).
    - **Thinking on (MTP 2, ~19.7 t/s):** the translation took 4,135 tokens (3.5 min); the train
      puzzle ran past 8,192 tokens (7 min) without answering. Hence the per-chat switch, off by default.
  - **Rollback:** revert `deploy/llama-server.service`, then from a real terminal
    `make deploy-units UNITS=llama-server MODEL=unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:IQ4_XS
    LLAMA_DIR=$HOME/Programs/llama.cpp && UNITS=llama-server make restart-server`. The coder
    GGUF was deleted on 2026-11-28 (it was corrupt), so first run
    `make fetch-model MODEL=unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:IQ4_XS` (~16 GiB).
  - **Every model swap changes the Open WebUI model id** (it is the GGUF path), and grants are
    per id. After a swap: copy the old entry's `access_grants` to the new id (2026-11-28: a
    one-off GET of the old entry, then `POST /api/v1/models/create` with its grants; the raw
    model is granted to the admin, spouse and guest accounts), then `make install-marketplace`
    (re-points the preset) and `make install-thinking` (attaches the switch, off by default).
  - **Bad-RAM fallout** (2026-11-27, see *Hardware*). The coder had been served from a corrupt
    file since 2026-07. Done: Qwen3.6 GGUF re-downloaded and verified against HF's
    `x-linked-etag`; `llama.cpp-2611` re-cloned (its git pack was corrupt) and rebuilt. Open:
    - [x] the corrupt coder GGUF, the ThinkingCap GGUF and the corrupt `llama.cpp-2611` clone
      deleted (2026-11-28, ~31 GB)
    - [ ] the old `~/Programs/llama.cpp` build is unverified (it was built on bad RAM)
    - [ ] overnight memtest86+ on the remaining pair · `git fsck` the repos · consider
      rebuilding the Qdrant collection
  - [x] **ThinkingCap (BottleCap AI) — rejected 2026-11-27: too slow for the chat.**
    Shorter-thinking post-training (−38…46% `<think>` tokens at ≈ base accuracy), HF org
    `bottlecapai`. Tested `bottlecapai/ThinkingCap-Qwen3.8-27B-GGUF` IQ4_XS (14.4 GiB,
    **dense**, MTP head inside, license **PolyForm Small Business**), `--fit-target 512`
    (~3.4 GB on GPU). Formal-letter EN→NL translation:
    | config | t/s | tokens | wall |
    |---|---|---|---|
    | MTP off | 1.12 | 1271 | 19.0 min |
    | `--spec-type draft-mtp --spec-draft-n-max 3` | 2.67 | 1050 | 6.6 min |
    | same + `reasoning_effort=low` | 2.99 | 825 | 4.7 min |
    pp4096 = 55.8 t/s. All three translations good. **Don't relearn:** this box reads weights at
    only **~13–14 GB/s effective**, not the theoretical 38 (MoE coder: 8.8 t/s × ~1.6 GB/token
    gives the same figure), so a dense 27B runs at ~1.1 t/s. Even `low` thinks ~600 tokens on a
    one-paragraph translation. Other ThinkingCaps: Qwen3.6-27B (dense, Apache),
    **Qwen3.8-Flash-Next (180B MoE, IQ4_XS ≈ 89 GiB**, doesn't fit). None exists for
    Qwen3.6-35B-A3B, and ThinkingCap only helps with thinking **on**. The MoE that fits is
    `bottlecapai/ThinkingCap-gemma-4-26B-A4B-it-GGUF` (IQ4_XS 12.66 GiB, mmproj available): the
    thinking-mode version of the Gemma challenger, worth a look only if Gemma 4 comes into play.
    `ThinkingCap-NVIDIA-Nemotron-3.5-Lightning-30B-A3B` ships Q4_K_M only (23.7 GiB): too tight on 32 GB.
- [~] **Basic security via `~/.qwen/settings.json`** — harden the Qwen-Code client for the
  self-sovereignty goal. Schema note (verified against installed **qwen 0.19.8**): the file
  **exists** now and uses the `"$version": 4` nested schema — a `permissions` allow/deny model
  (not the old `coreTools`/`excludeTools`), plus `privacy.*` and `telemetry.*` blocks.
    - [x] **Telemetry locked out (2026-07-08).** Set `privacy.usageStatisticsEnabled: false`
      (the anonymized usage phone-home — tool-call names, API-request metadata, session config)
      and `telemetry.enabled: false` (OTLP exporter). Local usage recording
      (`~/.qwen/usage_record.jsonl`) stays — it never leaves the LAN. Backup:
      `~/.qwen/settings.json.bak-20260708`. Env overrides exist too (`QWEN_TELEMETRY_ENABLED`).
    - [x] **Single-sourced (2026-09-03).** The settings now live at `deploy/qwen/settings.json`
      in THIS repo and are deployed by `make install-client`; `setup-desktop`'s duplicate
      `local-harness/qwen-settings.json` is deleted. A file naming our own MCP port belonged
      here, not in the dotfiles. The deploy **merges** (`jq '.[0] * .[1]'`, asset wins conflicts)
      rather than replacing, because both the user and qwen-code rewrite that file — so a
      whole-file replace would discard hand edits and emit a fresh `.bak-<ts>` on every run.
      Consequence to know: `*` **replaces arrays**, so the asset deliberately carries **no**
      `permissions` block — a hand-added allow-list survives forever precisely because the asset
      does not name that key. Do not add one here without changing the merge.
    - [ ] **Remaining (real hardening, deferred):** tool-execution **sandbox** on
      (docker/podman/`sandbox-exec`); **no blanket auto-approve** of shell commands (require
      approval or confine to `~/qwen-scratch`); tool allow/deny list (via the `permissions`
      block) + MCP server allowlist. `llama-server` stays loopback-only.
    - Context for the sandbox item: the coding-quality gate (`evals/agent_pack_runner.sh`) runs
      `qwen --yolo` — edits/shell auto-execute *unsandboxed* at the user's privilege (qwen even
      warns about it). Wrap those eval runs in a sandbox (`qwen --sandbox` / `QWEN_SANDBOX`,
      docker/podman) so the agent can't touch the host. (Root cause found 2026-07-06: headless
      `qwen -p` silently blocks every write/edit tool without `--yolo`, because there's no TTY
      to approve — so `--yolo` is mandatory for the eval, which is exactly why the sandbox
      matters.)
- [ ] **Chat frontend (Open WebUI) reachable from anywhere, under a stable name.**
  **NO DECISION YET — needs its own planning session.** Options below are scoped + costed;
  pick one there, then write the design doc. Today the UI is `http://192.168.1.22:3000` —
  LAN-only, IP-typed, no name, no TLS.
  - **Requirement (firm, 2026-07-16):** a **non-technical user (spouse)** opens a URL from
    **anywhere** (phone, café, hotel) and logs in. **No VPN client, no config, no install.**
    Preserve the self-sovereign posture *as far as that requirement allows*. Latency matters
    subjectively (see "latency is mostly a non-issue" below).
  - **⚠️ Public-repo rule:** a hostname that resolves to the **home** IP is a deanonymisation
    vector and **must never be committed** — placeholder `<CHAT_HOST>`, real value on the box.
    Same reason `<DDNS_HOST>` is redacted. Note the *domain* `nodrama.io` is safe to name here
    (it's already tied to the same identity and points at CloudFront, not the house) — what
    must never land in git is a **record pointing home**, in *either* repo. The sibling repo
    `github.com/fbielejec/nodrama.io` (AWS control plane: CloudFormation, Route53 zone,
    profile `nodrama`, region **us-east-1**) is **also public** — a redirect/CNAME target
    baked into a CFN template there leaks exactly like a doc would.
  - **Option A — WireGuard + static name → `10.10.0.1`.** Not DDNS at all; the name is fixed.
    - *Pros:* zero new infra/exposure/cost; reuses `wg0`; nothing public; strongest posture.
    - *Cons:* **fails the firm requirement** — needs a VPN client + config on her phone.
      Also the two-networks problem (below). Keep documented as the cheapest option and the
      right answer if the requirement ever softens to "me, from my laptop".
  - **Option B — forward `:443` on the b-box → caddy on weebeastie → Open WebUI.**
    - *Pros:* no third party at all; lowest latency (direct); one more router rule; cert via
      ACME. Meets the requirement.
    - *Cons:* **publishes the home IP** in public DNS — the deanonymisation vector the whole
      redaction policy exists to prevent, and *worse* under `nodrama.io` (WHOIS + MEP site tie
      the house to a real name). Needs DDNS (sticky-not-static IP). Public login page.
  - **Option C — S3 redirect (`chat.<domain>` → 301 → target).** *Investigated 2026-07-16;*
    *documented dead end — don't re-derive.*
    - **A signpost, not a road.** S3 answers 301 and nothing else; the browser then connects
      **directly** to the target, so S3 carries no traffic, hides no IP (target lands in the
      address bar and gets bookmarked), and can't proxy. The existing apex→`blog.nodrama.io`
      redirect (`cloudformation/nodrama-io.yml`) is the *correct* use of this pattern.
    - Can't carry it even in principle: that distribution is `AllowedMethods: GET, HEAD` —
      Open WebUI needs POST (login/chat) + WebSockets (streaming).
    - Steelman ("pretty name over a dynamic IP, no EC2") collapses: a plain
      `CNAME chat.<domain> → <DDNS_HOST>` does it better — no redirect hop, no method limit,
      pretty URL stays. So: **willing to publish the home IP ⇒ CNAME beats the redirect;
      unwilling ⇒ neither works.** No configuration makes S3 the right tool here.
  - **Option D — CloudFront with a custom origin (real proxy, not a redirect).**
    - *Pros:* genuinely proxies; WebSockets supported; ACM certs; stable name; reuses Route53.
    - *Cons:* **terminates TLS ⇒ Amazon sees all plaintext** (the posture violation the
      passthrough relay exists to avoid); origin must still be publicly reachable ⇒ **home IP
      still exposed** (mitigable via CF prefix-list firewall + secret header, but fiddly and
      **fails open** if misconfigured). Loses to Option E on both axes; CF traffic likely
      costs more than the nano.
  - **Option E — minimal EC2 relay, WireGuard dial-out, TLS passthrough.** *(leading candidate
    on the merits so far — NOT a decision)*
    - Shape: `chat.<domain>` → Elastic IP of a **`t4g.nano` in eu-west-3 (Paris)** ·
      weebeastie **dials out** over WG (`PersistentKeepalive`) · EC2 **DNATs `:443`** into the
      tunnel, **TLS passthrough (no keys, no plaintext on AWS)** · home caddy terminates with
      a real cert via **Route53 DNS-01** (zone + creds already exist; use a **scoped IAM user**
      limited to TXT on that zone) → Open WebUI.
    - *Pros:* **static A record — no DDNS, no updater, no deSEC** (dissolves the original DNS
      problem); **home IP never in public DNS** ← *the actual win here, not NAT traversal*;
      no new inbound rule at home; same URL home + away; survives IP churn; AWS sees only
      ciphertext + metadata (no keys, no chat history, no RAG index).
    - *Cons:* ~**$5–8/mo** (nano + IPv4 charge — *reconfirm current pricing*); a box to patch;
      home chat then depends on the line being up (today the LAN UI works regardless);
      trombone routing; public login page (see below).
    - ⚠️ **Do NOT reuse the existing us-east-1 instance.** Two independent reasons: (1) wrong
      region — Brussels↔us-east-1 ≈ 90 ms each way ⇒ ~360 ms RTT tromboned; (2) **blast
      radius** — that box is the **public WordPress MEP site**, a WP
      compromise would land an attacker inside a tunnel next to the model + Qdrant index.
      The relay must be **separate, minimal, single-purpose**.
  - **Option F — managed tunnel (Tailscale Funnel / cloudflared).** Not yet analysed.
    - *Pros:* least to build/patch; solves NAT, TLS, and naming in one.
    - *Cons:* third-party control plane — the same category as the **already-rejected**
      NordVPN Meshnet; cloudflared **terminates TLS** (plaintext at Cloudflare = Option D's
      flaw); custom-domain support + whether Funnel terminates or passes through **needs
      verification, don't assume**.
  - **Cross-cutting (established 2026-07-16, don't re-derive):**
    - **Latency is mostly a non-issue.** Model gen is **8.8 t/s ≈ 114 ms/token**; a 300-token
      answer ≈ 34 s. Tokens stream over one TCP connection, so added RTT is a **constant
      offset on TTFT, not a per-token tax** — even a transatlantic hop costs ~1% of response
      time. Where it *is* felt is **UI interactivity** (login, page loads) at ~360 ms/RTT =
      "slow site" to a non-technical user. An **EU relay (~25–30 ms trombone) makes it
      imperceptible**; Route53 is global so region choice costs nothing elsewhere.
    - **The relay's win is IP-hiding, NOT NAT traversal.** NAT traversal is genuinely unneeded
      (public non-CGNAT IP + working forward) — that's what killed Meshnet. But *that reasoning
      does not carry over*: no direct-forward design can hide the house, and a relay can.
    - **A public login page is irreducible** for "non-technical, no VPN client, anywhere" — it
      becomes the whole security boundary. No option avoids it (except A, which fails the
      requirement). Mitigations to spec at planning time: signup disabled, strong unique
      password, rate-limit/fail2ban at the home caddy, pinned image kept current.
    - **Two-networks problem** (applies to A/B): home → `192.168.1.22`, away → `10.10.0.1`;
      one public A record can't be both (**the b-box doesn't hairpin** — same trap as
      `make away`). Options: two names, local DNS override, or WG at home too (rejected — see
      the "don't enable `wg-quick` on the laptop" gotcha). **E and D make this moot.**
  - Context: `deploy/openwebui/` · `docs/plans/2026-07-08-lan-chat-frontend-openwebui-design.md`
    · remote-access work above (`wg0`, deSEC updater) · `~/CloudStation/DevOps/nodrama/`
    (AWS footprint; its `docs/BACKLOG-INFRA.md` should get a pointer once this is decided).
- [~] **Open WebUI search + sandbox switches** (2026-11-09). DeepSeek Search filter installed,
  Code Interpreter on, compose + `.env` deployed (see *Operating the chat frontend*).
  - [ ] **Verify in the browser:** the DeepSeek switch row, its status line and citation cards
    (only unit tests + one live API call so far; no test chat, to keep the KV cache warm).
  - Renaming the "Web Search" label was considered and dropped (2026-11-11): no setting exists,
    the string is compiled into 20+ frontend chunks.
  - [ ] Decide on `bypass_web_loader` (stops the home-IP fetches, but Exa snippets are thinner).
  - [ ] Revoke `OPENWEBUI_API_KEY` if an admin key at rest isn't wanted.
  - [ ] Check whether pyodide code can reach the network from the browser.
- [~] **Marketplace search** (2026-11-27) — Open WebUI preset + MyClawBot search-only MCP. Built,
  unit-tested (MyClawBot 22, install 98, openwebui 15), `marketplace-mcp.service` live + enabled,
  smoke-tested end to end through Open WebUI ("used Gazelle Cabby, €1000" → both tools in one turn,
  5 real listings with links, eBay accessories correctly set aside; 90 s, 3.2k prompt tokens).
  See *Operating the chat frontend*.
  - [x] Unit installed from this checkout; `rag-mcp` moved here too (2026-11-27).
  - [x] `~/local-harness`, the retired deploy clone, deleted (2026-11-27).
  - [x] `rag-mcp` redeployed from `../MyClawBot/rag` (2026-11-27): `/route` grounds, MCP answers.
  - [x] `TWEEDEHANDS_HOME_POSTCODE` set in MyClawBot's `.env`; 2dehands results carry distances (2026-11-27).
  - [ ] Verify in the browser as the spouse's account: menu shows Marketplace, tool chip pre-selected.
  - [ ] More marketplaces (each is one more tool in MyClawBot's `search.ts`); saved searches/alerts.
- [~] **Interior Designer** (2026-11-16) — installed and smoke-tested over the API (photo →
  render → follow-up edit of the render). See *Operating the chat frontend*.
  - [ ] **Set a monthly spend limit** on the OpenAI project (the only hard cost cap).
  - [ ] Verify in the browser as a non-admin (spouse/guest): menu shows it, upload + render,
    image appears inline.
  - [ ] Try `gpt-image-2` / `input_fidelity=high` (tool valves) against `gpt-image-1.5`.
  - [ ] Check the current OpenAI API data-retention terms (design doc, Privacy).
- [ ] **Qwen4-35B-A3B — candidate successor to Qwen3.6** (released 2026-12-04, assessed the same
  day). **Decision: wait ~1 week** (until ~2026-12-11) for Unsloth quant re-uploads and llama.cpp
  fixes (day-0 arch code, Unsloth CI trouble at launch, official benchmarks "being finalized"), then
  re-run the 2026-11-28 measurements and switch if it ties or beats them and VRAM holds.
  - **What it is:** Apache-2.0, text+image+video in, 1M context, MTP head inside every quant,
    `reasoning_effort` `xhigh`/`high` (default)/`low`/`off` (`enable_thinking=false` ≡ `off`),
    `preserve_thinking` on by default. Claimed ≥ Qwen3.8-27B dense, ≈ Qwen3.8-Flash-Next.
  - **Why it should run at today's speed (don't re-derive):** the MoE trunk in `config.json` is
    **identical** to Qwen3.6 — 40 layers, hidden 2048, 256 experts, 8 routed + 1 shared, expert
    width 512, 16 Q / 2 KV heads, vocab 248320 — so the per-token CPU expert read (our bottleneck)
    is unchanged. New: 1 in 4 layers is Qwen Sparse Attention (an indexer picks ≤ 2,048 tokens:
    should hold up better at depth), 4 gated residual streams, and a **20.5B-param n-gram table
    ("engram"/PLE) at layer 2** of which each token reads only 16 rows. The "3.8B active" (vs 3B)
    headline does not change expert bytes. Expected: tg@16k ~11–13 (MTP off), ~15–18 t/s in chat
    with MTP 2 (Unsloth: acceptance 0.89 @1, 0.68 @2, ~0.5 @3; depth 2 recommended).
  - **Fit:** `unsloth/Qwen4-35B-A3B-GGUF:UD-IQ4_XS` = **19.11 GiB** main split + **10.73 GiB**
    engram split (IQ4_NL), ~30 GiB download (disk had 314 GB free). The engram is mmapped and read
    on demand from NVMe (both drives are NVMe), not held in RAM. Resident ≈ +2.15 GiB over Qwen3.6:
    `MemAvailable` was ~7 GiB with Qwen3.6 loaded, so ~5 GiB after (no swap). Fallback
    `UD-Q3_K_XL` (18.03 GiB main). **Open risk: VRAM** — 3,830/4,096 MiB used today, and QSA's
    indexer + new ops on Pascal sm_61 CUDA are unproven. Vision mmproj (0.84 GiB) won't fit the card
    alongside, and MTP + `--mmproj` were mutually exclusive in `8e23278`.
  - **Upgrade work:**
    1. New clone `~/Programs/llama.cpp-2612` at master ≥ PR #33626 (b12966+); `8e23278` fails
       with `unknown pre-tokenizer type: 'qwen4'`. Keep `llama.cpp-2611` for rollback. Build with
       few jobs while the service runs (~7 GiB free, no swap: OOM kills llama-server).
    2. `make fetch-model MODEL=unsloth/Qwen4-35B-A3B-GGUF:UD-IQ4_XS`; verify against `x-linked-etag`.
    3. Bench (service stopped, real terminal): `llama-bench -d 16384`, the four chat prompts with
       MTP off / 2, VRAM, and thinking `low` (Qwen3.6 thinking was unusable: 4k tokens per translation).
    4. Unit: `--load-mode none` → `--load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU`.
    5. `resolve_model_path` (`deploy/install/lib.sh`) **dies "ambiguous" on split GGUFs** (two
       files match `*UD-IQ4_XS*.gguf`): pick the `-00001-of-` file, or pass `MODEL_PATH`.
    6. Thinking filter: consider sending `reasoning_effort: low` instead of plain `enable_thinking`.
    7. After the swap: Open WebUI re-grant routine (see *Base model change*), `make
       install-marketplace`, `make install-thinking`. Run the agent-pack gate on both models.
  - Sources: HF blog `huggingface.co/blog/qwen4` · `unsloth.ai/docs/models/qwen4` ·
    `huggingface.co/unsloth/Qwen4-35B-A3B-GGUF`.

## Docs

- `README.md` — chronological runbook (every command run, with results).
- `docs/plans/2026-07-06-local-coding-harness-design.md` — full design + rationale.
- `docs/plans/2026-07-06-quality-gated-autoperf-design.md` — the quality-gated tuning loop.
- `docs/autoperf-reports/2026-07-06-autoperf-report.md` — throughput + quality tuning results.
- `evals/` — coding-quality gate (reasoning + agent-pack; methodology adapted from Raschka).
- `program.md` — the autonomous, quality-gated tok/s optimization loop.
