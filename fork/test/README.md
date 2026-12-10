# Fork tests

These tests run the plugin in a **real Herdr** and check what happens there: which pane opens, where, what it is called, and what runs in it. One test also uses the **real Claude Code**, to check that a fork continues the conversation. No test needs a login or costs money.

## Run them

You need these on `PATH`. Without Herdr or Claude Code, the tests that use them fail.

- Python 3.11 or newer
- [Herdr](https://herdr.dev) 0.9.5 or newer
- [Claude Code](https://claude.com/claude-code). You don't have to be logged in.

From the root of the repo:

```sh
pip install pytest==9.2.0
python -m pytest fork/test -v
```

CI installs fixed versions of Herdr and Claude Code, set in `.github/workflows/test.yml`, and runs the same command on Linux, macOS and Windows, with Python 3.11 and 3.13.

The tests are safe to run while you use Herdr, even from inside it. Each test that needs a server starts its own, with its own home folder, config and socket, and removes it afterwards.

## How they work

```text
test  ->  starts a temporary Herdr  ->  opens a pane running claude
      ->  runs the plugin           ->  asks Herdr what changed
```

| File | What it is |
| --- | --- |
| `sandbox.py` | Starts and stops the temporary Herdr, opens panes in it, and puts the fake or the real `claude` in them |
| `proxy_herdr.py` | Sits between the plugin and Herdr, records each call and passes it on |
| `fake_anthropic.py` | Answers the real Claude Code in place of Anthropic's API |
| `conftest.py` | The pytest fixtures, such as `sandbox`, `real_claude_sandbox` and `proxy` |

### What is faked

- **The model.** In `test_real_claude.py`, Claude Code is real but talks to a small local server that gives every message the same answer. The server also shows the test which conversation it was sent.
- **Claude, in all other tests.** They only need to know how it was started, so they use a fast fake. It records its directory and arguments, then stays open. Herdr detects it as Claude because of its name. On Windows it must be an `.exe`, so the tests compile it with the C# compiler that is part of Windows.
- **Claude's integration with Herdr, with the fake Claude.** The tests report the session ID to Herdr themselves, with `herdr pane report-agent-session`.
- **What a real Herdr can't do on demand.** `proxy.replace("pane rename", Reply(status=1))` makes one command fail, reply oddly or take too long. All other commands still reach Herdr.

## What is tested

### `test_fork.py`: the whole plugin

- Each of the four actions, started through Herdr as a key does. The fork opens in the right place with focus, is named after the source pane, and starts `claude --resume <id> --fork-session` in the agent's directory, even if the shell's is different.
- Forking an unnamed pane, and forking a fork.
- A plain shell, a Claude with no session ID, a dangerous session ID and a session with no messages are refused. Herdr accepts the notification, and no pane is created.
- An unreadable reply from Herdr is reported in a notification and on stderr.
- An unknown or missing destination is a usage error, and Herdr is never called.

### `test_real_claude.py`: the fork continues the conversation

- Claude is told something, then forked. Herdr's own integration reports both session IDs, and they differ.
- What the fork sends to the model includes the earlier message and answer.
- The source conversation doesn't change.

### `test_herdr_client.py`: talking to Herdr

- Reading a Claude pane, a Claude with no session and a plain shell gives what Herdr itself says.
- If naming the pane or running the command fails, the new pane is really closed.
- A pane that doesn't exist and a server that isn't running give Herdr's own error.
- With made-up replies: malformed agent details, missing fields, replies that aren't JSON, and timeouts.

### `test_claude.py`: when a Claude session can be forked

Needs no Herdr.

- Session IDs that aren't UUIDs are refused, such as `x; rm -rf ~` and `$(id)`. The ID is typed into a shell, so this is the protection against running something else.
- A missing session, one left by another agent, or one with no saved transcript is refused.
- If Claude's projects folder doesn't exist, the fork is allowed and Claude reports any problem itself.

### `test_fork_commands.py`: choosing the agent

Needs no Herdr.

- Each agent gets its own fork command, and an unsupported agent is refused with the right message.

## What is not tested

**Check by hand before a release**

- That the notification is visible. A Herdr with no window accepts it but doesn't show it.

**Known gaps**

- Newer versions of Herdr and Claude Code than the ones CI installs.
- Herdr failing while the plugin shows its failure notification. The plugin currently crashes with a traceback.
- `CLAUDE_CONFIG_DIR` set only in the pane's shell. The plugin can't see it, and may wrongly say the session has no messages.
- A `pane current` reply with a required field missing, such as `pane_id`.

## Add a test

- **Something the user would notice:** add it to `test_fork.py`, using `sandbox`.
- **A new Herdr command:** add it to `test_herdr_client.py`. Use `sandbox` if Herdr can produce the case, and `proxy.replace` only if it can't.
- **A new agent:** add `test_<agent>.py`, modelled on `test_claude.py`, and a fake of the agent to `sandbox.py`.
