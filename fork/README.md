# Fork

Fork the agent session in the focused [Herdr](https://herdr.dev) pane into a new pane. It works only inside Herdr and adds no hooks to the agent, so running the agent without Herdr is unaffected.

## Supported agents

| Agent | Needs |
| --- | --- |
| Claude Code | Herdr's Claude integration (`herdr integration`), which supplies the session ID |

## Actions

| Action | Opens the fork in | Suggested key |
| --- | --- | --- |
| `hazan.fork.fork-right` | a split to the right | `prefix+f` |
| `hazan.fork.fork-down` | a split below | `prefix+shift+f` |
| `hazan.fork.fork-tab` | a new tab | none |
| `hazan.fork.fork-workspace` | a new workspace | none |

The fork starts in the same working directory, takes focus, and its pane is named `⑂ <source tab title>`. After the agent exits, the pane stays a normal shell.

Before forking, the plugin checks that the pane runs a supported agent and that its session can be forked. If a check fails, it shows a notification and creates nothing.

## Requirements

- Herdr 0.9.5 or newer. Herdr's plugin support on Windows is a preview.
- Python 3.11 or newer, available as `python3` (standard library only). On Windows, install it with the [Python install manager](https://docs.python.org/3/using/windows.html).

## Install

```sh
herdr plugin install Aviv1804/herdr-plugins/fork --yes
```

Pin a release instead of the default branch:

```sh
herdr plugin install Aviv1804/herdr-plugins/fork --ref fork-v0.1.1 --yes
```

## Keys

Herdr plugins can't ship keys, so add the ones you want to Herdr's `config.toml` (`~/.config/herdr/config.toml`, or `%APPDATA%\herdr\config.toml` on Windows):

```toml
[[keys.command]]
key = "prefix+f"
type = "plugin_action"
command = "hazan.fork.fork-right"
description = "fork this pane's agent session to the right"

[[keys.command]]
key = "prefix+shift+f"
type = "plugin_action"
command = "hazan.fork.fork-down"
description = "fork this pane's agent session below"
```

Pick other keys if you already use these, then run `herdr server reload-config`.

## Uninstall

```sh
herdr plugin uninstall hazan.fork
```

Then delete the `hazan.fork` tables from `config.toml`.
