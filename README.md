# Antigravity Skill for Codex

从本机 Codex 聊天向 Antigravity Desktop 提问、派单和发起复审。Gemini 可把工作分给多个独立的 Codex 会话，再在原主控会话检查结果。Antigravity 的答复以 `Antigravity：` 加原文回到 Codex。

## 安装

需要在同一台 Mac 上运行 Codex 和已登录的 Antigravity Desktop，并使用 Python 3.9 或以上版本。

1. 启动 Antigravity Desktop 并登录。
2. 克隆仓库，从仓库根目录安装 Skill。已有同名 Skill 时，先备份原目录。
   ```sh
   git clone https://github.com/NeoMei/antigravity-skill.git
   cd antigravity-skill
   mkdir -p "$HOME/.agents/skills"
   cp -R skills/antigravity "$HOME/.agents/skills/"
   python3 -B "$HOME/.agents/skills/antigravity/scripts/bridge.py" setup
   ```
3. 在目标目录的 Codex 聊天里输入 `$antigravity 消息`。保持 Antigravity Desktop 运行。首次发送时，桥接会按实际绝对路径自动登记本机项目，Git worktree 使用自己的路径。

初始化会为 Antigravity 添加一个本机完成回调。某个工作目录第一次收到请求时，桥接会为它启用 Sidecar。回调记录会话完成状态，桥接读取原生答复。任务状态和投递记录保存在本机 Antigravity 数据目录。

移动 Skill 后，在新位置重新运行 `setup`。它会更新此桥接的回调和 Sidecar 路径。尽量避免与 Antigravity 设置界面同时修改配置，若检测到配置变化，重试初始化或首次发送。

### 后台回复

发送提问、派单或复审后，Codex 会给出后台回复链接。你可以立即继续主聊天的其他工作。一个独立的 Codex 子 Agent 负责这张票据，收到答复后在自己的线程中原样展示。主聊天接到完成通知时会转达回信。空闲聊天是否自动唤醒取决于 Codex 客户端，可以随时从链接查看结果。

同一个 Antigravity 对话一次处理一条消息。若要并行发起独立任务，可用 `$antigravity 新会话 消息`。退出专用聊天只改变后续消息的去向，已委托的收信仍然有效。

后台收信需要 Codex 的子 Agent 支持。无法启动时会保留票据，原聊天可以用 `receive <票据> --timeout 0` 立即查询。命令行的 `send` 仍然只输出原票据，子 Agent 由 Codex 按[收信流程](skills/antigravity/references/background.md)启动。更新旧版后重新执行下方的会话模式登记命令，在新聊天里使用新规则。

### 专用聊天

如果想在同一个 Codex 聊天里直接和 Antigravity 对话，先登记一次会话模式入口：

```sh
python3 -B "$HOME/.agents/skills/antigravity/scripts/chat_mode.py" setup
```

然后在新开的 Codex 聊天里发一次 `启用 Antigravity`，之后直接发消息。绑定只对该本地聊天生效，重新打开仍可续聊。输入 `退出 Antigravity` 即可切回 Codex。上述安装命令会在用户级 Codex 指令中加入一个单独的会话模式区块。

### 图片与附件

在 Codex 消息中附上本地图片或文档后，桥接会把文件复制到该消息的持久附件目录，将路径、大小和 SHA-256 随正文传给 Antigravity，由它通过 `read_file` 读取。同一台 Mac 上的工作目录之外也可读取，原临时文件在消息发出后被清理不会影响后续读取。

调用桥接时，可对每个文件追加 `--attach <绝对路径>`。纯文本消息无需附加参数。远程 URL、只有 Base64 的内嵌图片需要先保存为本地文件；直接把 Base64 图片写进 Markdown 只会传输文本。

### 问答与人工操作

Antigravity 的最终文本答复按原文回传，包括其中的问题、选项和文件链接。它需要用户选择或补充信息时会用普通文本提问并结束当前轮。在 Codex 中直接回复，下一条消息会进入同一 Antigravity 会话并继续任务。桥接不会替用户选择推荐项。

若任务需要批准权限、登录或在 Antigravity 桌面端执行操作，回传中应说明具体阻塞和操作步骤。中间工具输出、执行进度和生成文件不会自动逐项回传，需要查看产物时，可要求 Antigravity 在最终答复中列出文件路径和未完成事项。

## 用法

| 输入 | 行为 |
| --- | --- |
| `$antigravity 消息` | 在当前主控会话继续问答 |
| `$antigravity 派单 需求` | 请主控给出实施事项和验收标准 |
| `$antigravity 复审 实施结果和证据` | 请同一主控会话复审 |
| `$antigravity 状态` | 查看当前任务状态和 ID |
| `$antigravity 进度` | 列出当前项目最近十张票据的投递、收信状态和接收者 |
| `$antigravity 进度 票据` | 查看指定票据的状态，查询不会发起新对话 |
| `$antigravity 取回 票据` | 立即查询原文，不等待或重新发送 |
| `$antigravity 恢复收信 票据` | 原接收者中断后继续接收同一条回复 |
| `$antigravity 新会话 消息` | 开一个独立会话和任务 |
| `$antigravity 恢复任务 消息` | 带着当前任务状态重开主控会话 |
| `$antigravity 恢复任务 任务ID 消息` | 在同一工作目录的另一个 Codex 聊天恢复任务 |

### 独立 Codex 会话

分工时需能从终端运行 `codex`。

- `$antigravity 分工执行 消息` 启动独立的只读会话，共用当前目录。
- `$antigravity 分工实施 消息` 从主分支基线为各写入任务创建独立 Git worktree 和分支。

每次分工执行一轮派单、实施和复审，保留各 Codex 会话 ID 和本地结果。 [分工说明](skills/antigravity/references/coordination.md)

## 验证

`python3 -B -m unittest discover -s tests -v` 运行本机夹具测试，覆盖自动登记、原生回传协议、会话续接、跨项目隔离和分工。夹具使用合成数据模拟 Antigravity Desktop。

[Codex 技能文档](https://learn.chatgpt.com/docs/build-skills) · [Antigravity Sidecar 文档](https://antigravity.google/docs/sidecars) · [Antigravity Hooks 文档](https://antigravity.google/docs/hooks)
