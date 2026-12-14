# Agent instructions

This repo is Mise-managed project, see [mise.toml](./mise.toml) for the list of tools managed by Mise.

## Herdr terminals

For delegated implementation or review, coordination with an existing child agent, or long-running terminal work, use Herdr: read `~/.agents/skills/herdr-core/SKILL.md` and run `hc --skill`. Follow its CLI instructions instead of repeating them here.

- At the start of a delegated task, check `HC_TERMINAL_ID`. When set, this process is running in Herdr; use that terminal identity for parent communication. If the task expects a Herdr terminal but the variable is missing, report the mismatch to the parent instead of switching to Codex TUI messaging or another agent tool. For a direct task with no Herdr context, follow the skill's ask-once rule before using Herdr.
- Reuse the existing `implementer` and `reviewer` terminals. Create another terminal only for persistent work that neither can handle; run short commands in the current terminal.
- For a new task or phase, clear the reused agent's context with the Codex TUI `/new` command before sending the task. `hc send <terminal> '/new'` is a chat message, not a TUI command. Type it with direct keys: `hc keys <terminal> /`, then `hc keys <terminal> n e w enter`. If Codex asks where to run the new conversation, inspect the prompt and choose **Use current Git worktree** (press `enter` when it is the selected first option); do not create another worktree, branch, or PR. Wait for the new conversation screen, then use `hc read --lines 0 <terminal>` to confirm the visible prompt is fresh and the old conversation is gone. The terminal history and `hc get` launch `argv` may still show old text; do not treat those as the active context. Only then send the task with the repository's absolute path, intended branch, scope, and review requirement.
- Before implementation, confirm the agent received the task in its Herdr terminal and require it to check the actual working directory, branch, and status. Terminal titles and launch directories can be stale; have it switch to the requested checkout before editing.
- When sending shell text through `hc send`, avoid double-quoted prompts containing backticks or `$()` because the local shell may execute them. Use safe quoting and verify the delivered task text.
- Assign reviews to the existing `reviewer` terminal with the exact commit or diff and review scope; wait for its verdict before reporting acceptance or taking the next gated action.
- If `hc` reports a sandbox or permission error, use the harness's approved elevated command path; ask once only if Herdr access has not already been authorized.
