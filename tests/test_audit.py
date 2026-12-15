import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gt_nit_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        self.assertEqual(claims("We validate the Guatemalan NIT."), (True, False))
        self.assertEqual(claims("NIT validation is supported."), (True, False))
        self.assertEqual(claims("It does not validate NIT numbers."), (False, True))
        self.assertEqual(claims("No NIT checking is performed."), (False, True))
        self.assertEqual(
            claims("Does not validate nit; verify nit number."), (True, True))
        self.assertEqual(claims(prose("```\nvalidate nit\n```")), (False, False))
        self.assertEqual(claims("Unrelated prose."), (False, False))

    def test_evidence(self):
        for source in (
            "import stdnum.gt.nit\nstdnum.gt.nit.validate(x)",
            "from stdnum.gt import nit as card\ncard.is_valid(x)",
            "from stdnum.gt.nit import validate as check\ncheck(x)",
            "from custom import is_valid_nit\nis_valid_nit(x)",
            "obj.check_guatemalan_tax_number(x)",
        ):
            self.assertTrue(evidence(source), source)
        for source in (
            "from stdnum.gt.nit import validate\nvalidate = other\nvalidate(x)",
            "from stdnum.gt import nit\nnit = other\nnit.validate(x)",
            "def validate(x): pass\nvalidate(x)",
            "broken !",
        ):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "README.md").write_text("We validate NIT numbers.\n")
            (root / "tests").mkdir()
            (root / "tests/test_sample.py").write_text(
                "from stdnum.gt.nit import validate\nvalidate(x)\n")
            self.assertEqual(audit(root)["findings"][0]["severity"], "MEDIUM")
            cmd = [sys.executable, "-m", "gt_nit_validation_claim_audit",
                   "audit", temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))

            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True,
                                      capture_output=True)

            finding = "documented-gt-nit-validation-claim-false"
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run("--fail-on", finding).returncode, 1)
            self.assertEqual(run("--ignore", finding).returncode, 0)
            self.assertEqual(
                json.loads(run("--json", "--verbose").stdout)["findings"][0]["id"],
                finding)
            (root / "app.py").write_text(
                "from stdnum.gt.nit import is_valid\nis_valid(x)\n")
            (root / "README.md").write_text("It does not validate NIT.\n")
            self.assertEqual(audit(root)["findings"][0]["id"],
                             "documented-no-gt-nit-validation-claim-false")
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run("--bad").returncode, 1)
            self.assertEqual(run(str(root / "missing")).returncode, 1)

    def test_self_audit(self):
        self.assertFalse(audit(ROOT)["findings"])
        self.assertEqual(
            claims(prose((ROOT / "README.md").read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        result = subprocess.run(
            [sys.executable, "-m", "gt_nit_validation_claim_audit", "--version"],
            env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "0.1.0"))


@unittest.skipUnless(importlib.util.find_spec("stdnum"),
                     "python-stdnum not installed")
class LiveFacts(unittest.TestCase):
    def test_nit(self):
        from stdnum.gt import nit
        from stdnum.exceptions import (
            InvalidChecksum, InvalidFormat, InvalidLength)
        for name in ("validate", "is_valid", "compact", "format",
                     "calc_check_digit"):
            self.assertTrue(callable(getattr(nit, name)), name)
        for name in ("split", "mask", "info", "checksum"):
            self.assertFalse(hasattr(nit, name), name)
        self.assertEqual(nit.validate("576937-K"), "576937K")
        self.assertEqual(nit.validate("576937-k"), "576937K")
        self.assertEqual(nit.validate("7108-0"), "71080")
        self.assertEqual(nit.validate("0007108-0"), "71080")
        self.assertEqual(nit.compact(" 576937-K "), "576937K")
        self.assertEqual(nit.format("39525503"), "3952550-3")
        self.assertEqual(nit.calc_check_digit("576937"), "K")
        self.assertEqual(nit.calc_check_digit("7108"), "0")
        self.assertTrue(nit.is_valid("576937K"))
        cases = (
            (InvalidLength, ("", "1", "1234567890123")),
            (InvalidFormat, ("57693A-K", "576937-X")),
            (InvalidChecksum, ("8977112-0", "576937-0")),
        )
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    nit.validate(value)
                self.assertFalse(nit.is_valid(value))


if __name__ == "__main__":
    unittest.main()
