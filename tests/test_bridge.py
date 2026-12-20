import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid

SKILL = Path(__file__).resolve().parents[1] / "skills" / "antigravity"
REPLY = "Antigravity 原文\n\n    Preserve Markdown."
AGENTAPI = r'''
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import uuid

kind, *args = sys.argv[1:]
body = args[-1]
root = Path(os.environ["FIXTURE_APP_DATA"])
sidecar = os.environ["FIXTURE_SIDECAR"]
workspace = os.environ["FIXTURE_WORKSPACE"]
config = Path(os.environ["FIXTURE_CONFIG"])
conversation = str(uuid.uuid4()) if kind == "new-conversation" else args[0]
events = root / "sidecar_data" / sidecar / "events"
events.mkdir(parents=True, exist_ok=True)
entry = ({"newConversation": {"prompt": body, "conversationId": conversation}}
         if kind == "new-conversation" else {"sendMessage": {"content": body, "recipientId": conversation}})
(events / f"{uuid.uuid4()}.json").write_text(json.dumps({"payload": entry}))
with (root / "calls.jsonl").open("a") as calls:
    calls.write(json.dumps([kind, conversation, workspace, body]) + "\n")

logs = root / "brain" / conversation / ".system_generated" / "logs"
logs.mkdir(parents=True, exist_ok=True)
full = logs / "transcript_full.jsonl"
display = logs / "transcript.jsonl"
previous = len(full.read_text().splitlines()) if full.is_file() else 0
before, after = (("<USER_REQUEST>\n", "\n</USER_REQUEST>") if not previous else (
    "[Message] timestamp=2026-01-01T00:00:00Z sender=system priority=HIGH content=",
    "\n</SYSTEM_MESSAGE>",
))
user_type = "USER_INPUT" if not previous else "SYSTEM_MESSAGE"
for transcript, content in ((full, body), (display, body[:15] + " [display abbreviated]")):
    with transcript.open("a") as f:
        rows = [
            {"type": user_type, "content": before + content + after},
            {"type": "PLANNER_RESPONSE", "source": "MODEL", "status": "DONE",
             "tool_calls": [{"name": "read_file"}], "content": "Intermediate tool step"},
            {"type": "PLANNER_RESPONSE", "source": "MODEL", "status": "DONE",
             "content": os.environ["FIXTURE_ANSWER"], "thinking": "Do not relay this trace"},
        ]
        if os.environ.get("FIXTURE_RESTART_NOTICE"):
            rows.insert(1, {"type": "SYSTEM_MESSAGE", "content":
                            "[Message] timestamp=2026-01-01T00:00:00Z sender=system "
                            "priority=MESSAGE_PRIORITY_LOW content=[Notice] Background tasks stopped."
                            "\n</SYSTEM_MESSAGE>"})
        if os.environ.get("FIXTURE_INPUT"):
            rows.insert(-1, {"type": "USER_INPUT", "source": "USER_EXPLICIT", "status": "DONE",
                             "content": os.environ["FIXTURE_INPUT"]})
        for step_index, row in enumerate(rows, previous):
            f.write(json.dumps({**row, "step_index": step_index}) + "\n")
hook = json.loads((config / "hooks.json").read_text())["codex-antigravity-reply"]["Stop"][0]
completed = subprocess.run(shlex.split(hook["command"]), input=json.dumps({
    "conversationId": conversation,
    "fullyIdle": True,
    "workspacePaths": [workspace],
    "transcriptPath": str(full),
    "terminationReason": os.environ.get("FIXTURE_REASON", "NO_TOOL_CALL"),
}), text=True, capture_output=True, check=True)
assert completed.stdout.strip() == "{}"
if os.environ.get("FIXTURE_DISABLE_AFTER_SEND"):
    path = config / "config.json"
    settings = json.loads(path.read_text())
    settings["sidecars"][sidecar]["enabled"] = False
    path.write_text(json.dumps(settings))
'''


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="antigravity test ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "configuration"
        self.app = self.root / "app data"
        self.state = self.app / "sidecar_data" / "codex-antigravity" / "data" / "dispatch"
        self.thread = str(uuid.uuid4())
        self.ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        self.workspaces = [self.root / "Workspace One", self.root / "Git Worktree Two"]
        (self.config / "projects").mkdir(parents=True)
        self.config_json = self.config / "config.json"
        self.config_json.write_text(json.dumps({"sidecars": {"existing": {"enabled": False}}}))
        self.hooks_json = self.config / "hooks.json"
        self.hooks_json.write_text(json.dumps({"existing": {"enabled": False}}))
        for i, (project_id, workspace) in enumerate(zip(self.ids, self.workspaces)):
            workspace.mkdir()
            folder = {"folderUri": workspace.as_uri()}
            resource = folder if i == 0 else {"gitFolder": {**folder, "defaultBranch": "main"}}
            (self.config / "projects" / f"{project_id}.json").write_text(json.dumps({
                "id": project_id, "name": workspace.name,
                "projectResources": {"resources": [resource]},
            }))
        installed = self.root / "skills installed" / "antigravity"
        shutil.copytree(SKILL, installed)
        self.bridge = installed / "scripts" / "bridge.py"
        api = self.root / "agentapi"
        api.write_text(f"#!{sys.executable}\n" + AGENTAPI)
        api.chmod(0o700)
        self.env = {
            **os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
            "CODEX_THREAD_ID": self.thread,
            "FIXTURE_CONFIG": str(self.config), "FIXTURE_APP_DATA": str(self.app),
            "FIXTURE_ANSWER": REPLY, "PYTHONDONTWRITEBYTECODE": "1",
        }

    def run_bridge(self, *args, cwd=None, body=None, env=None, check=True):
        command = [sys.executable, "-B", str(self.bridge), "--config", str(self.config),
                   "--state", str(self.state), *args]
        result = subprocess.run(command, cwd=cwd or self.workspaces[0], input=body, text=True,
                                capture_output=True, env=env or self.env, timeout=15)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def serve(self, i, **env):
        project = self.ids[i]
        sidecar = f"codex-antigravity-{project}"
        manifest = json.loads((self.config / "sidecars" / sidecar / "sidecar.json").read_text())
        result = subprocess.run([manifest["command"], *manifest["args"], "--once"], text=True,
                                capture_output=True, env={**self.env, "FIXTURE_SIDECAR": sidecar,
                                "FIXTURE_WORKSPACE": str(self.workspaces[i]), **env}, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def record(self, ticket, name):
        thread, stage = ticket.split("/")
        return json.loads((self.state / thread / f"{stage}.{name}.json").read_text())

    def test_follow_keeps_the_same_ticket_until_delayed_reply(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", "--mode", "plan", body="Please plan").stdout.strip()
        cmd = [sys.executable, "-B", str(self.bridge), "--config", str(self.config),
               "--state", str(self.state), "receive", ticket, "--follow", "--timeout", "1"]
        with subprocess.Popen(cmd, cwd=self.workspaces[0], env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as follower:
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    follower.wait(timeout=1.5)
                self.serve(0)
                out, err = follower.communicate(timeout=8)
            finally:
                if follower.poll() is None:
                    follower.kill()
        self.assertEqual(follower.returncode, 0, err)
        self.assertEqual(out, REPLY)
        self.assertEqual(len((self.app / "calls.jsonl").read_text().splitlines()), 1)

    def test_attachments_are_copied_and_described_in_the_request(self):
        self.run_bridge("setup")
        source = self.root / "codex-clipboard.png"
        source.write_bytes(b"fixture image bytes")
        missing = self.run_bridge("send", "--attach", str(self.root / "missing.png"),
                                  body="Inspect this image", check=False)
        self.assertNotEqual(missing.returncode, 0)
        self.assertEqual(list(self.state.glob("*/*.request.json")), [])

        ticket = self.run_bridge("send", "--attach", str(source), body="Inspect this image").stdout.strip()
        request = self.record(ticket, "request")
        saved = Path(request["attachments"][0]["path"])
        self.assertTrue(saved.is_file())
        self.assertEqual(saved.read_bytes(), source.read_bytes())
        self.assertEqual(request["attachments"][0]["name"], source.name)
        self.assertEqual(request["attachments"][0]["size"], source.stat().st_size)
        self.assertEqual(request["attachments"][0]["sha256"],
                         __import__("hashlib").sha256(source.read_bytes()).hexdigest())
        self.assertIn(str(saved), request["prompt"])
        self.assertNotIn(str(source), request["prompt"])

        source.unlink()
        self.serve(0)
        calls = [json.loads(line) for line in (self.app / "calls.jsonl").read_text().splitlines()]
        self.assertIn(str(saved), calls[0][-1])
        self.assertEqual(self.run_bridge("receive", ticket).stdout, REPLY)

    def test_retry_attachments_after_partial_copy_and_legacy_leftovers(self):
        self.run_bridge("setup")
        one, two = [folder / "image.png" for folder in self.workspaces]
        one.write_bytes(b"first")
        args = ["send", "--attach", str(one), "--attach", str(two)]
        failed = self.run_bridge(*args, body="compare", check=False)
        self.assertIn("附件不存在", failed.stderr)
        channel = self.state / self.thread
        self.assertFalse(list(channel.rglob("image.png")))
        self.assertFalse(list(channel.glob("*.request.json")))
        old = channel / "message-000001.attachments" / one.name
        old.parent.mkdir()
        old.write_bytes(b"legacy")
        two.write_bytes(b"second")
        ticket = self.run_bridge(*args, body="compare").stdout.strip()
        self.assertTrue(ticket.endswith("/message-000001"))
        files = self.record(ticket, "request")["attachments"]
        self.assertEqual([Path(f["path"]).read_bytes() for f in files], [b"first", b"second"])
        self.assertEqual(old.read_bytes(), b"legacy")
        self.serve(0)
        self.assertEqual(self.run_bridge("receive", ticket).stdout, REPLY)

    def test_rejected_long_prompt_keeps_previous_context_and_no_files(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="start").stdout.strip()
        self.serve(0)
        self.run_bridge("receive", ticket)
        before = self.run_bridge("context", "--update",
                                 body=json.dumps({"objective": "测" * 12000}, ensure_ascii=False)).stdout
        image = self.root / "new.png"
        image.write_bytes(b"image")
        result = self.run_bridge("send", "--mode", "review", "--attach", str(image),
                                 body="字" * 15500, check=False)
        self.assertIn("投递长度", result.stderr)
        self.assertEqual(self.run_bridge("context").stdout, before)
        self.assertFalse(list(self.state.rglob("new.png")))
        self.assertEqual(len(list(self.state.glob("*/*.request.json"))), 1)

    def test_requests_use_text_questions_and_wait_for_the_next_message(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="Start the design review").stdout.strip()
        prompt = self.record(ticket, "request")["prompt"]
        self.assertIn("需要用户回答或选择时，用普通文本列出问题、选项和必要背景", prompt)
        self.assertIn("然后结束当前轮", prompt)
        self.assertIn("等待用户在 Codex 的下一条消息中回答", prompt)
        self.assertIn("不要调用 ask_question 或其他会阻塞等待交互控件的工具", prompt)

    def test_background_handoff_returns_before_delivery_and_preserves_conversation(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", "--mode", "plan", body="Plan").stdout.strip()
        worker = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}
        cmd = [sys.executable, "-B", str(self.bridge), "--config", str(self.config),
               "--state", str(self.state), "watch", ticket, "--timeout", "10"]
        with subprocess.Popen(cmd, cwd=self.workspaces[0], env=worker, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as watcher:
            try:
                self.run_bridge("delegate", ticket, worker["CODEX_THREAD_ID"])
                self.assertIsNone(watcher.poll())
                self.assertFalse((self.app / "calls.jsonl").exists())
                self.run_bridge("context")
                self.serve(0)
                answer, errors = watcher.communicate(timeout=10)
            finally:
                if watcher.poll() is None:
                    watcher.kill()
        self.assertEqual(watcher.returncode, 0, errors)
        self.assertEqual(answer, "Antigravity：\n\n" + REPLY)
        self.assertEqual(self.run_bridge("receive", ticket, "--timeout", "0").stdout, REPLY)
        self.assertEqual(json.loads(self.run_bridge("context").stdout)["last_plan"]["answer"], REPLY)
        following = self.run_bridge("send", body="Follow up").stdout.strip()
        self.assertEqual(self.record(following, "request")["conversation_id"],
                         self.record(ticket, "receipt")["conversation_id"])
        self.assertEqual(len((self.app / "calls.jsonl").read_text().splitlines()), 1)

    def test_only_owner_can_grant_one_ticket_to_one_worker(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="First").stdout.strip()
        other = self.run_bridge("send", "--new", body="Second").stdout.strip()
        worker = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}
        stranger = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}

        def denied(*args, env=None):
            result = self.run_bridge(*args, env=env, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

        denied("delegate", ticket, worker["CODEX_THREAD_ID"], env=stranger)
        denied("delegate", ticket, self.thread)
        denied("delegate", ticket, "../bad")
        denied("watch", "../" + ticket, "--timeout", "0", env=worker)
        for _ in range(2):
            self.run_bridge("delegate", ticket, worker["CODEX_THREAD_ID"])
        denied("delegate", ticket, stranger["CODEX_THREAD_ID"])
        self.serve(0)
        denied("watch", ticket, "--timeout", "0", env=stranger)
        denied("watch", other, "--timeout", "0", env=worker)
        denied("receive", ticket, "--timeout", "0", env=worker)
        self.assertEqual(self.run_bridge("watch", ticket, "--timeout", "0", env=worker).stdout,
                         "Antigravity：\n\n" + REPLY)
        denied("watch", ticket, "--timeout", "0", env=worker)

    def test_background_retry_does_not_resend_or_mask_delivery_failure(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="Test").stdout.strip()
        worker = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}
        self.run_bridge("delegate", ticket, worker["CODEX_THREAD_ID"])

        def watch():
            return self.run_bridge("watch", ticket, "--timeout", "0", env=worker, check=False)

        self.assertEqual(watch().returncode, 75)
        (self.state / (ticket + ".receipt.json")).write_text(json.dumps({
            "status": "uncertain", "detail": "interrupted",
        }))
        failed = watch()
        self.assertEqual(failed.returncode, 2)
        self.assertIn("uncertain", failed.stderr)
        self.assertIn("interrupted", failed.stderr)
        self.assertFalse((self.app / "calls.jsonl").exists())
        self.assertEqual(len(list(self.state.glob("*/*.request.json"))), 1)

    def test_original_chat_can_collect_after_child_timeout_without_resending(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="Delayed question").stdout.strip()
        worker = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}
        self.run_bridge("delegate", ticket, worker["CODEX_THREAD_ID"])
        retry = self.run_bridge("watch", ticket, "--timeout", "0", env=worker, check=False)
        self.assertEqual(retry.returncode, 75)
        pending = self.run_bridge("receive", ticket, "--timeout", "0", check=False)
        self.assertEqual(pending.returncode, 2)
        self.assertIn("尚未回信", pending.stderr)
        self.serve(0, FIXTURE_ANSWER="选 A 还是 B？")
        answer = self.run_bridge("watch", ticket, "--timeout", "0", env=worker)
        self.assertEqual(answer.stdout, "Antigravity：选 A 还是 B？")
        self.assertEqual(self.run_bridge("receive", ticket, "--timeout", "0").stdout, "选 A 还是 B？")
        self.assertEqual(len((self.app / "calls.jsonl").read_text().splitlines()), 1)

    def test_progress_is_read_only_and_scoped_and_preserves_parallel_tickets(self):
        self.run_bridge("setup")
        a = self.run_bridge("send", body="private text").stdout.strip()
        second = self.run_bridge("send", "--new", body="other text").stdout.strip()
        self.run_bridge("send", body="different workspace", cwd=self.workspaces[1])
        result = self.run_bridge("progress").stdout
        self.assertNotIn("private text", result)
        self.assertEqual([item["ticket"] for item in json.loads(result)], [second, a])
        self.assertEqual(json.loads(result)[0]["state"], "queued")
        self.assertEqual(self.run_bridge("progress", env={**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}).stdout.strip(), "[]")
        self.serve(0)
        self.assertEqual(json.loads(self.run_bridge("progress", a).stdout)[0]["state"], "ready")
        self.assertFalse((self.state / (a + ".native-reply.json")).exists())
        self.run_bridge("receive", a, "--timeout", "0")
        self.assertEqual(json.loads(self.run_bridge("progress", a).stdout)[0]["state"], "cached")

    def test_replace_only_the_named_interrupted_watcher(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="Asked once").stdout.strip()
        old, new = str(uuid.uuid4()), str(uuid.uuid4())
        self.run_bridge("delegate", ticket, old)
        stale = self.run_bridge("delegate", ticket, new, "--replace", str(uuid.uuid4()), check=False)
        self.assertNotEqual(stale.returncode, 0)
        self.run_bridge("delegate", ticket, new, "--replace", old)
        self.serve(0)
        for worker, expected in ((old, False), (new, True)):
            reply = self.run_bridge("watch", ticket, "--timeout", "0", check=False,
                                    env={**self.env, "CODEX_THREAD_ID": worker})
            self.assertEqual(reply.returncode == 0, expected)
        self.assertNotEqual(self.run_bridge("delegate", ticket, old, "--replace", new, check=False).returncode, 0)
        self.assertEqual(json.loads(self.run_bridge("progress", ticket).stdout)[0]["state"], "collected")
        self.assertEqual(len((self.app / "calls.jsonl").read_text().splitlines()), 1)

    def test_missing_stop_never_returns_unconfirmed_text_or_retries_forever(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="Complete later").stdout.strip()
        worker = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}
        self.run_bridge("delegate", ticket, worker["CODEX_THREAD_ID"])
        self.serve(0)
        marker, = self.state.glob("*/*.stop.*.json")
        payload = marker.read_bytes()
        marker.unlink()
        logs = self.app / "brain" / self.record(ticket, "receipt")["conversation_id"] / ".system_generated/logs"
        files = [self.state / (ticket + suffix) for suffix in (".request.json", ".receipt.json")]
        for file in files:
            os.utime(file, (1, 1))
        self.assertEqual(json.loads(self.run_bridge("progress", ticket).stdout)[0]["state"], "running")
        for file in logs.glob("transcript*.jsonl"):
            os.utime(file, (1, 1))
        self.assertEqual(json.loads(self.run_bridge("progress", ticket).stdout)[0]["state"], "stalled")
        result = self.run_bridge("watch", ticket, "--timeout", "0", env=worker, check=False)
        self.assertNotIn(result.returncode, (0, 75))
        self.assertEqual(result.stdout, "")
        self.assertIn(ticket, result.stderr)
        marker.write_bytes(payload)
        self.assertEqual(self.run_bridge("watch", ticket, "--timeout", "0", env=worker).stdout,
                         "Antigravity：\n\n" + REPLY)

    def test_setup_preserves_other_settings_and_requires_matching_folder(self):
        missing = self.run_bridge("send", body="hello", check=False)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("setup", missing.stderr)
        self.run_bridge("setup")
        installed = self.hooks_json.read_bytes()
        self.run_bridge("setup")
        self.assertEqual(self.hooks_json.read_bytes(), installed)
        self.assertEqual(json.loads(installed)["existing"], {"enabled": False})
        unknown = self.root / "unregistered"
        unknown.mkdir()
        rejected = self.run_bridge("context", cwd=unknown, check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn(str(unknown), rejected.stderr)
        self.assertEqual(json.loads(self.config_json.read_text())["sidecars"], {"existing": {"enabled": False}})
        self.assertFalse(self.state.exists())
        original = set((self.config / "projects").glob("*.json"))
        ticket = self.run_bridge("send", cwd=unknown, body="Auto-register this folder").stdout.strip()
        request = self.record(ticket, "request")
        project = self.config / "projects" / f"{request['project_id']}.json"
        self.assertEqual(set((self.config / "projects").glob("*.json")) - original, {project})
        self.assertEqual(json.loads(project.read_text())["permissionGrants"], {})
        self.assertEqual(json.loads(project.read_text())["projectResources"],
                         {"resources": [{"folderUri": unknown.as_uri()}]})
        reopened = self.run_bridge("send", "--new", cwd=unknown, body="Same folder again").stdout.strip()
        self.assertEqual(self.record(reopened, "request")["project_id"], request["project_id"])

    def test_setup_can_coexist_with_a_legacy_sidecar_project(self):
        label = f"accowork-{self.ids[0]}"
        projected = str(uuid.uuid4())
        old = json.loads((self.config / "projects" / f"{self.ids[0]}.json").read_text())
        (self.config / "projects" / f"{projected}.json").write_text(
            json.dumps({**old, "id": projected, "name": label}))
        settings = json.loads(self.config_json.read_text())
        settings["sidecars"][label] = {"enabled": True, "projectId": self.ids[0]}
        self.config_json.write_text(json.dumps(settings))
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="Use the actual registered project").stdout.strip()
        self.assertEqual(self.record(ticket, "request")["project_id"], self.ids[0])
        self.assertEqual(json.loads(self.config_json.read_text())["sidecars"][label],
                         settings["sidecars"][label])

    def test_native_reply_shared_context_and_workspace_isolation(self):
        self.run_bridge("setup")
        plan = self.run_bridge("send", "--mode", "plan", body="Plan alpha").stdout.strip()
        pending = self.run_bridge("send", body="duplicate", check=False)
        self.assertNotEqual(pending.returncode, 0)
        self.serve(0)
        self.serve(0)
        initial = self.record(plan, "receipt")
        session = initial["conversation_id"]
        logs = self.app / "brain" / session / ".system_generated" / "logs"
        with (logs / "transcript_full.jsonl").open("a") as stream:
            stream.write(json.dumps({
                "step_index": 3, "type": "USER_INPUT",
                "content": "<USER_REQUEST>\nManual follow-up\n</USER_REQUEST>",
            }) + "\n")
        self.run_bridge("stop", body=json.dumps({
            "conversationId": session, "fullyIdle": True,
            "workspacePaths": [str(self.workspaces[0])],
            "transcriptPath": str(logs / "transcript_full.jsonl"), "terminationReason": "error",
        }))
        self.assertEqual(self.run_bridge("receive", plan).stdout, REPLY)
        self.run_bridge("context", "--update", body='{"verification":"15 bytes verified"}')
        review = self.run_bridge("send", "--mode", "review", body="Review evidence").stdout.strip()
        self.serve(0)
        self.assertEqual(self.run_bridge("receive", review).stdout, REPLY)
        first = self.record(plan, "receipt")
        self.assertEqual(self.record(review, "receipt")["conversation_id"], first["conversation_id"])
        self.assertIn("15 bytes verified", self.record(review, "request")["prompt"])

        state = json.loads(self.run_bridge("context").stdout)
        self.assertEqual(state["last_review"]["answer"], REPLY)
        new_env = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}
        resumed = self.run_bridge("send", "--reopen", "--task", state["task_id"],
                                  body="Resume", env=new_env).stdout.strip()
        self.serve(0)
        self.assertEqual(self.run_bridge("receive", resumed, env=new_env).stdout, REPLY)
        self.assertEqual(json.loads(self.run_bridge("context", env=new_env).stdout), state)
        self.assertNotEqual(self.record(resumed, "receipt")["conversation_id"], first["conversation_id"])

        other = self.run_bridge("send", body="Plain question", cwd=self.workspaces[1]).stdout.strip()
        self.serve(0)
        self.assertFalse((self.state / self.thread / "message-000003.receipt.json").exists())
        self.serve(1)
        self.assertEqual(self.run_bridge("receive", other, cwd=self.workspaces[1]).stdout, REPLY)
        self.assertTrue(self.record(other, "request")["prompt"].startswith("Plain question\n\n<Codex 交互约定>"))
        self.assertNotEqual(self.record(other, "request")["task_id"], state["task_id"])
        calls = [json.loads(line) for line in (self.app / "calls.jsonl").read_text().splitlines()]
        self.assertEqual([call[0] for call in calls],
                         ["new-conversation", "send-message", "new-conversation", "new-conversation"])
        self.assertEqual(calls[-1][2], str(self.workspaces[1]))
        settings = json.loads(self.config_json.read_text())["sidecars"]
        self.assertEqual(settings[f"codex-antigravity-{self.ids[1]}"]["schemaVersion"], 1)
        self.assertEqual(json.loads(self.run_bridge("context").stdout), state)
        back = self.run_bridge("send", body="Back in the original directory").stdout.strip()
        self.assertEqual(self.record(back, "request")["conversation_id"], first["conversation_id"])

    def test_moving_installation_refreshes_the_hook_and_sidecar(self):
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="Before moving").stdout.strip()
        self.serve(0)
        self.assertEqual(self.run_bridge("receive", ticket).stdout, REPLY)
        moved = self.root / "new skill location" / "antigravity"
        moved.parent.mkdir()
        shutil.move(self.bridge.parents[1], moved)
        self.bridge = moved / "scripts" / "bridge.py"
        self.run_bridge("setup")
        ticket = self.run_bridge("send", body="After moving").stdout.strip()
        self.serve(0)
        self.assertEqual(self.run_bridge("receive", ticket).stdout, REPLY)
        self.assertEqual(json.loads(self.hooks_json.read_text())["existing"], {"enabled": False})

    def test_image_and_settings_metadata_do_not_block_background_or_continuation(self):
        self.run_bridge("setup")
        image = "<ADDITIONAL_METADATA>\nThe user has uploaded 1 image(s)\n</ADDITIONAL_METADATA>"
        change = "<USER_SETTINGS_CHANGE>\nModel Selection\n</USER_SETTINGS_CHANGE>"
        original = None
        for suffix in (image + "\n" + change, change, image):
            ticket = self.run_bridge("send", body="Keep going").stdout.strip()
            worker = {**self.env, "CODEX_THREAD_ID": str(uuid.uuid4())}
            self.run_bridge("delegate", ticket, worker["CODEX_THREAD_ID"])
            self.serve(0, FIXTURE_INPUT="<USER_REQUEST>\n\n</USER_REQUEST>\n" + suffix)
            reply = self.run_bridge("watch", ticket, "--timeout", "0", env=worker)
            self.assertEqual(reply.stdout, "Antigravity：\n\n" + REPLY)
            cid = self.record(ticket, "receipt")["conversation_id"]
            original = original or cid
            self.assertEqual(cid, original)
        self.assertEqual(len((self.app / "calls.jsonl").read_text().splitlines()), 3)

    def test_manual_followup_is_still_a_turn_boundary(self):
        self.run_bridge("setup")
        for content in ("<USER_REQUEST>\nActual request\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nx\n</ADDITIONAL_METADATA>",
                        "<USER_REQUEST>\nIncomplete"):
            ticket = self.run_bridge("send", "--new", body="Question").stdout.strip()
            self.serve(0, FIXTURE_INPUT=content, FIXTURE_ANSWER="Not the requested reply")
            result = self.run_bridge("receive", ticket, "--timeout", "0", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

    def test_terminal_error_is_reported_and_next_new_input_can_continue(self):
        self.run_bridge("setup")
        for reason in ("ERROR", "CANCELLED", "MAX_STEPS_EXCEEDED"):
            ticket = self.run_bridge("send", body="Attempt").stdout.strip()
            self.serve(0, FIXTURE_REASON=reason)
            result = self.run_bridge("receive", ticket, "--timeout", "0", check=False)
            self.assertIn(reason, result.stderr)
            self.assertEqual(result.stdout, "")
        next_ticket = self.run_bridge("send", body="New request").stdout.strip()
        self.serve(0)
        self.assertEqual(self.run_bridge("receive", next_ticket, "--timeout", "0").stdout, REPLY)
        calls = [json.loads(row) for row in (self.app / "calls.jsonl").read_text().splitlines()]
        self.assertEqual(len(calls), 4)
        self.assertEqual(len(set(item[1] for item in calls)), 1)

    def test_native_reply_survives_a_restart_notice(self):
        self.run_bridge("setup")
        initial = self.run_bridge("send", body="Start a conversation").stdout.strip()
        self.serve(0)
        self.assertEqual(self.run_bridge("receive", initial).stdout, REPLY)

        followup = self.run_bridge("send", body="Continue in the same conversation").stdout.strip()
        self.serve(0, FIXTURE_RESTART_NOTICE="1")
        self.assertEqual(self.run_bridge("receive", followup, "--timeout", "1").stdout, REPLY)

    def test_worker_rechecks_binding_and_marks_interrupted_delivery(self):
        self.run_bridge("setup")
        tickets = []
        for thread in sorted([self.thread, str(uuid.uuid4())]):
            env = {**self.env, "CODEX_THREAD_ID": thread}
            ticket = self.run_bridge("send", body="Queued request", env=env).stdout.strip()
            tickets.append(ticket)
        self.serve(0, FIXTURE_DISABLE_AFTER_SEND="1")
        self.assertEqual(self.record(tickets[0], "receipt")["status"], "sent")
        self.assertEqual(self.record(tickets[1], "receipt")["status"], "error")
        self.assertEqual(len((self.app / "calls.jsonl").read_text().splitlines()), 1)
        settings = json.loads(self.config_json.read_text())
        settings["sidecars"][f"codex-antigravity-{self.ids[0]}"]["enabled"] = True
        self.config_json.write_text(json.dumps(settings))
        thread = str(uuid.uuid4())
        env = {**self.env, "CODEX_THREAD_ID": thread}
        ticket = self.run_bridge("send", body="Interrupted request", env=env).stdout.strip()
        stage = ticket.split("/")[1]
        (self.state / thread / f"{stage}.receipt.json").write_text('{"status":"dispatching"}')
        self.serve(0)
        self.assertEqual(self.record(ticket, "receipt")["status"], "uncertain")
        self.assertEqual(len((self.app / "calls.jsonl").read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
