import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.agents.default import DefaultAgent
from app.types.schemas import AgentContext
from app.utils import get_prompt_from_md, load_prompt_catalog, render_prompt


class PromptResourceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_render_preserves_json_unicode_and_inserted_untrusted_placeholders(self):
        path = self.root / "message.md"
        path.write_text('\ufeff  {"example": "literal JSON"}\n{text}\nLimit: {limit}\n{optional}  ', encoding="utf-8")
        result = render_prompt(path, text="  bằng chứng {limit}\n", limit=3)
        self.assertEqual(result, '{"example": "literal JSON"}\n  bằng chứng {limit}\n\nLimit: 3\n{optional}')

    def test_prompt_edits_are_read_without_changing_python_or_restarting_loader(self):
        path = self.root / "prompt.md"
        path.write_text("first {value}", encoding="utf-8")
        self.assertEqual(render_prompt(path, value="A"), "first A")
        path.write_text("second {value}", encoding="utf-8")
        self.assertEqual(render_prompt(path, value="B"), "second B")

    def test_required_resources_fail_clearly_and_legacy_fallback_still_works(self):
        path = self.root / "missing.md"
        with self.assertRaises(FileNotFoundError):
            render_prompt(path)
        self.assertEqual(get_prompt_from_md(path, "legacy fallback"), "legacy fallback")
        path.write_text(" \n\t", encoding="utf-8")
        with self.assertRaises(ValueError):
            render_prompt(path)

    def test_catalog_preserves_exact_message_whitespace_and_rejects_wrong_shapes(self):
        path = self.root / "messages.json"
        expected = {"instruction": "  Tiếng Việt\n{value}  "}
        path.write_text("\ufeff" + json.dumps(expected, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(load_prompt_catalog(path), expected)
        for invalid in ([], {"instruction": 1}, {"instruction": " \n"}):
            with self.subTest(invalid=invalid):
                path.write_text(json.dumps(invalid), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_prompt_catalog(path)

    def test_default_fallback_and_request_suffix_are_file_backed_without_payload_changes(self):
        agent = DefaultAgent(None)
        agent.prompt_file = self.root / "missing.md"
        fallback = Path(__file__).resolve().parents[1] / "app/agents/default/fallback_prompt.md"
        expected = fallback.read_text(encoding="utf-8").strip()
        instruction = "  user data {instructions}\n"
        messages = agent._build_messages("current", AgentContext(system_prompt=instruction))
        self.assertEqual(messages[0]["content"], expected + "\n\nHướng dẫn hệ thống bổ sung từ yêu cầu:\n" + instruction)
        self.assertEqual(messages[-1], {"role": "user", "content": "current"})


if __name__ == "__main__":
    unittest.main()
