#!/usr/bin/env python3
"""Opt a single local Codex chat into plain-message Antigravity relay."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import uuid

BEGIN = "<!-- ANTIGRAVITY_CHAT_MODE_START -->"
END = "<!-- ANTIGRAVITY_CHAT_MODE_END -->"


def codex_home():
    configured = os.environ.get("CODEX_HOME")
    return Path(configured).expanduser().resolve() if configured else Path.home() / ".codex"


def binding():
    thread = os.environ.get("CODEX_THREAD_ID", "")
    try:
        key = str(uuid.UUID(thread))
    except ValueError:
        return None
    return codex_home() / "antigravity-chat-mode" / key


def instructions(bridge):
    command = shlex.join([
        sys.executable, "-B", str(Path(__file__).resolve()), "--bridge", str(bridge),
    ])
    guide = Path(__file__).resolve().parents[1] / "references" / "background.md"
    return f"""{BEGIN}
## Antigravity 会话模式

本节仅适用于本机当前聊天中用户直接发来的消息。以下子命令共用此前缀，在当前工作目录执行。

```sh
{command}
```

- 用户明确要求“启用 Antigravity”或“退出 Antigravity”时分别执行 `enable` 或 `disable`。成功后确认后续普通消息交给谁。显式 `$antigravity` 按技能处理。
- 普通消息沿用本聊天最近一次成功的切换或查询结果。状态未知或恢复后缺失时执行 `status`。查询失败先核实状态，无法确认时报告错误，不转发。`codex` 由 Codex 正常处理。
- 仅在 `antigravity` 模式转发。将用户本轮消息原文保留换行，通过字面量标准输入交给 `send`，本轮每个附件加一次 `--attach <本地绝对路径>`。发送结果不明先查投递记录，勿重复发送。附件需以回信实际引用为准。
- 发送成功后按 `{guide}` 启动独立收信子 Agent 并登记票据，立即释放主聊天，不在主回合等待或轮询。收信完成通知不得转发回 Antigravity。
- 原样返回完整回信一次，保留 `Antigravity：` 来源标记，用户指定的回复格式适用于标记后的内容。如需用户回答或手动操作，完整转达。投递失败时报告实际错误。
{END}
"""


def setup(bridge):
    if not bridge.is_file():
        raise ValueError(f"找不到 Antigravity 桥接脚本：{bridge}。")
    directory = codex_home()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    override = directory / "AGENTS.override.md"
    path = (override if override.is_file() and override.stat().st_size > 0
            else directory / "AGENTS.md").resolve()
    original = path.read_bytes() if path.is_file() else b""
    existing = original.decode("utf-8")
    section = instructions(bridge)
    if BEGIN in existing or END in existing:
        if existing.count(BEGIN) != 1 or existing.count(END) != 1 or existing.index(BEGIN) >= existing.index(END):
            raise ValueError(f"会话模式标记不完整，请检查 {path}。")
        before, _, remainder = existing.partition(BEGIN)
        _, _, after = remainder.partition(END)
        updated = before + section.rstrip("\n") + after
    else:
        separator = "" if not existing else "\n" if existing.endswith("\n") else "\n\n"
        updated = existing + separator + section
    if updated != existing:
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".antigravity-chat-", delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(updated)
                stream.flush()
                os.fsync(stream.fileno())
                temp.chmod(mode)
                current = path.read_bytes() if path.is_file() else b""
                if current != original:
                    raise ValueError(f"{path} 刚被修改，请重试。")
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
    print(f"Antigravity 会话模式已登记在 {path}。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", type=Path, default=Path(__file__).with_name("bridge.py"))
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("setup", "status", "enable", "disable"):
        commands.add_parser(name)
    sending = commands.add_parser("send")
    sending.add_argument("--attach", action="append", default=[])
    receiving = commands.add_parser("receive")
    receiving.add_argument("ticket")
    receiving.add_argument("--timeout", type=int)
    args = parser.parse_args()
    bridge = args.bridge.expanduser().resolve()
    marker = binding()
    try:
        if args.action == "setup":
            setup(bridge)
        elif args.action == "status":
            print("antigravity" if marker and marker.is_file() else "codex")
        elif marker is None:
            raise ValueError("无法识别当前 Codex 聊天，请从本机 Codex 聊天调用。")
        elif args.action == "enable":
            if not bridge.is_file():
                raise ValueError(f"找不到 Antigravity 桥接脚本：{bridge}。")
            marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            marker.touch(mode=0o600, exist_ok=True)
            print("Antigravity 模式已启用。")
        elif args.action == "disable":
            marker.unlink(missing_ok=True)
            print("Antigravity 模式已退出。")
        elif not marker.is_file():
            raise ValueError("当前聊天还没有启用 Antigravity 模式。")
        else:
            command = [sys.executable, "-B", str(bridge), args.action]
            if args.action == "receive":
                command.append(args.ticket)
                if args.timeout is not None:
                    command.extend(("--timeout", str(args.timeout)))
                result = subprocess.run(command, stdout=subprocess.PIPE)
                if result.returncode == 0:
                    spacing = b"\n\n" if b"\n" in result.stdout.rstrip(b"\n") else b""
                    sys.stdout.buffer.write("Antigravity：".encode("utf-8") + spacing)
                sys.stdout.buffer.write(result.stdout)
                return result.returncode
            if args.action == "send":
                for attachment in args.attach:
                    command.extend(("--attach", str(Path(attachment).expanduser().resolve())))
            return subprocess.run(command).returncode
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
