---
name: antigravity
description: 'Use when the user invokes $antigravity or asks Antigravity to answer, plan, or review the active local Codex task.'
---

# Antigravity collaboration

Resolve `scripts/bridge.py` relative to this installed `SKILL.md`. Run `python3 -B <absolute-bridge-path>` from the Codex chat's actual workspace directory. The bridge matches the exact local Antigravity project, including an explicitly registered Git worktree. The first send automatically registers a missing exact directory in Antigravity. A status query only reads existing state. If registration or matching fails, relay the exact path and the observed error. Keep Antigravity Desktop running.

On first installation or after moving the Skill, run `python3 -B <absolute-bridge-path> setup` to configure the local completion hook and bridge-owned Sidecars. If delivery is uncertain, preserve the ticket and report that the user can use `$antigravity 恢复任务 消息` to carry the saved state into a fresh Antigravity conversation.

## Send and receive

Strip the invocation and one recognized plain-language command. Preserve the remaining user text and paragraph breaks. Pass it to the indicated command through stdin with literal shell quoting. For a command that requires a message, ask for it if absent.

For an image or document attached to the current user turn, find the local path in the turn's `Files mentioned by the user` or `<image ... path="...">` metadata. Pass each file with `--attach <absolute-path>` on the `send` command, in addition to sending the message through stdin. Resolve a `@-mention` through its supplied resource metadata rather than guessing its location. If an attachment has only a remote URL or an inline data URL and the task needs its local contents, save it to a file in the workspace first. If no readable local file is available, report that specific attachment instead of claiming it was transferred. Keep the original message intact.

The bridge copies attachments to a persistent per-message directory, adds their paths, sizes and SHA-256 hashes to the prompt, and asks Antigravity to read the files. Verify that the reply actually discusses the attachment contents. Plain Markdown `data:` image URLs are text in this transport and do not establish visual delivery. The current `agentapi` path uses local file access rather than native conversation attachments.

| User input | Bridge command |
| --- | --- |
| `$antigravity 消息` | `send` |
| `$antigravity 派单 消息` | `send --mode plan` |
| `$antigravity 复审 消息` | `send --mode review` |
| `$antigravity 新会话 消息` | `send --new` |
| `$antigravity 恢复任务 消息` | `send --reopen` |
| `$antigravity 恢复任务 任务ID 消息` | `send --reopen --task <任务ID>` |
| `$antigravity 状态` | `context` |
| `$antigravity 进度 [票据]` | `progress [ticket]` |
| `$antigravity 取回 票据` | `receive <ticket> --timeout 0` |
| `$antigravity 恢复收信 票据` | [Resume the receiver](references/background.md) |

These three ticket commands are local. Never send them to Antigravity. Prefix a retrieved reply with `Antigravity：`. Progress lists up to ten recent tickets for the exact workspace. A collected result only confirms that a receiver obtained it.

Also honor natural-language requests with the same clear intent. For every successful `send`, follow [后台收信](references/background.md). Spawn a dedicated receiver, bind it with `delegate`, and release the main chat immediately. Do not wait for the reply in the main turn. If the submission result is unclear, check the original dispatch record before any retry.

When that reply asks the user to answer or choose, show the complete question and options, then wait for the user's next message in this Codex chat. Send that answer as the next ordinary message in the same Antigravity conversation and receive the continuation with its new ticket. Do not answer on the user's behalf or infer a choice from a recommendation. The native `ask_question` control is not relayed by `agentapi`; the bridge therefore requests plain-text questions that end the current turn.

If Antigravity reports that it needs a desktop permission approval or another manual operation, relay the specific request and required steps. Do not claim the operation succeeded. Continue only after the user confirms the action or supplies an answer. If a reply is a final text answer, it is relayed verbatim. Intermediate tool output, generated artifacts, and progress are not streamed unless Antigravity includes them in its final answer; include their paths when asking it to return artifacts.

## Shared task state

Questions, assignments, and reviews use the active Antigravity conversation for this Codex chat and exact workspace. The bridge attaches the current task version and records Antigravity's assignment and review.

The `context` output includes the task ID. The user can use that ID to resume the same saved state from another Codex chat in the same workspace.

When handing off ongoing Codex work, update confirmed facts that are relevant and authorized for this task. Pass an object of string values on stdin to `context --update`. Supported fields are `objective`, `constraints`, `decisions`, `branch`, `pr`, `verification`, `next_step`, and `open_questions`. Update only fields with new facts. Keep user decisions, pending questions, and Antigravity's own suggestions distinct. If there is no task yet, include the relevant facts in the first message.

For a review, include the implemented change and observed evidence in the message. If the user requests implementation as well, carry it out in Codex under the project's normal rules. Share task-relevant summaries and verified artifacts. Include other chat content only when requested.

If this installation has `references/coordination.md` and the user explicitly asks for separate Codex chats to execute assigned tasks, read and follow that reference.
