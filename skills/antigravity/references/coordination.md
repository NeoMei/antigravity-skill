# Codex worker dispatch

Use this procedure when the user asks Antigravity to launch separate Codex chats and execute assigned subtasks.

- `$antigravity 分工执行 消息` starts read-only Codex workers in the current workspace.
- `$antigravity 分工实施 消息` permits write workers in separate Git worktrees starting from the repository default branch. Use write mode when the user has authorized code changes.
- Ordinary questions, plans, and reviews continue to use the Antigravity bridge.

Resolve `scripts/coordinate.py` and `scripts/bridge.py` relative to the installed Antigravity skill. Spawn one dedicated background coordinator with the exact working directory, request and command. It runs `python3 -B <coordinate.py> --bridge <bridge.py>` with the request on stdin. Add `--write` for write workers. Only the coordinator stays with the command through the worker phase and the Antigravity review. The parent provides the coordinator thread link and releases the chat without waiting. The assignment and review share that coordinator's own thread. If delegation is unavailable, report it before starting workers.

Antigravity returns a structured assignment. The runner starts one Codex CLI session per task, with up to four running at the same time. Read-only workers share the workspace. Write workers use separate branches and declared path scopes. The runner returns a local result file, the worker thread IDs, and Antigravity's final review from the original master conversation.

Show the worktree and branch for write workers, and link to the Codex worker chats using `codex://threads/<thread-id>` when a thread ID is available. Relay the `review` field with the prefix `Antigravity：`. The regular project PR and merge rules apply to worker changes.

The coordinator keeps receiving the original ticket while activity continues. It prints its output directory before dispatch and saves `plan.ticket` and `review.ticket` there. To recover after an interruption, check the saved ticket from the same coordinator thread with `progress <ticket>` or `receive <ticket> --timeout 0`. Reuse any `results.json`. Launching the entire command again could duplicate the work.
