"""Edit config.toml as text, so the user's comments and layout survive.

Private to keybindings. Takes text and returns text; never touches files.
"""
import json
import re
import tomllib

_HEADER = re.compile(r"^\s*\[")


def marker(plugin_id: str) -> str:
    return f"# {plugin_id} keys. Remove them with: keybindings.py uninstall"


def bound_keys(text: str) -> set[str]:
    """Every key already bound: [keys] values and [[keys.command]] entries."""
    bound = set()
    for name, value in tomllib.loads(text).get("keys", {}).items():
        if name == "command":
            bound.update(c.get("key") for c in value if isinstance(c, dict))
        elif isinstance(value, str):
            bound.add(value)
        elif isinstance(value, list):
            bound.update(v for v in value if isinstance(v, str))
    return bound


def add_block(text: str, plugin_id: str, bindings) -> str:
    """Append a marked block with one [[keys.command]] table per binding."""
    tables = [
        f'[[keys.command]]\nkey = {_string(b.key)}\ntype = "plugin_action"\n'
        f'command = {_string(f"{plugin_id}.{b.action}")}\ndescription = {_string(b.description)}\n'
        for b in bindings
    ]
    lead = ""
    if text:
        lead = ("" if text.endswith("\n") else "\n") + "\n"  # one blank line before the block
    return text + lead + marker(plugin_id) + "\n" + "\n".join(tables)


def _string(value: str) -> str:
    """A quoted TOML string (JSON escaping is valid TOML)."""
    return json.dumps(value, ensure_ascii=False)


def remove_block(text: str, plugin_id: str) -> str:
    """Remove the plugin's marker and every [[keys.command]] table bound to its actions."""
    ours = re.compile(rf'^\s*command\s*=\s*"{re.escape(plugin_id)}\.', re.MULTILINE)
    lines = [line for line in text.splitlines(keepends=True) if line.rstrip("\n") != marker(plugin_id)]

    out = []
    for chunk in _tables(lines):
        if not (chunk and chunk[0].strip() == "[[keys.command]]" and ours.search("".join(chunk))):
            out.extend(chunk)
            continue
        if out and not out[-1].strip():  # the one blank line that led into our block
            out.pop()
        # The table ends at its last setting; blank lines and comments after it are not ours.
        end = max(i for i, line in enumerate(chunk) if line.strip() and not line.lstrip().startswith("#"))
        out.extend(chunk[end + 1:])
    return "".join(out)


def _tables(lines):
    """The preamble, then each table from its header to the line before the next header."""
    chunk = []
    for line in lines:
        if _HEADER.match(line) and chunk:
            yield chunk
            chunk = []
        chunk.append(line)
    yield chunk
