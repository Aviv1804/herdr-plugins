#!/usr/bin/env python3
"""Install and remove a plugin's default keys in herdr's config.toml.

Plugins can't declare keys in their manifest, so keys live in config.toml. A
plugin lists them in keybindings.toml, next to its manifest, and runs this file
as its build step:

    python3 ../shared/keybindings/keybindings.py install [plugin_dir]

Only free keys are bound, the config is backed up first, and install runs once
(a state file records that), so keys the user later changes are never put back.
"""
import argparse
import os
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import config_text


@dataclass(frozen=True)
class Binding:
    key: str
    action: str
    description: str


@dataclass(frozen=True)
class Report:
    added: list[Binding] = field(default_factory=list)
    skipped: list[Binding] = field(default_factory=list)
    already_installed: bool = False


class ConfigError(Exception):
    """A TOML file is missing or unreadable; nothing was changed."""


def install(plugin_id: str, bindings: list[Binding]) -> Report:
    sentinel = _sentinel(plugin_id)
    if sentinel.exists():
        return Report(already_installed=True)
    config = config_path()
    text, newline = _read_config(config)
    bound = config_text.bound_keys(text)
    added = [b for b in bindings if b.key not in bound]
    skipped = [b for b in bindings if b.key in bound]
    config.parent.mkdir(parents=True, exist_ok=True)
    sentinel.parent.mkdir(parents=True, exist_ok=True)
    if added:
        _backup(config, plugin_id)
        _write_config(config, config_text.add_block(text, plugin_id, added), newline)
        _reload()
    sentinel.touch()
    return Report(added, skipped)


def uninstall(plugin_id: str) -> bool:
    """Remove the plugin's keys. True if there were any."""
    _sentinel(plugin_id).unlink(missing_ok=True)
    config = config_path()
    if not config.exists():
        return False
    text, newline = _read_config(config)
    cleaned = config_text.remove_block(text, plugin_id)
    if cleaned == text:
        return False
    _backup(config, plugin_id)
    _write_config(config, cleaned, newline)
    _reload()
    return True


def config_path(env: Mapping[str, str] = os.environ, platform: str = sys.platform) -> Path:
    """Where herdr reads config.toml."""
    if env.get("HERDR_CONFIG_PATH"):
        return Path(env["HERDR_CONFIG_PATH"])
    if platform == "win32":
        base = Path(env.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "herdr" / "config.toml"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="keybindings.py", description="Add or remove a plugin's default keys in herdr's config.toml.",
        allow_abbrev=False,
    )
    parser.add_argument("command", choices=["install", "uninstall"])
    parser.add_argument("plugin_dir", nargs="?", default=".", type=Path, help="default: the current folder")
    args = parser.parse_args(argv[1:])
    try:
        plugin_id = _plugin_id(args.plugin_dir)
        if args.command == "uninstall":
            removed = uninstall(plugin_id)
            print(f"{plugin_id}: " + ("removed its keys" if removed else "no keys to remove"))
            return 0
        report = install(plugin_id, _load_bindings(args.plugin_dir))
    except ConfigError as e:
        print(f"keybindings.py: {e}", file=sys.stderr)
        return 1
    if report.already_installed:
        print(f"{plugin_id}: keys were already set up; leaving your config alone.")
    for b in report.added:
        print(f"{plugin_id}: bound {b.key} to {b.action}")
    for b in report.skipped:
        print(f"{plugin_id}: {b.key} is already bound; not binding {b.action} to it.")
    return 0


def _plugin_id(plugin_dir: Path) -> str:
    manifest = plugin_dir / "herdr-plugin.toml"
    try:
        return _load_toml(manifest)["id"]
    except KeyError as e:
        raise ConfigError(f"{manifest} has no id") from e


def _load_bindings(plugin_dir: Path) -> list[Binding]:
    path = plugin_dir / "keybindings.toml"
    try:
        return [Binding(**entry) for entry in _load_toml(path)["binding"]]
    except (KeyError, TypeError) as e:
        raise ConfigError(f"{path} needs [[binding]] tables with key, action and description ({e})") from e


def _load_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"cannot read {path}: {e}") from e


def _sentinel(plugin_id: str) -> Path:
    state = os.environ.get("HERDR_PLUGIN_STATE_DIR")  # not set during herdr's build step
    if not state:
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        else:
            base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
        state = base / plugin_id
    return Path(state) / "keys-installed"


def _read_config(config: Path) -> tuple[str, str]:
    """The config with "\\n" line endings, and the ending to write back."""
    text = config.read_bytes().decode("utf-8") if config.exists() else ""
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{config} is not valid TOML ({e}); leaving it alone.") from e
    return text, newline


def _write_config(config: Path, text: str, newline: str) -> None:
    tomllib.loads(text)  # never write something herdr could not read
    with open(config, "w", encoding="utf-8", newline=newline) as f:  # write through, so a symlink stays one
        f.write(text)


def _backup(config: Path, plugin_id: str) -> None:
    backup = Path(f"{config}.{plugin_id}-backup")
    if config.exists() and not backup.exists():
        backup.write_bytes(config.read_bytes())


def _reload() -> None:
    """Ask a running herdr to pick up the change; it is fine if none is running."""
    try:
        subprocess.run([os.environ.get("HERDR_BIN_PATH") or "herdr", "server", "reload-config"], capture_output=True)
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main(sys.argv))
