"""Unit tests for the pure part of install_thinking.py (no Open WebUI, no network).

Run:  python3 -m unittest discover -s deploy/openwebui/tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install_thinking as it  # noqa: E402


class WithFilter(unittest.TestCase):
    def test_adds_the_filter_and_keeps_the_rest_of_meta(self):
        meta = {"capabilities": {"vision": True}, "filterIds": ["other"]}
        self.assertEqual(it.with_filter(meta, "thinking"),
                         {"capabilities": {"vision": True}, "filterIds": ["other", "thinking"]})

    def test_is_idempotent(self):
        self.assertEqual(it.with_filter({"filterIds": ["thinking"]}, "thinking"),
                         {"filterIds": ["thinking"]})

    def test_works_on_meta_without_filters(self):
        self.assertEqual(it.with_filter({"filterIds": None}, "thinking"), {"filterIds": ["thinking"]})


class GrantSpecs(unittest.TestCase):
    def test_keeps_only_the_form_fields(self):
        stored = [{"id": "g1", "resource_type": "model", "resource_id": "/m.gguf", "principal_type": "user",
                   "principal_id": "u1", "permission": "read", "created_at": 1}]
        self.assertEqual(it.grant_specs(stored),
                         [{"principal_type": "user", "principal_id": "u1", "permission": "read"}])


if __name__ == "__main__":
    unittest.main()
