import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.ai.summary_prompts import SummaryPrompts
from src.ai.summarizer import SYSTEM_PROMPT, Summarizer


class SummaryPromptTests(unittest.TestCase):
    def test_empty_config_preserves_default(self):
        for raw in ("", "  ", "{}", '{"global":" ","courses":{"123":""}}'):
            self.assertEqual(SummaryPrompts.parse(raw).system_prompt(SYSTEM_PROMPT, "123"), SYSTEM_PROMPT)

    def test_course_prompt_uses_id_not_title(self):
        config = SummaryPrompts.parse(json.dumps({"global": "考试明确要求", "courses": {"123": "公式推导", "456": "术语"}}))
        result = config.system_prompt(SYSTEM_PROMPT, "123")
        self.assertTrue(result.startswith(SYSTEM_PROMPT))
        self.assertLess(result.index("考试明确要求"), result.index("公式推导"))
        self.assertNotIn("【课程专属偏好】\n术语", result)
        other = config.system_prompt(SYSTEM_PROMPT, "999")
        self.assertIn("考试明确要求", other)
        self.assertNotIn("公式推导", other)
        self.assertIn("术语", config.system_prompt(SYSTEM_PROMPT, "456"))

    def test_invalid_config_does_not_expose_value(self):
        for raw in ("private invalid text", "[]", '{"unknown":"private"}', '{"courses":[]}', '{"global":42}', '{"courses":{"private":"x"}}', '{"courses":{"1":null}}'):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "SUMMARY_PROMPTS") as ctx:
                SummaryPrompts.parse(raw)
            self.assertNotIn("private", str(ctx.exception))

    def test_utf8_byte_limits(self):
        with self.assertRaisesRegex(ValueError, "UTF-8 bytes"):
            SummaryPrompts.parse(json.dumps({"global": "中" * 4001}, ensure_ascii=False))
        with self.assertRaisesRegex(ValueError, "45000"):
            SummaryPrompts.parse(json.dumps({"courses": {str(i): "a" * 12000 for i in range(4)}}))

    def test_provider_fallback_passes_same_preferences_and_keeps_input(self):
        provider = {"name": "test", "api_key": "fake-key", "base_url": "https://example.invalid", "models": ["first", "second"]}
        result = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="notes"))], usage=None)
        client = Mock()
        client.chat.completions.create.side_effect = [RuntimeError("synthetic failure"), result]
        with patch("src.ai.summarizer.config.SUMMARY_PROMPTS", '{"global":"focus","courses":{"123":"specific"}}'), \
             patch("src.ai.summarizer.config.resolve_model_providers", return_value=[provider]), \
             patch("src.ai.summarizer.OpenAI", return_value=client):
            self.assertEqual(Summarizer().summarize("course", "source material", course_id="123"), ("notes", "test/second"))
        first, second = client.chat.completions.create.call_args_list
        self.assertEqual(first.kwargs["messages"], second.kwargs["messages"])
        messages = second.kwargs["messages"]
        self.assertIn("focus", messages[0]["content"])
        self.assertIn("specific", messages[0]["content"])
        self.assertTrue(messages[1]["content"].endswith("source material"))

    def test_no_config_sends_original_system_prompt(self):
        provider = {"name": "test", "api_key": "fake-key", "base_url": "https://example.invalid", "models": ["model"]}
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="notes"))], usage=None)
        with patch("src.ai.summarizer.config.SUMMARY_PROMPTS", ""), \
             patch("src.ai.summarizer.config.resolve_model_providers", return_value=[provider]), \
             patch("src.ai.summarizer.OpenAI", return_value=client):
            Summarizer().summarize("course", "source material", course_id="123")
        self.assertEqual(client.chat.completions.create.call_args.kwargs["messages"][0]["content"], SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
