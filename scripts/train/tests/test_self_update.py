import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import driver  # noqa: E402
import self_update as su  # noqa: E402
import train  # noqa: E402

# What the repository holds, by path: the files the train runs, the two device installers and the two units.
REPO = {
    "scripts/train/train.py": "RULES = 'old'\n",
    "scripts/train/driver.py": "print('train: live: the copy runs')\n",
    "scripts/train/deploy_check.py": "OK = 'ok'\n",
    "scripts/train/self_update.py": "NAME = 'old'\n",
    "scripts/utubot_ci_changes.py": "PREFIX = 'ai-backend/'\n",
    "scripts/devices/tv-install": "#!/bin/sh\necho old tv\n",
    "scripts/devices/phone-install": "#!/bin/sh\necho old phone\n",
    "scripts/train/systemd/utubot-train.service": "[Unit]\nDescription=old\n",
    "scripts/train/systemd/utubot-train.timer": "[Timer]\nOnCalendar=old\n",
}
BROKEN = "this is not python ((\n"


class SelfUpdateTests(unittest.TestCase):
    """A real mirror and a real installed copy: the check really runs the staged `driver.py status`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = root / "mirror"
        self.repo.mkdir()
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.git("init", "-q", "-b", "main", str(self.repo))
        for path, text in REPO.items():
            self.write(self.repo / path, text)
        self.git("add", ".")
        self.git("commit", "-q", "-m", "first")
        self.lib, self.tools, self.units = root / "lib", root / "tools", root / "units"
        self.patches = [
            (su, "MIRROR", self.repo),
            (su, "LIB", self.lib),
            (su, "TOOLS_DIR", self.tools),
            (su, "UNITS_DIR", self.units),
            (su, "STATE_DIR", root / "state"),
            (su, "PREVIOUS", root / "state" / "previous"),
            (driver, "STATE_DIR", root / "state"),
        ]
        self.saved = [(module, name, getattr(module, name)) for module, name, _ in self.patches]
        for module, name, value in self.patches:
            setattr(module, name, value)
        su.STATE_DIR.mkdir(parents=True, exist_ok=True)
        for folder, entries in ((self.lib, su.CODE), (self.tools, su.TOOLS), (self.units, su.UNITS)):
            folder.mkdir(parents=True)
            for name, path in entries:
                (folder / name).write_text(REPO[path])

    def tearDown(self):
        for module, name, value in self.saved:
            setattr(module, name, value)
        self.tmp.cleanup()

    def git(self, *args):
        done = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def write(self, path: Path, text: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def change(self, path: str, text: str) -> str:
        """One commit on main that changes `path`; returns the new commit."""
        self.write(self.repo / path, text)
        self.git("add", ".")
        self.git("commit", "-q", "-m", f"change {path}")
        return self.git("rev-parse", "HEAD")

    def test_the_same_files_do_nothing(self):
        result = su.update()
        self.assertEqual(result, su.Result(self.git("rev-parse", "HEAD")))
        self.assertEqual((self.lib / "driver.py").read_text(), REPO["scripts/train/driver.py"])
        self.assertFalse(su.PREVIOUS.exists())

    def test_a_change_installs_the_new_files_and_names_the_commit(self):
        self.change("scripts/train/train.py", "RULES = 'new'\n")
        self.change("scripts/devices/tv-install", "#!/bin/sh\necho new tv\n")
        commit = self.git("rev-parse", "HEAD")
        result = su.update()
        self.assertTrue(result.updated)
        self.assertEqual(result.commit, commit)
        self.assertIn(commit[:7], result.line)
        self.assertEqual((self.lib / "train.py").read_text(), "RULES = 'new'\n")
        self.assertEqual((self.tools / "tv-install").read_text(), "#!/bin/sh\necho new tv\n")
        self.assertEqual((su.PREVIOUS / "train.py").read_text(), REPO["scripts/train/train.py"])
        self.assertEqual((self.lib / "train.py").stat().st_mode & 0o777, 0o644)
        self.assertEqual((self.tools / "tv-install").stat().st_mode & 0o777, 0o755)

    def test_a_copy_that_does_not_run_is_not_installed(self):
        self.change("scripts/train/driver.py", BROKEN)
        result = su.update()
        self.assertFalse(result.updated)
        self.assertEqual(result.commit, "")
        self.assertIn("does not run", result.line)
        self.assertEqual((self.lib / "driver.py").read_text(), REPO["scripts/train/driver.py"])
        self.assertFalse(su.PREVIOUS.exists())

    def test_a_running_gate_worker_postpones_the_update(self):
        self.change("scripts/train/train.py", "RULES = 'new'\n")
        result = su.update(worker_up=True)
        self.assertFalse(result.updated)
        self.assertEqual(result.commit, "")
        self.assertIn("gate worker", result.line)
        self.assertEqual((self.lib / "train.py").read_text(), REPO["scripts/train/train.py"])
        self.assertFalse(su.PREVIOUS.exists())

    def test_only_the_units_changed_asks_for_a_person(self):
        self.change("scripts/train/systemd/utubot-train.timer", "[Timer]\nOnCalendar=new\n")
        result = su.update()
        self.assertFalse(result.updated)
        self.assertEqual(result.commit, self.git("rev-parse", "HEAD"))
        self.assertIn("install.sh", result.line)
        self.assertEqual((self.units / "utubot-train.timer").read_text(), REPO["scripts/train/systemd/utubot-train.timer"])

    def test_a_mirror_without_main_says_nothing(self):
        self.git("update-ref", "-d", "refs/heads/main")
        self.assertEqual(su.update(), su.Result())

    def test_a_copy_of_the_train_that_is_on_this_branch_runs(self):
        """The real files, staged the way install.sh puts them: the check really imports and runs them."""
        here = Path(__file__).resolve().parent.parent
        for repo_path, local in (("scripts/train/train.py", "train.py"), ("scripts/train/driver.py", "driver.py"),
                                 ("scripts/train/deploy_check.py", "deploy_check.py"),
                                 ("scripts/train/self_update.py", "self_update.py"),
                                 ("scripts/utubot_ci_changes.py", "../utubot_ci_changes.py")):
            self.write(self.repo / repo_path, (here / local).read_text(encoding="utf-8"))
        self.git("add", ".")
        self.git("commit", "-q", "-m", "the real train")
        with unittest.mock.patch.dict(os.environ, {"UTUBOT_TRAIN_DIR": str(su.STATE_DIR)}):
            result = su.update()
        self.assertTrue(result.updated)
        self.assertEqual((self.lib / "driver.py").read_text(), (here / "driver.py").read_text(encoding="utf-8"))

    def test_every_file_goes_in_by_a_rename_inside_its_own_directory(self):
        """A rename from the staging directory would cross filesystems; a truncate-and-write would leave a half file behind."""
        self.change("scripts/train/train.py", "RULES = 'new'\n")
        renamed = []
        replace = os.replace

        def record(src, dst):
            renamed.append((Path(src), Path(dst)))
            return replace(src, dst)

        with unittest.mock.patch.object(su.os, "replace", record):
            result = su.update()
        self.assertTrue(result.updated)
        self.assertEqual(len(renamed), len(su.CODE) + len(su.TOOLS))
        for src, dst in renamed:
            self.assertEqual(src.parent, dst.parent)
            self.assertTrue(src.name.startswith(f".{dst.name}."), src.name)
        self.assertEqual((self.lib / "train.py").read_text(), "RULES = 'new'\n")
        self.assertEqual([path.name for path in self.lib.iterdir() if path.name.startswith(".")], [])

    def test_a_swap_that_fails_leaves_every_installed_file_whole(self):
        self.change("scripts/train/train.py", "RULES = 'new'\n")
        replace = os.replace

        def refuse(src, dst):
            if Path(dst).name == "driver.py":
                raise OSError(28, "No space left on device")
            return replace(src, dst)

        with unittest.mock.patch.object(su.os, "replace", refuse):
            result = su.update()
        self.assertFalse(result.updated)
        self.assertEqual(result.commit, "")
        self.assertIn("could not update", result.line)
        self.assertEqual((self.lib / "train.py").read_text(), "RULES = 'new'\n")
        self.assertEqual((self.lib / "driver.py").read_text(), REPO["scripts/train/driver.py"])
        self.assertEqual((self.lib / "train.py").stat().st_mode & 0o777, 0o644)
        self.assertEqual((su.PREVIOUS / "train.py").read_text(), REPO["scripts/train/train.py"])
        self.assertEqual([path.name for path in self.lib.iterdir() if path.name.startswith(".")], [])

    def test_a_command_that_is_missing_or_too_slow_says_which(self):
        def missing(argv, **kwargs):
            raise FileNotFoundError(argv[0])

        def slow(argv, **kwargs):
            raise subprocess.TimeoutExpired(argv[0], 60)

        self.assertEqual(su.sh(["git"], run=missing)[0], 127)
        self.assertEqual(su.sh(["git"], run=slow)[0], 124)
        self.assertEqual(su.head(run=missing), "")
        self.assertIsNone(su.blob("abc1234", "scripts/train/train.py", run=slow))

    def test_the_status_record_names_the_commit_and_the_line(self):
        commit = self.change("scripts/train/train.py", "RULES = 'new'\n")
        update = su.update()
        record = driver.status_record(train.Facts(), {}, "idle", update=update)
        self.assertEqual(record["train_commit"], commit)
        self.assertEqual(record["train_update"], update.line)

    def test_a_tick_that_could_not_tell_keeps_the_commit_it_knew(self):
        (su.STATE_DIR / "status.json").write_text('{"train_commit": "abc1234"}')
        self.assertEqual(driver.keep_commit(su.Result(line="the copy does not run")).commit, "abc1234")
        self.assertEqual(driver.keep_commit(su.Result(commit="def5678")).commit, "def5678")


if __name__ == "__main__":
    unittest.main()