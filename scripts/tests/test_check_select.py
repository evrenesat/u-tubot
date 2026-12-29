import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import check_select  # noqa: E402


def write(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class SelectBackendTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        src = "ai-backend/src/utubot"
        write(self.root, f"{src}/__init__.py")
        write(self.root, f"{src}/config.py", "X = 1\n")
        write(self.root, f"{src}/cuts.py", "from utubot import config\n")
        write(self.root, f"{src}/pkg/__init__.py")
        write(self.root, f"{src}/pkg/deep.py", "from . import sibling\n")
        write(self.root, f"{src}/pkg/sibling.py", "Y = 2\n")
        write(self.root, f"{src}/web/ui/a.css", "")
        write(self.root, "ai-backend/tests/__init__.py")
        write(self.root, "ai-backend/tests/conftest.py", "")
        write(self.root, "ai-backend/tests/fakes.py", "")
        write(self.root, "ai-backend/tests/test_cuts.py", "from utubot.cuts import run\n")
        write(self.root, "ai-backend/tests/test_deep.py", "from utubot.pkg.deep import f\n")
        write(self.root, "ai-backend/tests/test_helper.py", "from tests.fakes import F\n")
        write(self.root, "ai-backend/tests/test_unrelated.py", "import json\n")
        write(self.root, "ai-backend/tests/test_reads_file.py", "from pathlib import Path\nP = Path(__file__).parent / 'docs' / 'captions.md'\n")
        write(self.root, "ai-backend/tests/test_reads_source.py", "import pathlib\npathlib.Path('.').rglob('*.py')\n")
        write(self.root, "ai-backend/tests/test_web.py", "WEB = 'web/ui'\nimport pathlib\npathlib.Path(__file__)\n")
        write(self.root, "ai-backend/tests/test_script.py", "import tool_script\n")

    def tearDown(self):
        self._tmp.cleanup()

    def select(self, files):
        return check_select.select_backend_tests(self.root, files)

    def test_unknown_file_list_means_everything(self):
        self.assertIsNone(self.select(None))

    def test_a_module_selects_the_tests_that_reach_it_through_other_modules(self):
        got = self.select(["ai-backend/src/utubot/config.py"])
        self.assertEqual(got, ["tests/test_cuts.py", "tests/test_reads_source.py"])

    def test_a_leaf_module_selects_the_tests_of_its_importers(self):
        got = self.select(["ai-backend/src/utubot/pkg/sibling.py"])
        self.assertEqual(got, ["tests/test_deep.py", "tests/test_reads_source.py"])

    def test_a_test_helper_selects_the_tests_that_import_it(self):
        got = self.select(["ai-backend/tests/fakes.py"])
        self.assertEqual(got, ["tests/test_helper.py", "tests/test_reads_source.py"])

    def test_a_changed_test_selects_itself(self):
        got = self.select(["ai-backend/tests/test_unrelated.py"])
        self.assertEqual(got, ["tests/test_reads_source.py", "tests/test_unrelated.py"])

    def test_the_test_setup_means_everything(self):
        self.assertIsNone(self.select(["ai-backend/tests/conftest.py"]))

    def test_the_dependency_files_and_data_nobody_names_mean_everything(self):
        for rel in ("ai-backend/pyproject.toml", "ai-backend/uv.lock", "ai-backend/prompts/a.txt", "ai-backend/fixtures/x.json"):
            self.assertIsNone(self.select([rel]), rel)

    def test_an_unnamed_backend_image_is_scratch_and_selects_only_the_source_readers(self):
        write(self.root, "ai-backend/frames-a.png", "")
        write(self.root, "ai-backend/tests/fixtures/frame.png", "")
        self.assertEqual(self.select(["ai-backend/frames-a.png"]), ["tests/test_reads_source.py"])
        self.assertEqual(self.select(["ai-backend/tests/fixtures/frame.png"]), ["tests/test_reads_source.py"])

    def test_a_backend_image_a_test_names_is_followed_by_that_test(self):
        write(self.root, "ai-backend/tests/fixtures/frame.png", "")
        write(self.root, "ai-backend/tests/test_frame.py", "FRAME = 'fixtures/frame.png'\n")
        got = self.select(["ai-backend/tests/fixtures/frame.png"])
        self.assertEqual(got, ["tests/test_frame.py", "tests/test_reads_source.py"])

    def test_a_fixture_is_followed_by_the_test_that_names_it(self):
        write(self.root, "ai-backend/tests/fixtures/cases.json", "[]")
        write(self.root, "ai-backend/tests/test_cases.py", "CASES = 'fixtures/cases.json'\n")
        got = self.select(["ai-backend/tests/fixtures/cases.json"])
        self.assertEqual(got, ["tests/test_cases.py", "tests/test_reads_source.py"])

    def test_a_phrase_table_under_src_is_followed_by_the_module_that_names_it(self):
        write(self.root, "ai-backend/src/utubot/voices.py", "TABLE = 'phrases/en.toml'\n")
        write(self.root, "ai-backend/src/utubot/phrases/en.toml", "[hello]\n")
        write(self.root, "ai-backend/tests/test_voices.py", "from utubot.voices import TABLE\n")
        got = self.select(["ai-backend/src/utubot/phrases/en.toml"])
        self.assertEqual(got, ["tests/test_reads_source.py", "tests/test_voices.py"])

    def test_a_data_file_is_followed_through_the_module_that_names_it(self):
        write(self.root, "ai-backend/src/utubot/data.py", "from pathlib import Path\nP = Path(__file__).with_name('values.json')\n")
        write(self.root, "ai-backend/src/utubot/values.json", "{}")
        write(self.root, "ai-backend/src/utubot/user.py", "from utubot import data\n")
        write(self.root, "ai-backend/tests/test_user.py", "from utubot.user import f\n")
        got = self.select(["ai-backend/src/utubot/values.json"])
        self.assertEqual(got, ["tests/test_reads_source.py", "tests/test_user.py"])

    def test_a_data_file_no_source_module_names_means_everything(self):
        write(self.root, "ai-backend/src/utubot/values.json", "{}")
        self.assertIsNone(self.select(["ai-backend/src/utubot/values.json"]))

    def test_a_deleted_module_means_everything(self):
        self.assertIsNone(self.select(["ai-backend/src/utubot/gone.py"]))

    def test_the_contract_selects_the_tests_that_name_it(self):
        write(self.root, "ai-backend/tests/test_contract.py", "# reads ai/CONTRACT.md\nimport json\n")
        got = self.select(["ai/CONTRACT.md"])
        self.assertEqual(got, ["tests/test_contract.py", "tests/test_reads_source.py"])

    def test_a_js_test_needs_no_pytest_file(self):
        self.assertEqual(self.select(["ai-backend/tests/js/a.test.mjs"]), ["tests/test_reads_source.py"])

    def test_a_script_of_the_backend_is_found_by_its_name(self):
        write(self.root, "ai-backend/tests/test_probe.py", "SCRIPT = 'probe_tools.py'\n")
        got = self.select(["ai-backend/scripts/probe_tools.py"])
        self.assertEqual(got, ["tests/test_probe.py", "tests/test_reads_source.py"])

    def test_the_settings_schema_means_everything(self):
        self.assertIsNone(self.select(["ai/settings/schema.json"]))

    def test_a_document_selects_the_tests_that_name_it(self):
        got = self.select(["docs/captions.md"])
        self.assertEqual(got, ["tests/test_reads_file.py", "tests/test_reads_source.py"])

    def test_a_document_nobody_names_selects_only_the_source_readers(self):
        self.assertEqual(self.select(["docs/unknown.md"]), ["tests/test_reads_source.py"])

    def test_a_script_is_found_by_its_import_name(self):
        write(self.root, "scripts/tool_script.py")
        self.assertEqual(self.select(["scripts/tool_script.py"]), ["tests/test_reads_source.py", "tests/test_script.py"])

    def test_a_backend_markdown_file_is_a_document(self):
        self.assertEqual(self.select(["ai-backend/DEVLOG.md"]), ["tests/test_reads_source.py"])

    def test_a_web_asset_selects_the_tests_that_name_the_web_folder(self):
        got = self.select(["ai-backend/src/utubot/web/ui/a.css"])
        self.assertEqual(got, ["tests/test_reads_source.py", "tests/test_web.py"])

    def test_no_backend_file_still_selects_the_source_readers(self):
        self.assertEqual(self.select([]), ["tests/test_reads_source.py"])

    def test_the_real_repository_graph_builds(self):
        paths, graph = check_select.build_graph(SCRIPTS.parent)
        self.assertIn("utubot.config", paths)
        self.assertTrue(graph["utubot.app"])


if __name__ == "__main__":
    unittest.main()
