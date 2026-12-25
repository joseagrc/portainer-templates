"""Regression tests for the Traefik validator's Weblate-only network rule."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import validate_traefik_templates as validator


class WeblateNetworkRule(unittest.TestCase):
    def test_exclusive_network(self):
        stackfile = "stacks/weblate/docker-compose.yml"
        source = (validator.ROOT / stackfile).read_text()
        catalog = json.loads(validator.TEMPLATES_JSON.read_text())
        template = next(t for t in catalog["templates"] if (t.get("repository") or {}).get("stackfile") == stackfile)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stack = root / stackfile
            stack.parent.mkdir(parents=True)
            index = root / "templates.json"
            with patch.object(validator, "ROOT", root), patch.object(validator, "TEMPLATES_JSON", index):
                for name, compose, default, valid in (
                    ("dedicated", source, "dedicated-ingress", True),
                    ("shared label", source.replace("${WEBLATE_INGRESS_NETWORK:?Set the exclusive external network}", "proxy"), "dedicated-ingress", False),
                    ("shared attachment", source.replace("name: ${WEBLATE_INGRESS_NETWORK}", "name: proxy"), "dedicated-ingress", False),
                    ("shared catalog default", source, "proxy", False),
                ):
                    with self.subTest(name=name):
                        next(e for e in template["env"] if e["name"] == "WEBLATE_INGRESS_NETWORK")["default"] = default
                        index.write_text(json.dumps({"templates": [template]}))
                        stack.write_text(compose)
                        self.assertEqual(not validator.validate_file(stack), valid)
