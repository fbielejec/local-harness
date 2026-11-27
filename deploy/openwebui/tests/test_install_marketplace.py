"""Unit tests for the pure parts of install_marketplace.py (no Open WebUI, no network).

Run:  python3 -m unittest discover -s deploy/openwebui/tests
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install_marketplace as im  # noqa: E402

USERS = [
    {"id": "u1", "name": "alex", "email": "alex@example.org"},
    {"id": "u2", "name": "sam", "email": "sam@example.org"},
    {"id": "u3", "name": "sam", "email": "other-sam@example.org"},
    {"id": "u4", "name": "guest", "email": "guest@example.org"},
]


def server(server_id: str, url: str = "http://x") -> dict:
    return {"type": "mcp", "url": url, "info": {"id": server_id}}


class MemberIds(unittest.TestCase):
    def test_matches_by_name_or_email(self):
        self.assertEqual(im.member_ids(USERS, ["alex", "other-sam@example.org"]), ["u1", "u3"])

    def test_an_unknown_member_exits(self):
        with self.assertRaises(SystemExit):
            im.member_ids(USERS, ["nobody"])

    def test_an_ambiguous_name_exits_rather_than_guessing(self):
        with self.assertRaises(SystemExit):
            im.member_ids(USERS, ["sam"])


class WithConnection(unittest.TestCase):
    def test_appends_a_new_server_and_keeps_the_others(self):
        self.assertEqual(im.with_connection([server("other")], server("marketplace")),
                         [server("other"), server("marketplace")])

    def test_replaces_the_server_with_the_same_id_in_place(self):
        updated = server("marketplace", "http://new")
        current = [server("a"), server("marketplace"), server("b")]
        self.assertEqual(im.with_connection(current, updated), [server("a"), updated, server("b")])

    def test_tolerates_connections_without_info(self):
        bare = {"type": "openapi", "url": "http://y"}
        self.assertEqual(im.with_connection([bare], server("marketplace")), [bare, server("marketplace")])


class Preset(unittest.TestCase):
    def test_the_preset_uses_native_tools_from_the_marketplace_server_only(self):
        model = json.loads((im.HERE / "models/marketplace.json").read_text())
        self.assertEqual(model["params"]["function_calling"], "native")
        self.assertEqual(model["meta"]["toolIds"], [f"server:mcp:{im.SERVER_ID}"])
        self.assertFalse(model["meta"]["capabilities"]["builtin_tools"])
        self.assertNotIn("base_model_id", model)  # looked up at install time


if __name__ == "__main__":
    unittest.main()
