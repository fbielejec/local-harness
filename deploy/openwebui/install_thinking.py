#!/usr/bin/env python3
"""Install or update the Thinking switch in Open WebUI. Safe to re-run.

Usage:  python3 deploy/openwebui/install_thinking.py     (or: make install-thinking)

1. the `thinking` filter (functions/thinking_filter.py): Active, NOT Global. A global filter
   would show the switch on every model.
2. attach it, off by default, to the raw local model, whose id is the GGUF path llama-server
   reports. Skipped when that model has no Open WebUI entry yet: granting it to a user creates
   one, so run this again after the re-grant that follows a model swap.
The presets carry the filter in their own JSON (models/*.json: Marketplace off by default, the
Interior Designer on by default) and get it from `make install-marketplace` / `install-designer`.

Needs OPENWEBUI_API_KEY (admin) from the environment or deploy/openwebui/.env, and llama-server
up on :8080.
"""
import urllib.parse
from pathlib import Path

import install_function
import owui

HERE = Path(__file__).parent
FILTER_ID = "thinking"


def with_filter(meta: dict, filter_id: str) -> dict:
    """`meta` with `filter_id` added to filterIds, once. Everything else is kept."""
    ids = meta.get("filterIds") or []
    return {**meta, "filterIds": ids if filter_id in ids else [*ids, filter_id]}


def grant_specs(grants: list[dict]) -> list[dict]:
    """Stored grants reduced to the fields an update form takes (drops id, resource, timestamps)."""
    return [{key: grant[key] for key in ("principal_type", "principal_id", "permission")}
            for grant in grants]


def attach_to_local_model() -> None:
    try:
        model_id = owui.local_model_id()
    except OSError as error:  # urllib's URLError is an OSError
        print(f"skipped the local model: llama-server not reachable ({error}). Re-run once it is up.")
        return
    status, model = owui.call("GET", f"/api/v1/models/model?id={urllib.parse.quote(model_id, safe='')}")
    if status != 200:
        print(f"skipped the local model: no Open WebUI entry for {model_id} yet. "
              "Grant it to a user (Admin → Models), then re-run.")
        return
    form = {key: model[key] for key in ("id", "name", "params")}
    form["meta"] = with_filter(model.get("meta") or {}, FILTER_ID)
    # The update replaces the grants, and a form without them answers 500 (v0.10.2), so send back
    # the ones the model has.
    form["access_grants"] = grant_specs(model.get("access_grants") or [])
    owui.ok(*owui.call("POST", "/api/v1/models/model/update", form), "attach to the local model")
    print(f"attached {FILTER_ID} to {model_id}")


def main() -> None:
    install_function.install(HERE / "functions/thinking_filter.py", FILTER_ID, make_global=False)
    attach_to_local_model()


if __name__ == "__main__":
    main()
