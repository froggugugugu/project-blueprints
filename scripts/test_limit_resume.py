#!/usr/bin/env python3
"""limit_resume.py(`/limit-resume` skill のランナー)の機能テスト。

解除時刻の読み取り・キューの解釈・結果の分類を単体で確かめ、偽の `claude` を差し替えて
「上限 → 待機 → セッション再開 → 完了」「STOP ファイルで停止」「再実行で done を飛ばす」までを通しで確かめる。
安全策(bypassPermissions・従量課金の設定・STOP・二重起動の拒否、危険なフラグを引数に入れない、
改ざんされた state.json のセッション ID を使わない、上限待ちの打ち切り)は `main()` を通して確かめる。
実際の CLI もモデルも呼ばない。日英ミラーのランナーが同一ファイルであることも検査する。

使い方: python3 scripts/test_limit_resume.py   (validate-harness.sh --limit-resume からも呼ばれる)
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REL = ".agents/skills/limit-resume/scripts/limit_resume.py"
SCRIPT = REPO / "project-blueprint" / REL

# テンプレートの中に __pycache__ を作らない(日英ミラーの構成一致を崩すため)
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("limit_resume", SCRIPT)
lr = importlib.util.module_from_spec(spec)
sys.modules["limit_resume"] = lr
spec.loader.exec_module(lr)

TOKYO = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime(2026, 11, 24, 22, 30, tzinfo=TOKYO)  # 火曜


class ParseResetTime(unittest.TestCase):
    def p(self, text: str) -> dt.datetime | None:
        return lr.parse_reset_time(text, NOW)

    def test_epoch(self) -> None:
        r = self.p("Claude AI usage limit reached|1764000000")
        self.assertEqual(int(r.timestamp()), 1764000000)

    def test_time_only_rolls_to_tomorrow(self) -> None:
        self.assertEqual(self.p("5-hour limit reached ∙ resets 3am"), NOW.replace(day=25, hour=3, minute=0))

    def test_time_today(self) -> None:
        self.assertEqual(self.p("You've hit your limit · resets 11:30pm"), NOW.replace(hour=23, minute=30))

    def test_explicit_timezone(self) -> None:
        r = self.p("Session limit reached ∙ resets 3pm (UTC)")
        self.assertEqual(r.astimezone(dt.timezone.utc).hour, 15)
        self.assertGreater(r, NOW)

    def test_weekday(self) -> None:
        r = self.p("Weekly limit reached ∙ resets Mon 10am")
        self.assertEqual((r.weekday(), r.hour), (0, 10))
        self.assertEqual(r.date(), dt.date(2026, 11, 30))

    def test_month_day(self) -> None:
        self.assertEqual(self.p("Weekly limit reached ∙ resets Nov 28, 10am"), NOW.replace(day=28, hour=10, minute=0))

    def test_month_day_past_goes_next_year(self) -> None:
        self.assertEqual(self.p("resets Jan 2, 9am").year, 2027)

    def test_relative(self) -> None:
        self.assertEqual(self.p("You've hit your usage limit. Try again in 2 hours 13 minutes."), NOW + dt.timedelta(hours=2, minutes=13))

    def test_try_again_at(self) -> None:
        self.assertEqual(self.p("usage limit. try again at 3:15 AM"), NOW.replace(day=25, hour=3, minute=15))

    def test_just_passed_is_unknown_instead_of_rolling_over(self) -> None:
        # 解除直後に同じ解除時刻が返っても、翌日・翌週まで眠らない(None = 短いバックオフ)
        self.assertIsNone(self.p("5-hour limit reached ∙ resets 10:29pm"))
        self.assertIsNone(self.p("Weekly limit reached ∙ resets Tue 10:10pm"))
        self.assertEqual(self.p("Weekly limit reached ∙ resets Tue 9am").date(), dt.date(2026, 12, 1))

    def test_absurd_relative_time_is_unknown(self) -> None:
        self.assertIsNone(self.p("usage limit. try again in 99999999999 days"))

    def test_unknown(self) -> None:
        self.assertIsNone(self.p("usage limit reached"))
        self.assertIsNone(self.p("resets 5"))


class Classify(unittest.TestCase):
    def test_kinds(self) -> None:
        self.assertEqual(lr.classify(0, "all good", False), "ok")
        self.assertEqual(lr.classify(1, "5-hour limit reached ∙ resets 3am", True), "limit")
        self.assertEqual(lr.classify(1, "API Error: 529 overloaded", True), "transient")
        self.assertEqual(lr.classify(1, "TypeError in test", True), "error")
        self.assertEqual(lr.classify(0, "usage limit", True), "limit")

    def test_not_a_usage_limit(self) -> None:
        # 待っても解消しないもの・たまたま 429 という数字を含むものを上限と読まない
        self.assertEqual(lr.classify(1, "Context limit reached · /compact or /clear to continue", True), "error")
        self.assertEqual(lr.classify(1, "hook took 429 ms and failed", True), "error")
        self.assertEqual(lr.classify(1, "API Error: 429 too many", True), "limit")
        self.assertEqual(lr.classify(1, "HTTP 429", True), "limit")

    def test_claude_model_answer_is_not_a_limit(self) -> None:
        # max turns で止まった回答に "rate limit" が含まれても、上限とは判定しない(待機と再実行の無限ループを防ぐ)
        out = json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "session_id": "s",
                          "result": "rate limit のミドルウェアを途中まで実装しました"})
        r = lr.parse_claude_output(out, "")
        self.assertTrue(r.is_error)
        self.assertEqual(lr.classify(1, r.error_text, r.is_error), "error")

    def test_claude_api_error_result_is_a_limit(self) -> None:
        out = json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": "Claude AI usage limit reached|1764000000"})
        r = lr.parse_claude_output(out, "")
        self.assertEqual(lr.classify(1, r.error_text, r.is_error), "limit")
        self.assertEqual(int(lr.parse_reset_time(r.error_text, NOW).timestamp()), 1764000000)

    def test_claude_plain_text_error(self) -> None:
        r = lr.parse_claude_output("5-hour limit reached ∙ resets 3am", "")
        self.assertEqual(lr.classify(1, r.error_text, r.is_error), "limit")

    def test_codex_events(self) -> None:
        ev = lambda **k: json.dumps(k)  # noqa: E731
        failed = "\n".join([ev(type="thread.started", thread_id="t-1"), ev(type="turn.started"),
                            ev(type="turn.failed", error={"message": "You've hit your usage limit. Try again in 3 hours 5 minutes."})])
        r = lr.parse_codex_output(failed, "")
        self.assertEqual((r.session_id, r.is_error), ("t-1", True))
        self.assertEqual(lr.classify(1, r.error_text, r.is_error), "limit")
        self.assertEqual(lr.parse_reset_time(r.error_text, NOW), NOW + dt.timedelta(hours=3, minutes=5))

        # 回答に "usage limit" が含まれても、turn.completed で終わっていれば成功(途中の再接続 error も無視)
        ok = "\n".join([ev(type="thread.started", thread_id="t-2"),
                        ev(type="error", message="Reconnecting... 1/5"),
                        ev(type="item.completed", item={"type": "agent_message", "text": "usage limit の表示を直しました"}),
                        ev(type="turn.completed", usage={"input_tokens": 10, "output_tokens": 2})])
        r = lr.parse_codex_output(ok, "")
        self.assertFalse(r.is_error)
        self.assertEqual(lr.classify(0, r.error_text, r.is_error), "ok")
        self.assertEqual(r.tokens, {"input_tokens": 10, "output_tokens": 2})

        # 失敗したタスクの回答に "rate limit" があっても、エラー本文に無ければ上限ではない
        bad = "\n".join([ev(type="item.completed", item={"type": "agent_message", "text": "rate limit を実装できませんでした"}),
                         ev(type="turn.failed", error={"message": "tool call failed"})])
        r = lr.parse_codex_output(bad, "")
        self.assertEqual(lr.classify(1, r.error_text, r.is_error), "error")


class Queue(unittest.TestCase):
    def test_parse(self) -> None:
        q = textwrap.dedent("""\
            # キュー
            <!-- 説明 -->
            ## t1
            一つ目

            ## t2
            二つ目
            ## empty
            """)
        tasks = lr.parse_queue(q)
        self.assertEqual([(x.id, x.prompt) for x in tasks], [("t1", "一つ目"), ("t2", "二つ目")])

    def test_heading_inside_code_fence_is_body(self) -> None:
        tasks = lr.parse_queue("## a\nDo X.\n```md\n## Summary\ntext\n```\n### 完了条件\nnpm test\n## b\ny\n")
        self.assertEqual([x.id for x in tasks], ["a", "b"])
        self.assertIn("## Summary", tasks[0].prompt)

    def test_bad_id_is_refused(self) -> None:
        # 本文の小見出しが別タスクとして無人実行されるより、止まるほうが安全
        for bad in ("完了条件", "--help me", "../../x", "a b"):
            with self.assertRaises(ValueError, msg=bad):
                lr.parse_queue(f"## ok\nx\n## {bad}\ny\n")

    def test_duplicate(self) -> None:
        with self.assertRaises(ValueError):
            lr.parse_queue("## a\nx\n## a\ny\n")


FAKE_CLAUDE = """#!/usr/bin/env python3
import json, sys, pathlib
args = sys.argv[1:]
d = pathlib.Path(sys.argv[0]).parent
calls = d / "calls.jsonl"
with calls.open("a") as f:
    f.write(json.dumps(args) + "\\n")
