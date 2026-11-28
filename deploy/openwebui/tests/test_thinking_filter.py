"""Unit tests for the Thinking switch (functions/thinking_filter.py). Needs pydantic, so run
them where Open WebUI's deps are:  make test-openwebui
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "functions"))
import thinking_filter as tf  # noqa: E402

GGUF = "/home/u/models/models--unsloth--Qwen3.6-35B-A3B-MTP-GGUF/snapshots/abc/Qwen3.6-UD-IQ4_XS.gguf"
LOCAL = {"id": GGUF, "info": {"base_model_id": None}}
LOCAL_PRESET = {"id": "marketplace", "info": {"base_model_id": GGUF}}
OPENAI_PRESET = {"id": "interior-designer", "info": {"base_model_id": "gpt-5.6-sol"}}
BODY = {"model": "x", "messages": [{"role": "user", "content": "hi"}], "stream": True}


class Local(unittest.TestCase):
    def test_turns_thinking_on_with_the_thinking_sampling(self):
        body = tf.Filter().inlet(dict(BODY), __model__=LOCAL)
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": True})
        self.assertEqual(body["temperature"], 1.0)
        self.assertEqual(body["presence_penalty"], 0.0)
        self.assertEqual(body["messages"], BODY["messages"])

    def test_a_preset_on_the_local_model_counts_as_local(self):
        body = tf.Filter().inlet(dict(BODY), __model__=LOCAL_PRESET)
        self.assertTrue(body["chat_template_kwargs"]["enable_thinking"])
        self.assertNotIn("reasoning", body)

    def test_keeps_other_template_kwargs(self):
        body = tf.Filter().inlet({**BODY, "chat_template_kwargs": {"x": 1}}, __model__=LOCAL)
        self.assertEqual(body["chat_template_kwargs"], {"x": 1, "enable_thinking": True})

    def test_sends_the_effort_only_when_a_valve_sets_it(self):
        f = tf.Filter()
        self.assertNotIn("reasoning_effort", f.inlet(dict(BODY), __model__=LOCAL)["chat_template_kwargs"])
        f.valves.local_effort = "low"
        self.assertEqual(f.inlet(dict(BODY), __model__=LOCAL)["chat_template_kwargs"]["reasoning_effort"], "low")


class OpenAI(unittest.TestCase):
    def test_sets_the_responses_api_effort_and_nothing_llama_specific(self):
        body = tf.Filter().inlet(dict(BODY), __model__=OPENAI_PRESET)
        self.assertEqual(body["reasoning"], {"effort": "high"})
        for key in ("chat_template_kwargs", "top_k", "min_p", "temperature", "presence_penalty"):
            self.assertNotIn(key, body)

    def test_the_effort_follows_the_valve(self):
        f = tf.Filter()
        f.valves.openai_effort = "low"
        self.assertEqual(f.inlet(dict(BODY), __model__=OPENAI_PRESET)["reasoning"], {"effort": "low"})


if __name__ == "__main__":
    unittest.main()
