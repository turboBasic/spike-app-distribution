# Agent instructions

This repo is Mise-managed project, see [mise.toml](./mise.toml) for the list of tools managed by Mise.

## Herdr terminals

For delegated implementation or review, coordination with an existing child agent, or long-running terminal work, use Herdr: read `~/.agents/skills/herdr-core/SKILL.md` and run `hc --skill`. Follow its CLI instructions instead of repeating them here.

Project role definitions live in `.codex/agents/*.toml` (Codex) and `.claude/agents/*.md` (Claude Code YAML frontmatter). These define custom subagents; they do not automatically change a primary Codex terminal. When assigning work to the long-running Herdr terminals, clear context at a new-task boundary as described below, then name the applicable role file in the first task prompt and require the terminal to read it and apply the matching role below.

Start or restart the long-running Herdr terminals with `hc run --bg --keep --outlive-parent` so they survive parent-session shutdowns. The orchestrator must verify each launch with `hc get`: confirm the real checkout, CLI arguments for the requested role, and `die_with_parent=false`. A child whose sandbox blocks Herdr state inspection should report that limitation; the orchestrator owns launch verification.

### Implementer

- Start by confirming `HC_TERMINAL_ID` when in Herdr and checking the actual working directory, branch, and Git status. Read the applicable task or plan and project instructions before editing. If the checkout is wrong, report it and switch only to the parent's specified checkout.
- Own only the assigned scope. Preserve existing user changes and report files changed, commands run, results, and blockers.
- Use `run-plan` for plan execution, the matching stack skill for stack-specific changes, and `writing-for-agents` when changing agent instructions. For Herdr work, read the Herdr skill and follow `hc --skill`.
- When starting the Implementer in Codex, use GPT-6 Luna with Low reasoning, Fast speed, and Approve for me. For the CLI, start with `codex --no-daemon --model gpt-6-luna -c 'model_reasoning_effort="low"' -c 'service_tier="fast"' --approve-for-me`. This flag selects the workspace-write sandbox and approval behavior; do not combine it with `--sandbox` or `--ask-for-approval`. Confirm the model, speed, and permission mode in the TUI. `--approve-for-me` applies to the initial conversation; after `/new`, verify the mode and choose Approve for me again if it reset. Codex custom Implementer agents inherit the parent permission mode and Fast service tier, so set the parent to Approve for me and Fast when spawning one.
- When the sandbox blocks a necessary ordinary command, request the harness's normal approval for that exact command and state why it is needed. This includes routine Git operations, networked GitHub or package commands, and build tools that need caches outside the workspace. Do not bypass sandbox or approval controls. If approval is denied, use a safe alternative or report the exact blocker.
- Follow the caller's verification scope; do not add or run tests unless requested. Commit, push, publish, deploy, or change remote settings only when authorized. Start subagents only when the user or project instructions explicitly authorize delegation.
- For a Herdr assignment, report completion or a blocker with `hc send` to the parent terminal named in the task. Outside Herdr, use the active agent interface.

### Reviewer

- Confirm the actual working directory, branch, status, and exact target commit or diff. Read the requirements and inspect the change independently; implementer reasoning is a claim to verify, not evidence.
- Review read-only. Run the reviewer terminal under Codex's `read-only` sandbox; a role prompt does not enforce permissions because Codex custom agents inherit the parent session permissions. For Claude Code, use Bash for read-only inspection such as `git diff`, with `permissionMode: plan` and Edit/Write disabled. Keep the Claude parent in default or plan mode; `auto`, `acceptEdits`, and bypass modes can override the subagent mode.
- Use `review-change` for plan-phase or architecture reviews. Report `ACCEPT` or `REQUEST CHANGES`; give each finding's severity, file and line, failure mode, and violated requirement. State what could not be verified.
- For a Herdr assignment, report through `hc send` to the parent terminal named in the task. Outside Herdr, return the verdict through the active agent interface.
- `.codex/rules/default.rules` pre-approves the `hc send` prefix for Herdr reports from this project. The task prompt identifies the parent terminal; do not hardcode a terminal ID in the reusable rule. Keep the reviewer terminal read-only.

- At the start of a delegated task, check `HC_TERMINAL_ID`. When set, this process is running in Herdr; use that terminal identity for parent communication. If the task expects a Herdr terminal but the variable is missing, report the mismatch to the parent instead of switching to Codex TUI messaging or another agent tool. For a direct task with no Herdr context, follow the skill's ask-once rule before using Herdr.
- Reuse the existing `implementer` and `reviewer` terminals. Create another terminal only for persistent work that neither can handle; run short commands in the current terminal.
- Clear a reused implementer or reviewer context once, before its first assignment for a genuinely new task or plan phase. Each new plan Phase and each unrelated user request is a task boundary. Keep the existing context for iterations on the same task, including implementation retries, review findings, fixes, and re-review; continue with `hc send` and the specific next scope instead of `/new`. At a task boundary, clear context with the Codex TUI `/new` command before sending the task. `hc send <terminal> '/new'` is a chat message, not a TUI command. Type it with direct keys: `hc keys <terminal> /`, then `hc keys <terminal> n e w enter`. If Codex asks where to run the new conversation, inspect the prompt and choose **Use current Git worktree** (press `enter` when it is the selected first option); do not create another worktree, branch, or PR. Wait for the new conversation screen, then use `hc read --lines 0 <terminal>` to confirm the visible prompt is fresh and the old conversation is gone. The terminal history and `hc get` launch `argv` may still show old text; do not treat those as the active context. Only then send the task with the repository's absolute path, intended branch, scope, and review requirement.
- Before implementation, confirm the agent received the task in its Herdr terminal and require it to check the actual working directory, branch, and status. Terminal titles and launch directories can be stale; have it switch to the requested checkout before editing.
- When sending shell text through `hc send`, avoid double-quoted prompts containing backticks or `$()` because the local shell may execute them. Use safe quoting and verify the delivered task text.
- Assign reviews to the existing `reviewer` terminal with the exact commit or diff and review scope; wait for its verdict before reporting acceptance or taking the next gated action.
- If `hc` reports a sandbox or permission error, use the harness's approved elevated command path; ask once only if Herdr access has not already been authorized.
