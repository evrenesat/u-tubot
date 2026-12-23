import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import check_android_static as cas  # noqa: E402


class AndroidStaticTests(unittest.TestCase):
    def test_wanted_files(self):
        self.assertEqual(cas.wanted("common/src/main/java/A.java"), "java")
        self.assertEqual(cas.wanted("common/src/main/res/values/strings.xml"), "xml")
        self.assertEqual(cas.wanted("smarttubetv/src/main/AndroidManifest.xml"), "xml")
        self.assertIsNone(cas.wanted("exoplayer-amzn-2.10.6/A.java"))
        self.assertIsNone(cas.wanted("docs/a.md"))
        self.assertIsNone(cas.wanted("pom.xml"))

    def test_a_broken_xml_file_is_reported(self):
        original = cas.ROOT
        with tempfile.TemporaryDirectory() as tmp:
            cas.ROOT = Path(tmp)
            try:
                Path(tmp, "good.xml").write_text("<a/>")
                Path(tmp, "bad.xml").write_text("<a>")
                errors = cas.check_xml(["good.xml", "bad.xml"])
            finally:
                cas.ROOT = original
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("bad.xml"))

    def test_javac_failure_returns_its_messages_and_a_missing_javac_is_an_error(self):
        def run(argv, **kwargs):
            return SimpleNamespace(returncode=1, stderr="A.java:1: error: illegal start of expression\n")

        self.assertEqual(cas.check_java(["A.java"], run=run, which=lambda _n: "/usr/bin/javac"), ["A.java:1: error: illegal start of expression"])
        self.assertIn("javac is not installed", cas.check_java(["A.java"], which=lambda _n: None)[0])
        self.assertEqual(cas.check_java([], which=lambda _n: None), [])


if __name__ == "__main__":
    unittest.main()
