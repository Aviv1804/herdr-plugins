"""Behavior tests for keybindings.py: a temp plugin folder and config.toml. No real herdr needed."""
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from keybindings import config_path  # noqa: E402

CLI = HERE.parent / "keybindings.py"
MANIFEST = 'id = "hazan.fork"\n'
BINDINGS = """
[[binding]]
key = "prefix+f"
action = "fork-right"
description = "fork to the right"

[[binding]]
key = "prefix+shift+f"
action = "fork-down"
description = "fork below"
"""
BASE = 'onboarding = false\n\n[keys]\nfocus_pane_left = "prefix+left"\n'


class KeysTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cfg = self.tmp / "config.toml"
        self.cfg.write_text(BASE)
        self.plugin = self.tmp / "plugin"
        self.plugin.mkdir()
        (self.plugin / "herdr-plugin.toml").write_text(MANIFEST)
        (self.plugin / "keybindings.toml").write_text(BINDINGS)

    def run_keys(self, command="install", cfg=None):
        env = dict(
            os.environ,
            HERDR_CONFIG_PATH=str(cfg or self.cfg),
            # Isolation: even if the override were ignored, nothing real is reachable.
            APPDATA=str(self.tmp / "appdata"),
            LOCALAPPDATA=str(self.tmp / "localappdata"),
            HOME=str(self.tmp / "home"),
            XDG_CONFIG_HOME=str(self.tmp / "xdg-config"),
            XDG_STATE_HOME=str(self.tmp / "xdg-state"),
            HERDR_BIN_PATH="/nonexistent/herdr",
            HERDR_PLUGIN_STATE_DIR=str(self.tmp / "state"),
        )
        return subprocess.run(
            [sys.executable, str(CLI), command], cwd=self.plugin, env=env, capture_output=True, text=True
        )

    def text(self):
        return self.cfg.read_text()

    def test_only_the_given_config_is_touched(self):
        self.run_keys()
        self.assertFalse((self.tmp / "xdg-config").exists())

    def test_unknown_argument_changes_nothing(self):
        for arg in ("delete", "inst"):
            with self.subTest(arg=arg):
                self.assertEqual(self.run_keys(arg).returncode, 2)
                self.assertEqual(self.text(), BASE)

    # --- add
    def test_adds_default_keys(self):
        r = self.run_keys()
        self.assertEqual(r.returncode, 0, r.stderr)
        t = self.text()
        self.assertIn('key = "prefix+f"', t)
        self.assertIn('command = "hazan.fork.fork-right"', t)
        self.assertIn('key = "prefix+shift+f"', t)
        self.assertIn('command = "hazan.fork.fork-down"', t)
        self.assertNotIn("fork-tab", t)
        self.assertNotIn("fork-workspace", t)
        self.assertIn('focus_pane_left = "prefix+left"', t)

    def test_backs_up_the_original(self):
        self.run_keys()
        self.assertEqual(Path(f"{self.cfg}.hazan.fork-backup").read_text(), BASE)

    def test_skips_a_key_that_is_already_bound(self):
        self.cfg.write_text('[keys]\nnew_tab = "prefix+f"\n')
        self.run_keys()
        t = self.text()
        self.assertNotIn("hazan.fork.fork-right", t)
        self.assertIn('new_tab = "prefix+f"', t)
        self.assertIn('key = "prefix+shift+f"', t)

    def test_second_run_changes_nothing(self):
        self.run_keys()
        after_first = self.text()
        self.run_keys()
        self.assertEqual(self.text(), after_first)

    def test_a_removed_key_is_not_re_added(self):
        self.run_keys()
        paragraphs = self.text().split("\n\n")
        self.cfg.write_text("\n\n".join(p for p in paragraphs if "prefix+shift+f" not in p))
        self.run_keys()
        self.assertNotIn('key = "prefix+shift+f"', self.text())

    def test_creates_the_config_when_missing(self):
        self.cfg.unlink()
        self.run_keys()
        self.assertIn('key = "prefix+f"', self.text())

    def test_symlinked_config_stays_a_symlink(self):
        real = self.tmp / "real.toml"
        real.write_text("a = 1\n")
        link = self.tmp / "link.toml"
        link.symlink_to(real)
        self.run_keys(cfg=link)
        self.assertTrue(link.is_symlink())
        self.assertIn("hazan.fork.fork-right", real.read_text())
        self.run_keys("uninstall", cfg=link)
        self.assertTrue(link.is_symlink())
        self.assertNotIn("hazan.fork", real.read_text())

    def test_invalid_config_is_left_untouched(self):
        self.cfg.write_text("this is = = not toml\n")
        r = self.run_keys()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.text(), "this is = = not toml\n")

    # --- remove
    def test_remove_restores_original_and_keeps_other_plugins_keys(self):
        other = '\n[[keys.command]]\nkey = "prefix+g"\ntype = "plugin_action"\ncommand = "other.plugin.act"\n'
        self.cfg.write_text(BASE + other)
        before = self.text()
        self.run_keys()
        self.run_keys("uninstall")
        self.assertEqual(self.text(), before)
        self.assertNotIn("hazan.fork", self.text())

    def test_remove_keeps_comments_that_follow_our_keys(self):
        self.run_keys()
        self.cfg.write_text(self.text() + "\n# my own note\n[theme]\nname = \"terminal\"\n")
        self.run_keys("uninstall")
        self.assertIn("# my own note", self.text())
        self.assertNotIn("hazan.fork", self.text())

    def test_remove_restores_a_config_ending_in_a_blank_line(self):
        self.cfg.write_text("a = 1\n\n")
        self.run_keys()
        self.run_keys("uninstall")
        self.assertEqual(self.text(), "a = 1\n\n")

    def test_remove_is_a_noop_when_nothing_was_added(self):
        self.run_keys("uninstall")
        self.assertEqual(self.text(), BASE)

    def test_plugin_folder_can_be_passed_as_an_argument(self):
        env = dict(os.environ, HERDR_CONFIG_PATH=str(self.cfg), HERDR_BIN_PATH="/nonexistent/herdr",
                   HERDR_PLUGIN_STATE_DIR=str(self.tmp / "state"), HOME=str(self.tmp / "home"))
        subprocess.run([sys.executable, str(CLI), "install", str(self.plugin)], env=env, cwd=self.tmp, check=True,
                       capture_output=True)
        self.assertIn("hazan.fork.fork-right", self.text())

    def test_quotes_in_a_description_stay_valid_toml(self):
        (self.plugin / "keybindings.toml").write_text(
            """[[binding]]\nkey = "prefix+f"\naction = "go"\ndescription = 'say "hi"'\n""")
        r = self.run_keys()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tomllib.loads(self.text())["keys"]["command"][0]["description"], 'say "hi"')

    def test_unreadable_bindings_file_changes_nothing(self):
        for content in (None, "= =", '[[binding]]\nkey = "prefix+f"\n'):
            with self.subTest(content=content):
                bindings = self.plugin / "keybindings.toml"
                bindings.unlink(missing_ok=True)
                if content is not None:
                    bindings.write_text(content)
                r = self.run_keys()
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(self.text(), BASE)

    def test_windows_line_endings_are_kept(self):
        original = BASE.replace("\n", "\r\n").encode()
        self.cfg.write_bytes(original)
        self.run_keys()
        installed = self.cfg.read_bytes()
        self.assertIn(b"hazan.fork.fork-right", installed)
        self.assertEqual(installed.count(b"\n"), installed.count(b"\r\n"))
        self.run_keys("uninstall")
        self.assertEqual(self.cfg.read_bytes(), original)

    def test_config_location_per_platform(self):
        env = {"APPDATA": "/roaming", "XDG_CONFIG_HOME": "/xdg"}
        self.assertEqual(config_path(env, "win32"), Path("/roaming/herdr/config.toml"))
        self.assertEqual(config_path(env, "linux"), Path("/xdg/herdr/config.toml"))
        self.assertEqual(config_path({}, "darwin"), Path.home() / ".config/herdr/config.toml")
        self.assertEqual(config_path({**env, "HERDR_CONFIG_PATH": "/my.toml"}, "win32"), Path("/my.toml"))

    def test_remove_then_install_adds_the_keys_again(self):
        self.run_keys()
        self.run_keys("uninstall")
        self.run_keys()
        self.assertIn('key = "prefix+f"', self.text())


if __name__ == "__main__":
    unittest.main()
