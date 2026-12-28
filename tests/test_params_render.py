import json
import tempfile
import unittest
from pathlib import Path

from jalert.policy_render import render


class ParamsRenderTests(unittest.TestCase):
    def test_preview_contains_gated_module_and_no_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "index.html"
            render(out)
            html = out.read_text(encoding="utf-8")
        self.assertIn("参数研究", html)
        self.assertIn("paramsGate", html)
        self.assertIn("cepe-policy-library-v1", html)
        self.assertNotIn("CF_API_TOKEN", html)
        self.assertNotIn("CF_ACCOUNT_ID", html)
        gate = json.loads(html.split('id="paramsGate">', 1)[1].split("</script>", 1)[0])
        self.assertNotIn("password", json.dumps(gate))


if __name__ == "__main__":
    unittest.main()
