"""A small model's client: compact JSON in replies, and limits of hoi4_advance before the usual cut."""

import needs  # noqa: E402
needs.require_cv2()

import json
import unittest

from hoi4_live import tools  # noqa: F401  (registers tools)
from hoi4_live.tools import registry


class SmallReplyTests(unittest.TestCase):
    def test_reply_json_is_compact_and_complete(self):
        data = {"date": "1936.1.1.12", "rows": [{"a": 1, "b": "é, x: y"}]}
        out = registry.ToolResult("two rows", data).to_mcp()
        summary, body = out["content"][0]["text"].split("\n")
        self.assertEqual(summary, "two rows")
        self.assertEqual(body, '{"date":"1936.1.1.12","rows":[{"a":1,"b":"é, x: y"}]}')
        self.assertEqual(json.loads(body), out["structuredContent"])

    def test_advance_states_the_telemetry_condition_early(self):
        start = registry.get("hoi4_advance").description[:800]
        self.assertIn("need the telemetry mod", start)
        self.assertIn("campaign and background runs refuse to start.", start)


if __name__ == "__main__":
    unittest.main()