n = sum(1 for _ in calls.open())
prompt = args[-1]
if "LIMIT_ONCE" in prompt and n == 1:
    print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "session_id": "s-1",
                      "result": "5-hour limit reached \\u2219 resets 11:40pm (Asia/Tokyo)"}))
    sys.exit(1)
if "ALWAYS_LIMIT_PAST" in prompt:
    print("Claude AI usage limit reached|1700000000")
    sys.exit(1)
if "ALWAYS_LIMIT" in prompt:
    print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": "rate limit exceeded"}))
    sys.exit(1)
if "BAD_SESSION" in prompt and n == 1:
    print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "session_id": "--dangerously-skip-permissions",
                      "result": "usage limit. try again in 1 hours"}))
    sys.exit(1)
if "HANG" in prompt:
    import subprocess, time
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    (d / "grandchild.pid").write_text(str(child.pid))
    time.sleep(60)
if "ALWAYS_FAIL" in prompt:
    print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "session_id": "s-x", "result": "tests failed"}))
    sys.exit(1)
if "MAX_TURNS_RATE" in prompt:
    print(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "session_id": "s-m",
                      "result": "rate limit の実装が途中です"}))
    sys.exit(1)
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "session_id": "s-2",
                  "result": "done", "total_cost_usd": 0.42}))
