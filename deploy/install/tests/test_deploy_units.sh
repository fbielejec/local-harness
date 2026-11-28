# deploy/install/tests/test_deploy_units.sh — deploy-units.sh's pre-install checks.
# Everything else in it talks to systemd or docker and is not worth stubbing.
#
# Sourced by run.sh: no `exit`, no EXIT trap, no `report` (see run.sh's header).
. "$HERE/../lib.sh"
# --source-only so main() does not run; the file's top level only assigns.
. "$HERE/../deploy-units.sh" --source-only

# --- rag_workdir_ok: what systemd-analyze cannot see --------------------------
# rag-mcp reads these two relative to WorkingDirectory before it binds a port, so
# a unit that verifies clean can still crash-loop. Found the hard way on 2026-09-03.
_w="$(mktemp -d)"
assert_status 1 "rag_workdir_ok rejects an empty workdir" rag_workdir_ok "$_w"
mkdir -p "$_w/data"; printf '{}\n' > "$_w/data/route_tree.json"
assert_status 1 "...still rejects it with only the route tree" rag_workdir_ok "$_w"
printf '{}\n' > "$_w/data/manifest.jsonl"
assert_status 0 "...accepts it once both are present" rag_workdir_ok "$_w"
: > "$_w/data/manifest.jsonl"   # 0 bytes: an interrupted write, not a manifest
assert_status 1 "...and rejects a 0-byte manifest" rag_workdir_ok "$_w"
rm -rf "$_w"

# --- marketplace_dir_ok: the script and EnvironmentFile systemd-analyze cannot see --
_m="$(mktemp -d)"
assert_status 1 "marketplace_dir_ok rejects an unbuilt clone" marketplace_dir_ok "$_m"
mkdir -p "$_m/dist"; : > "$_m/dist/http.js"
assert_status 1 "...still rejects it without .env" marketplace_dir_ok "$_m"
: > "$_m/.env"
assert_status 0 "...accepts it once both are present" marketplace_dir_ok "$_m"
rm -rf "$_m"
