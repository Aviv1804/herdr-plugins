# Fork

Fork the agent session in the focused [Herdr](https://herdr.dev) pane into a new pane. It works only inside Herdr and adds no hooks to the agent, so running the agent without Herdr is unaffected.

## Supported agents

| Agent | Needs |
| --- | --- |
| Claude Code | Herdr's Claude integration (`herdr integration install claude`), which supplies the session ID |

## Actions

| Action | Opens the fork in |
| --- | --- |
| `hazan.fork.fork-right` | a split to the right |
| `hazan.fork.fork-down` | a split below |
| `hazan.fork.fork-tab` | a new tab |
| `hazan.fork.fork-workspace` | a new workspace |

The fork starts in the directory the agent is running in, takes focus, and its pane is named `⑂` followed by the name of the pane you forked, if it has one. After the agent exits, the pane stays a normal shell.

Before forking, the plugin checks that the pane runs a supported agent, that Herdr reports what its fork command needs, and that the session has a message to fork. If a check fails, nothing is created. If a check or a Herdr call fails, a notification says why, and the same message goes to the plugin log (`herdr plugin log list --plugin hazan.fork`).

Herdr's pop-up notifications are off by default. To see them, add this to `config.toml` and run `herdr server reload-config`:

```toml
[ui.toast]
delivery = "herdr"
```

## Requirements

- Herdr 0.9.5 or newer.
- Python 3.11 or newer.
- Linux, macOS or Windows.

## Install

```sh
herdr plugin install Aviv1804/herdr-plugins/fork --yes
```

Pin a release instead of the default branch:

```sh
herdr plugin install Aviv1804/herdr-plugins/fork --ref fork-v0.1.1 --yes
```

## Keys

The plugin doesn't ship keys, so add the ones you want to Herdr's `config.toml`.
For example:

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

Run `herdr server reload-config` to reload the new keybindings.

## Uninstall

```sh
herdr plugin uninstall hazan.fork
```

Then delete the `hazan.fork` tables from `config.toml`.
