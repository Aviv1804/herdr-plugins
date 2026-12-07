"""Tests for the pure config.toml text edits."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config_text import add_block, bound_keys, remove_block  # noqa: E402
from keybindings import Binding  # noqa: E402

ONE = [Binding("prefix+f", "go", "go"), Binding("prefix+g", "stop", "stop")]
TWO = [Binding("prefix+h", "hop", "hop")]


class ConfigTextTest(unittest.TestCase):
    def test_bound_keys_reads_both_kinds_of_binding(self):
        text = ('[keys]\nnew_tab = "prefix+c"\nzoom = ["prefix+z", "prefix+m"]\n'
                '\n[[keys.command]]\nkey = "prefix+g"\ntype = "shell"\ncommand = "ls"\n')
        self.assertEqual(bound_keys(text), {"prefix+c", "prefix+z", "prefix+m", "prefix+g"})

    def test_add_then_remove_round_trips(self):
        for original in ("", "a = 1\n", "a = 1\n\n"):
            with self.subTest(original=original):
                added = add_block(original, "x.one", ONE)
                self.assertIn('command = "x.one.go"', added)
                self.assertEqual(remove_block(added, "x.one"), original)

    def test_removing_one_plugin_leaves_another_intact(self):
        base = "a = 1\n"
        both = add_block(add_block(base, "x.one", ONE), "x.two", TWO)
        self.assertEqual(remove_block(both, "x.one"), add_block(base, "x.two", TWO))
        self.assertEqual(remove_block(both, "x.two"), add_block(base, "x.one", ONE))


if __name__ == "__main__":
    unittest.main()