"""

FAKE_CODEX = """#!/usr/bin/env python3
import json, os, sys, pathlib
args = sys.argv[1:]
if args[:2] == ["login", "status"]:
    print(os.environ.get("FAKE_CODEX_LOGIN", "Logged in using ChatGPT"))
    sys.exit(0)
d = pathlib.Path(sys.argv[0]).parent
calls = d / "calls.jsonl"
with calls.open("a") as f:
    f.write(json.dumps(args) + "\\n")
n = sum(1 for _ in calls.open())
prompt = args[-1]
ev = lambda **k: print(json.dumps(k))
if "resume" in args:
    ev(type="thread.started", thread_id=args[-2])
else:
    ev(type="thread.started", thread_id="t-%d" % n)
ev(type="turn.started")
if "LIMIT_ONCE" in prompt and n == 1:
    ev(type="turn.failed", error={"message": "You've hit your usage limit. Try again in 3 hours 5 minutes."})
    sys.exit(1)
ev(type="item.completed", item={"type": "agent_message", "text": "usage limit の文言も含めて完了"})
ev(type="turn.completed", usage={"input_tokens": 100, "output_tokens": 5})
"""


class EndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        fake = self.tmp / "claude"
        fake.write_text(FAKE_CLAUDE, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        os.environ["LIMIT_RESUME_CLAUDE_BIN"] = str(fake)
        fake_codex = self.tmp / "codex"
        fake_codex.write_text(FAKE_CODEX, encoding="utf-8")
        fake_codex.chmod(fake_codex.stat().st_mode | stat.S_IEXEC)
        os.environ["LIMIT_RESUME_CODEX_BIN"] = str(fake_codex)
        for k in (*lr.CLAUDE_METERED_ENV, "CODEX_API_KEY", "OPENAI_API_KEY", "FAKE_CODEX_LOGIN"):
            os.environ.pop(k, None)
        self.queue = self.tmp / "queue.md"
        self.state = self.tmp / "state"
        self.slept: list[float] = []
        self.clock_now = NOW

    def clock(self) -> dt.datetime:
        return self.clock_now

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.clock_now += dt.timedelta(seconds=s)

    def runner(self, *extra: str) -> "lr.Runner":
        a = lr.build_parser().parse_args(["--queue", str(self.queue), "--state-dir", str(self.state), *extra])
        return lr.Runner(a, sleep=self.sleep, clock=self.clock)

    def calls(self) -> list[list[str]]:
        p = self.tmp / "calls.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def test_limit_then_resume_session(self) -> None:
        self.queue.write_text("## a\nLIMIT_ONCE をやる\n## b\n次の作業\n", encoding="utf-8")
        r = self.runner()
        # 実時間で眠らないよう、待機の長さを 0 に縮める(時刻の計算は wait ログで確かめる)
        orig = r.wait_until
        waits: list[dt.datetime] = []
        r.wait_until = lambda target, reason: (waits.append(target), orig(self.clock_now, reason))[1]
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 0)
        self.assertEqual(waits[0], NOW.replace(hour=23, minute=42))  # 11:40pm + 既定の余裕 120 秒
        c = self.calls()
        self.assertEqual(len(c), 3)
        self.assertIn("--resume", c[1])
        self.assertIn("s-1", c[1])
        self.assertIn("--permission-mode", c[0])
        self.assertEqual(c[0][c[0].index("--permission-mode") + 1], "dontAsk")
        st = json.loads((self.state / "state.json").read_text())
        self.assertEqual({k: v["status"] for k, v in st["tasks"].items()}, {"a": "done", "b": "done"})
        log = [json.loads(x) for x in (self.state / "runs.jsonl").read_text().splitlines()]
        self.assertTrue(any(x["event"] == "wait" for x in log))
        self.assertTrue(any(x.get("cost_usd_api_equivalent") == 0.42 for x in log))

    def test_codex_limit_then_resume_thread(self) -> None:
        self.queue.write_text("## a\nLIMIT_ONCE をやる\n## b\n次の作業\n", encoding="utf-8")
        r = self.runner("--agent", "codex")
        orig = r.wait_until
        waits: list[dt.datetime] = []
        r.wait_until = lambda target, reason: (waits.append(target), orig(self.clock_now, reason))[1]
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 0)
        self.assertEqual(waits[0], NOW + dt.timedelta(hours=3, minutes=5, seconds=120))
        c = self.calls()
        self.assertEqual(len(c), 3)
        self.assertEqual(c[0][:2], ["exec", "--json"])
        self.assertEqual(c[1][:3], ["exec", "resume", "--json"])
        self.assertEqual(c[1][-2], "t-1")  # 上限で中断したスレッドを続ける
        self.assertEqual(c[2][:2], ["exec", "--json"])  # 次のタスクは新しいスレッド
        st = json.loads((self.state / "state.json").read_text())
        self.assertEqual({k: v["status"] for k, v in st["tasks"].items()}, {"a": "done", "b": "done"})
        log = [json.loads(x) for x in (self.state / "runs.jsonl").read_text().splitlines()]
        self.assertTrue(any(x.get("tokens") == {"input_tokens": 100, "output_tokens": 5} for x in log))

    def test_failed_answer_mentioning_rate_limit_does_not_wait(self) -> None:
        self.queue.write_text("## a\nMAX_TURNS_RATE\n", encoding="utf-8")
        r = self.runner()
        r.wait_until = lambda target, reason: self.fail("上限と誤判定して待機した")
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 1)
        self.assertEqual(len(self.calls()), 2)  # 通常の失敗として --max-attempts 回で打ち切る

    def test_wait_uses_wall_clock(self) -> None:
        # スリープ復帰で壁時計が大きく進んだら、残りを待たずに再開する(monotonic だとスリープ分だけ遅れる)
        r = self.runner()
        calls: list[float] = []

        def jump(s: float) -> None:
            calls.append(s)
            self.clock_now += dt.timedelta(hours=2)
        r.sleep = jump
        r.wait_until(NOW + dt.timedelta(hours=4), "x")
        self.assertEqual(len(calls), 2)

    def test_rerun_skips_done_and_failure_is_recorded(self) -> None:
        self.queue.write_text("## a\nふつう\n## bad\nALWAYS_FAIL\n", encoding="utf-8")
        self.assertEqual(self.runner().run(lr.parse_queue(self.queue.read_text())), 1)
        self.assertEqual(len(self.calls()), 3)  # a 1 回 + bad 2 回(--max-attempts 既定 2)
        self.assertEqual(self.runner().run(lr.parse_queue(self.queue.read_text())), 1)
        self.assertEqual(len(self.calls()), 3)  # done と failed は再実行しない

    def test_stop_file(self) -> None:
        self.queue.write_text("## a\nふつう\n", encoding="utf-8")
        self.state.mkdir()
        (self.state / "STOP").touch()
        self.assertEqual(self.runner().run(lr.parse_queue(self.queue.read_text())), 3)
        self.assertEqual(self.calls(), [])

    def test_max_wait_exceeded_exits(self) -> None:
        r = self.runner("--max-wait-hours", "1")
        with self.assertRaises(SystemExit):
            r.wait_until(NOW + dt.timedelta(hours=5), "x")

    def test_preflight(self) -> None:
        a = lr.build_parser().parse_args(["--queue", "q", "--permission-mode", "bypassPermissions"])
        self.assertTrue(lr.preflight(a))
        # サブスク以外(API キー・別の認証トークン・Bedrock / Vertex / Foundry・別のエンドポイント)へ向ける設定はどれも止める
        for key in lr.CLAUDE_METERED_ENV:
            os.environ[key] = "dummy"
            try:
                a = lr.build_parser().parse_args(["--queue", "q"])
                self.assertTrue(lr.preflight(a), key)
                a = lr.build_parser().parse_args(["--queue", "q", "--allow-api-key"])
                self.assertFalse(lr.preflight(a), key)
            finally:
                os.environ.pop(key, None)

    # ── 安全策が main() で実際に強制されること ──

    def main(self, *extra: str) -> int:
        import contextlib
        import io
        self.out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            try:
                return lr.main(["--queue", str(self.queue), "--state-dir", str(self.state), *extra])
            except SystemExit as e:  # argparse の拒否
                return int(e.code or 0)

    DANGEROUS = ("dangerously", "bypass", "yolo", "full-auto", "danger-full-access", "approval_policy")

    def assert_no_dangerous_args(self) -> None:
        for call in self.calls():
            for arg in call[:-1]:  # 最後の引数はプロンプト
                self.assertFalse(any(d in arg for d in self.DANGEROUS), call)

    def test_main_refuses_bypass_api_key_and_stop(self) -> None:
        self.queue.write_text("## a\nふつう\n", encoding="utf-8")
        self.assertEqual(self.main("--permission-mode", "bypassPermissions"), 2)
        self.assertEqual(self.main("--permission-mode=bypassPermissions"), 2)
        self.assertEqual(self.main("--model=--dangerously-skip-permissions"), 2)
        os.environ["ANTHROPIC_API_KEY"] = "dummy"
        try:
            self.assertEqual(self.main(), 2)
            self.assertEqual(self.main("--dry-run"), 2)  # NG があれば dry-run も 0 を返さない
            self.assertIn("NG:", self.out.getvalue())
        finally:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        self.state.mkdir(exist_ok=True)
        (self.state / "STOP").touch()
        self.assertEqual(self.main(), 2)
        self.assertEqual(self.calls(), [])  # どの場合もエージェントを 1 度も起動していない

    def test_dry_run_and_status_do_not_run_or_notify(self) -> None:
        self.queue.write_text("## a\nふつう\n", encoding="utf-8")
        marker = self.tmp / "notified"
        for flag in ("--dry-run", "--status"):
            self.assertEqual(self.main("--notify-cmd", f"touch {marker}", flag), 0)
        self.assertEqual(self.calls(), [])
        self.assertFalse(marker.exists())
        self.assertFalse((self.state / "state.json").exists())

    def test_main_runs_and_passes_no_dangerous_flags(self) -> None:
        self.queue.write_text("## a\nふつう\n", encoding="utf-8")
        self.assertEqual(self.main("--model", "claude-sonnet-5-5"), 0)
        self.assertEqual(self.main("--agent", "codex", "--retry-failed"), 0)
        self.assertEqual(len(self.calls()), 1)  # 2 回目は done を飛ばす
        self.assert_no_dangerous_args()

    def test_second_runner_on_same_state_dir_is_refused(self) -> None:
        self.queue.write_text("## a\nふつう\n", encoding="utf-8")
        lock = lr.acquire_lock(self.state)
        try:
            self.assertEqual(self.main(), 2)
            self.assertEqual(self.calls(), [])
        finally:
            lock.close()
        self.assertEqual(self.main(), 0)

    def test_tampered_session_id_never_reaches_argv(self) -> None:
        # state.json はエージェントが書ける。そこに仕込まれたフラグを --resume の値として渡さない
        self.queue.write_text("## a\nふつう\n", encoding="utf-8")
        self.state.mkdir()
        for agent in ("claude", "codex"):
            (self.state / "state.json").write_text(json.dumps({"tasks": {"a": {
                "status": "pending", "attempts": 0,
                "session_id": "--dangerously-skip-permissions" if agent == "claude" else "--dangerously-bypass-approvals-and-sandbox"}}}))
            self.assertEqual(self.main("--agent", agent), 0)
        self.assertEqual(len(self.calls()), 2)
        self.assert_no_dangerous_args()
        for call in self.calls():
            self.assertNotIn("--resume", call)
            self.assertNotIn("resume", call)

    def test_session_id_from_cli_output_is_validated(self) -> None:
        self.queue.write_text("## a\nBAD_SESSION\n", encoding="utf-8")
        r = self.runner()
        r.wait_until = lambda target, reason: None
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 0)
        self.assert_no_dangerous_args()
        self.assertNotIn("--resume", self.calls()[1])

    def test_resume_keeps_permission_mode(self) -> None:
        self.queue.write_text("## a\nLIMIT_ONCE をやる\n", encoding="utf-8")
        r = self.runner("--permission-mode", "acceptEdits")
        r.wait_until = lambda target, reason: None
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 0)
        for call in self.calls():
            self.assertEqual(call[call.index("--permission-mode") + 1], "acceptEdits")
        self.assert_no_dangerous_args()

    def test_corrupt_state_is_refused(self) -> None:
        self.queue.write_text("## a\nふつう\n", encoding="utf-8")
        self.state.mkdir()
        for bad in ("{", "[]", '{"tasks": {"a": "x"}}', '{"tasks": {"a": {"status": "weird"}}}', '{"tasks": []}'):
            (self.state / "state.json").write_text(bad)
            self.assertEqual(self.main(), 2, bad)
            self.assertEqual(self.main("--status"), 2, bad)
        self.assertEqual(self.calls(), [])
        # 欠けたキーや型の違う値は補って進む
        (self.state / "state.json").write_text('{"tasks": {"a": {"status": "pending", "session_id": 123, "attempts": "x"}}}')
        self.assertEqual(self.main(), 0)

    # ── 待機と打ち切り ──

    def test_past_reset_time_backs_off_instead_of_spinning(self) -> None:
        self.queue.write_text("## a\nALWAYS_LIMIT_PAST\n", encoding="utf-8")
        r = self.runner("--max-limit-waits", "4")
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 1)
        self.assertEqual(len(self.calls()), 5)
        waits = [x["seconds"] for x in self.log() if x["event"] == "wait"]
        self.assertEqual(waits, [900, 1800, 3600, 7200])  # 15 分から倍々。待機なしでは回らない

    def test_limit_waits_are_capped(self) -> None:
        self.queue.write_text("## a\nALWAYS_LIMIT\n## b\nふつう\n", encoding="utf-8")
        r = self.runner("--max-limit-waits", "3")
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 1)
        st = json.loads((self.state / "state.json").read_text())["tasks"]
        self.assertEqual((st["a"]["status"], st["a"]["session_id"], st["b"]["status"]), ("failed", None, "done"))
        waits = [x["seconds"] for x in self.log() if x["event"] == "wait"]
        self.assertEqual(waits, [900, 1800, 3600])
        self.assertLessEqual(max(waits), 7200)

    def test_stop_during_wait(self) -> None:
        self.queue.write_text("## a\nALWAYS_LIMIT\n", encoding="utf-8")
        r = self.runner()

        def sleep(s: float) -> None:
            self.sleep(s)
            (self.state / "STOP").touch()
        r.sleep = sleep
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 3)
        self.assertEqual(len(self.calls()), 1)

    def log(self) -> list[dict]:
        return [json.loads(x) for x in (self.state / "runs.jsonl").read_text().splitlines()]

    # ── 状態の引き継ぎ ──

    def test_changed_task_body_runs_again(self) -> None:
        self.queue.write_text("## a\n一回目の本文\n", encoding="utf-8")
        self.assertEqual(self.main(), 0)
        self.assertEqual(self.main(), 0)
        self.assertEqual(len(self.calls()), 1)
        self.queue.write_text("## a\n別の作業に書き換えた\n", encoding="utf-8")
        self.assertEqual(self.main(), 0)
        self.assertEqual(len(self.calls()), 2)
        self.assertIn("別の作業", self.calls()[1][-1])

    def test_retry_failed_starts_a_fresh_session(self) -> None:
        self.queue.write_text("## bad\nALWAYS_FAIL\n", encoding="utf-8")
        self.assertEqual(self.main(), 1)
        st = json.loads((self.state / "state.json").read_text())["tasks"]["bad"]
        self.assertEqual((st["status"], st["session_id"]), ("failed", None))
        self.assertEqual(self.main("--retry-failed"), 1)
        self.assertEqual(len(self.calls()), 4)
        for call in self.calls():
            self.assertNotIn("--resume", call)

    def test_stop_on_failure(self) -> None:
        self.queue.write_text("## bad\nALWAYS_FAIL\n## b\nふつう\n", encoding="utf-8")
        self.assertEqual(self.main("--stop-on-failure"), 1)
        self.assertEqual(len(self.calls()), 2)  # b には進まない

    def test_timeout_kills_the_whole_process_group(self) -> None:
        self.queue.write_text("## a\nHANG\n", encoding="utf-8")
        r = self.runner("--task-timeout-min", "0.02", "--max-attempts", "1")
        self.assertEqual(r.run(lr.parse_queue(self.queue.read_text())), 1)
        pid = int((self.tmp / "grandchild.pid").read_text())
        import time
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            os.kill(pid, 9)
            self.fail("タイムアウト後もエージェントの子プロセスが残っている")
        self.assertTrue(any(x.get("outcome") == "timeout" for x in self.log()))

    def test_preflight_codex(self) -> None:
        codex = lambda *x: lr.build_parser().parse_args(["--queue", "q", "--agent", "codex", *x])  # noqa: E731
        self.assertFalse(lr.preflight(codex()))  # ChatGPT でログイン、キー無し
        for key in ("CODEX_API_KEY", "OPENAI_API_KEY"):
            os.environ[key] = "dummy"
            try:
                self.assertTrue(lr.preflight(codex()), key)
                self.assertFalse(lr.preflight(codex("--allow-api-key")), key)
            finally:
                os.environ.pop(key, None)
        os.environ["FAKE_CODEX_LOGIN"] = "Logged in using an API key - sk-***"
        try:
            self.assertEqual(lr.codex_login_method(), "apikey")
            self.assertTrue(lr.preflight(codex()))
            self.assertFalse(lr.preflight(codex("--allow-api-key")))
        finally:
            os.environ.pop("FAKE_CODEX_LOGIN", None)


class Mirror(unittest.TestCase):
    def test_identical(self) -> None:
        en = REPO / "project-blueprint-en" / REL
        self.assertEqual(SCRIPT.read_bytes(), en.read_bytes(), "日英ミラーの limit_resume.py は同一ファイルとして保守する")


if __name__ == "__main__":
    unittest.main(verbosity=1)
