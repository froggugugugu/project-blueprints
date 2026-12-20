#!/usr/bin/env python3
"""limit_resume.py — 使用上限で止まったら解除時刻まで待ち、キューの続きを無人で回すランナー。

Claude Code(`claude -p`)または Codex(`codex exec`)にキューのタスクを 1 件ずつ渡す。
使用上限(5 時間・週次)に当たったら、メッセージから解除時刻を読み取り、その時刻まで眠ってから再開する。
読み取れないときは指数バックオフで待つ。状態はファイルに残すので、止めても同じコマンドで続きから再開できる。

使い方:
  python3 .agents/skills/limit-resume/scripts/limit_resume.py --queue output/tasks/limit-resume-queue.md
  python3 .agents/skills/limit-resume/scripts/limit_resume.py --queue <file> --dry-run
  python3 .agents/skills/limit-resume/scripts/limit_resume.py --queue <file> --status
  touch testreport/limit-resume/STOP     # 実行中のランナーを、待機中または次のタスクの前で止める

標準ライブラリだけで動く(Python 3.9 以上。zoneinfo を使う。macOS / Linux)。日英ミラーで同一のファイル。
テスト用に、エージェントの実行ファイルは環境変数 LIMIT_RESUME_CLAUDE_BIN / LIMIT_RESUME_CODEX_BIN で差し替えられる。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]
try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python 3.8
    ZoneInfo = None  # type: ignore[assignment]

JA = os.environ.get("LANG", "").lower().startswith("ja") or os.environ.get("LIMIT_RESUME_LANG", "") == "ja"


def t(ja: str, en: str) -> str:
    return ja if JA else en


# 無人実行であることを各タスクの先頭で伝える。質問で止まると、待機と再開の仕組みが意味を失うため
UNATTENDED_HEADER = (
    "これは無人実行のタスクです。ユーザーに質問せず、判断が必要なら理由を書いて中断してください。"
    "push・merge・削除など不可逆な操作はタスクに明記されていない限り行わないでください。"
    "最後に、実行した検証コマンドとその結果を書いてください。\n\n"
)
CONTINUE_PROMPT = "使用上限で中断した作業の続きを進めてください。完了済みの手順はやり直さないでください。"

# 使用上限を示す文言(Claude Code / Codex)。上限ではない一時エラー(overloaded)は短い待機で再試行する
# 「context limit reached」(文脈長の上限)は待っても解消しないので除く。429 は「took 429 ms」のような数字に反応しないよう、
# エラーコードとして書かれた形だけを拾う
LIMIT_RE = re.compile(
    r"usage limit|(?<!context )limit reached|hit your (?:usage )?limit|session limit|weekly limit|5-hour limit"
    r"|rate[ _]limit|quota exceeded|too many requests|(?:status|error|code|http)[ :=]*429\b",
    re.I,
)
TRANSIENT_RE = re.compile(r"overloaded|\b529\b|\b503\b|connection (?:reset|refused)|timed? ?out", re.I)

# 解除時刻が「たった今過ぎた」ように読めるときは、翌日・翌週へ繰り上げずに「不明」として短いバックオフで待つ。
# 解除直後に同じ解除時刻のメッセージが返ることがあり(時計のずれ・反映の遅れ)、繰り上げると 1 日〜7 日眠ってしまう
JUST_PASSED = dt.timedelta(minutes=30)
# 再開用のセッション ID・モデル名・タスク id として受け付ける形。先頭を英数字に限るので、CLI のオプション(`--...`)としては渡らない。
# state.json はエージェントが書ける場所にあるため、そこから読んだ値を検証せずに引数へ入れない
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/\[\]-]{0,127}$")
TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
STATUSES = ("pending", "done", "failed")

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
WEEKDAYS = {d: i for i, d in enumerate(["mon", "tue", "wed", "thu", "fri", "sat", "sun"])}


# ── 解除時刻の読み取り ─────────────────────────────────────────

def _tz(name: str | None, default: dt.tzinfo) -> dt.tzinfo:
    if name and ZoneInfo is not None:
        try:
            return ZoneInfo(name.strip())
        except Exception:  # noqa: BLE001 - 不明なタイムゾーン名はローカル時刻として扱う
            return default
    return default


def _hour(h: int, ampm: str | None) -> int:
    if ampm:
        ampm = ampm.lower()
        if ampm == "pm" and h != 12:
            return h + 12
        if ampm == "am" and h == 12:
            return 0
    return h


def parse_reset_time(text: str, now: dt.datetime) -> dt.datetime | None:
    """上限メッセージから解除時刻(aware datetime)を読み取る。読めなければ None。

    now は aware datetime(既定のタイムゾーンとして使う)。
    対応する形:
      - `usage limit reached|1748995200`(エポック秒)
      - `resets 3pm` / `resets 3:30pm (Asia/Tokyo)` / `resets Mon 10am` / `resets Nov 28, 10am`
      - `try again in 2 hours 13 minutes` / `try again at 3:15 PM`
    """
    m = re.search(r"limit reached\|(\d{10})\b", text, re.I)
    if m:
        return dt.datetime.fromtimestamp(int(m.group(1)), tz=now.tzinfo)

    m = re.search(r"(?:try again|retry|resets?) in\s+((?:\d+\s*(?:days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b[\s,and]*)+)", text, re.I)
    if m:
        total = 0
        for num, unit in re.findall(r"(\d+)\s*([a-z]+)", m.group(1), re.I):
            u = unit.lower()
            mult = 86400 if u.startswith("d") else 3600 if u.startswith("h") else 60 if u.startswith("m") else 1
            total += int(num) * mult
        if 0 < total <= 366 * 86400:  # 桁外れの値は読み違いとして扱う(timedelta の桁あふれも防ぐ)
            return now + dt.timedelta(seconds=total)

    m = re.search(
        r"(?:resets?|reset at|try again at|available again at)\s+(?:on\s+)?"
        r"(?:(?P<wd>mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?"
        r"(?:(?P<mon>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?P<day>\d{1,2}),?\s+(?:at\s+)?)?"
        r"(?P<h>\d{1,2})(?::(?P<min>\d{2}))?\s*(?P<ampm>am|pm)?"
        r"(?:\s*\((?P<tz>[A-Za-z_]+/[A-Za-z_/+-]+|UTC)\))?",
        text, re.I,
    )
    if not m:
        return None
    if not m.group("ampm") and not m.group("min") and not m.group("mon") and not m.group("wd"):
        return None  # 「resets 5」のような数字だけは時刻と断定しない
    tz = _tz(m.group("tz"), now.tzinfo or dt.timezone.utc)
    local_now = now.astimezone(tz)
    hour = _hour(int(m.group("h")), m.group("ampm"))
    minute = int(m.group("min") or 0)
    if hour > 23 or minute > 59:
        return None

    if m.group("mon"):
        month, day = MONTHS[m.group("mon").lower()[:3]], int(m.group("day"))
        try:
            cand = local_now.replace(month=month, day=day, hour=hour, minute=minute, second=0, microsecond=0)
        except ValueError:
            return None
        if cand <= local_now - dt.timedelta(minutes=1):
            cand = cand.replace(year=cand.year + 1)
        return cand

    cand = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if m.group("wd"):
        ahead = (WEEKDAYS[m.group("wd").lower()[:3]] - local_now.weekday()) % 7
        cand += dt.timedelta(days=ahead)
        if cand <= local_now:
            if local_now - cand <= JUST_PASSED:
                return None
            cand += dt.timedelta(days=7)
        return cand
    if cand <= local_now:
        if local_now - cand <= JUST_PASSED:
            return None
        cand += dt.timedelta(days=1)
    return cand


def classify(exit_code: int, error_text: str, is_error: bool | None) -> str:
    """実行結果を ok / limit / transient / error に分ける。

    error_text にはエラーの本文(stderr と CLI が返したエラーメッセージ)だけを渡す。モデルの回答を混ぜると、
    「rate limit を実装する」タスクの失敗が上限と誤判定され、試行回数に数えられないまま待機と再実行を繰り返す。
    """
    if exit_code == 0 and not is_error:
        return "ok"
    if LIMIT_RE.search(error_text):
        return "limit"
    if TRANSIENT_RE.search(error_text):
        return "transient"
    return "error"


@dataclass
class RunResult:
    """1 回の実行の出力を解釈した結果。"""
    is_error: bool | None = None
    session_id: str | None = None
    error_text: str = ""   # classify に渡す。モデルの回答は含めない
    summary: str = ""      # 記録用(最後の回答の末尾)
    cost_usd: float | None = None
    tokens: dict | None = None


# claude -p の JSON で、is_error かつ subtype が success のとき result に入るのは API エラーの本文(上限メッセージなど)。
# それより長いものはモデルの回答とみなし、分類に使わない
API_ERROR_MAX_LEN = 2000


def parse_claude_output(stdout: str, stderr: str) -> RunResult:
    """`claude -p --output-format json` の出力を解釈する。"""
    try:
        data = json.loads(stdout)
        if not isinstance(data, dict):
            raise TypeError
    except (json.JSONDecodeError, TypeError):
        # JSON にならないのは CLI 自体のエラー(起動失敗・認証切れ・上限の平文表示)。モデルの回答は含まれない
        return RunResult(error_text=stdout + "\n" + stderr, summary=stdout)
    subtype = data.get("subtype", "success")
    is_error = bool(data.get("is_error")) or subtype != "success"
    result = str(data.get("result") or "")
    error_text = stderr
    if is_error and subtype == "success" and len(result) <= API_ERROR_MAX_LEN:
        error_text = result + "\n" + stderr
    return RunResult(is_error=is_error, session_id=data.get("session_id"), error_text=error_text,
                     summary=result, cost_usd=data.get("total_cost_usd"))


def parse_codex_output(stdout: str, stderr: str) -> RunResult:
    """`codex exec --json` の JSONL イベント列を解釈する。

    thread.started の thread_id を再開用に残す。turn.failed があるか、error イベントがあって turn.completed が無いときを失敗とし、
    分類にはそのエラーメッセージだけを使う(agent_message の本文は使わない)。途中の再接続などで error が出ても、
    最後に turn.completed が来れば成功とみなす。
    """
    r = RunResult()
    errors: list[str] = []
    failed = completed = parsed = False
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        parsed = True
        typ = ev.get("type")
        if typ == "thread.started" and ev.get("thread_id"):
            r.session_id = str(ev["thread_id"])
        elif typ == "error":
            errors.append(str(ev.get("message", "")))
        elif typ == "turn.failed":
            failed = True
            err = ev.get("error")
            errors.append(str(err.get("message", "")) if isinstance(err, dict) else str(err or ""))
        elif typ == "turn.completed":
            completed = True
            usage = ev.get("usage")
            if isinstance(usage, dict):
                r.tokens = r.tokens or {}
                for k, v in usage.items():
                    if isinstance(v, int):
                        r.tokens[k] = r.tokens.get(k, 0) + v
        elif typ == "item.completed":
            item = ev.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message":
                r.summary = str(item.get("text", ""))
    if not parsed:
        # JSONL にならないのは CLI 自体のエラー。モデルの回答は含まれない
        r.error_text = stdout + "\n" + stderr
        return r
    r.is_error = failed or (bool(errors) and not completed)
    r.error_text = ("\n".join(errors) + "\n" + stderr) if r.is_error else stderr
    return r


# ── キューと状態 ──────────────────────────────────────────────

def valid_session_id(value: object) -> bool:
    return isinstance(value, str) and bool(SESSION_ID_RE.match(value))


@dataclass
class Task:
    id: str
    prompt: str


def parse_queue(text: str) -> list[Task]:
    """`## <id>` 見出しごとに 1 タスク。見出しの下の本文がプロンプト。HTML コメントは除く。

    コードフェンス(``` / ~~~)の中の `## ` は見出しとして扱わない。id は英数字で始まる英数字・`.`・`_`・`-`(64 字まで)だけを
    受け付け、それ以外は ValueError にする。本文の小見出しが別のタスクとして黙って無人実行されるより、止まるほうが安全なため。
    """
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    tasks: list[Task] = []
    cur_id: str | None = None
    buf: list[str] = []
    seen: set[str] = set()

    def flush() -> None:
        if cur_id is None:
            return
        body = "\n".join(buf).strip()
        if body:
            if cur_id in seen:
                raise ValueError(t(f"タスク id が重複しています: {cur_id}", f"duplicate task id: {cur_id}"))
            seen.add(cur_id)
            tasks.append(Task(cur_id, body))

    fence: str | None = None
    for line in text.splitlines():
        fm = re.match(r"^\s{0,3}(```+|~~~+)", line)
        if fm:
            mark = fm.group(1)[0]
            if fence is None:
                fence = mark
            elif fence == mark:
                fence = None
        m = re.match(r"^##\s+(\S.*?)\s*$", line) if fence is None and not fm else None
        if m:
            flush()
            cur_id, buf = m.group(1), []
            if not TASK_ID_RE.match(cur_id):
                raise ValueError(t(
                    f"タスク id として使えない見出しです: `## {cur_id}`(id は英数字で始まる英数字・`.`・`_`・`-`、64 字まで。"
                    "本文の小見出しは `###` 以下にするか、コードフェンスの中に書く)",
                    f"heading cannot be a task id: `## {cur_id}` (letters, digits, `.`, `_`, `-`, starting with a letter or digit, up to 64 chars; "
                    "use `###` or deeper for headings inside a task body, or put them in a code fence)"))
        elif cur_id is not None:
            buf.append(line)
    flush()
    return tasks


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]


@dataclass
class State:
    path: Path
    tasks: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "State":
        """状態を読む。壊れている・形が違うときは ValueError(黙って作り直すと done のタスクをやり直してしまう)。

        state.json はエージェントが書ける場所にあるので、値は信用せずに正規化する。セッション ID は形が合うものだけを残す。
        """
        if not path.exists():
            return cls(path)
        bad = ValueError(t(f"状態ファイルが壊れています: {path}(直すか、最初からやり直すなら削除してください)",
                           f"state file is corrupt: {path} (fix it, or delete it to start over)"))
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            raise bad from None
        if not isinstance(data, dict) or not isinstance(data.get("tasks", {}), dict):
            raise bad
        tasks: dict = {}
        for tid, st in data.get("tasks", {}).items():
            if not isinstance(st, dict) or st.get("status", "pending") not in STATUSES:
                raise bad
            attempts = st.get("attempts", 0)
            sid = st.get("session_id")
            sha = st.get("prompt_sha")
            tasks[str(tid)] = {
                "status": st.get("status", "pending"),
                "attempts": attempts if isinstance(attempts, int) and not isinstance(attempts, bool) and attempts >= 0 else 0,
                "session_id": sid if valid_session_id(sid) else None,
                "prompt_sha": sha if isinstance(sha, str) else None,
            }
        return cls(path, tasks)

    def get(self, tid: str) -> dict:
        return self.tasks.setdefault(tid, {"status": "pending", "attempts": 0, "session_id": None, "prompt_sha": None})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"tasks": self.tasks}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)


# ── ランナー ─────────────────────────────────────────────────

def run_agent(cmd: list[str], timeout: float, env: dict | None = None) -> tuple[int, str, str]:
    """エージェントを実行して (終了コード, stdout, stderr) を返す。

    子を独自のプロセスグループで起動し、タイムアウトや中断(Ctrl-C)のときはグループごと止める。
    直下の子だけを止めると、エージェントが起動したコマンドや MCP サーバが残ったまま次の試行が始まる。
    """
    group = hasattr(os, "killpg")
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, start_new_session=group, env=env)

    def kill() -> None:
        try:
            if group:
                os.killpg(p.pid, signal.SIGKILL)
            else:  # pragma: no cover - Windows
                p.kill()
        except (ProcessLookupError, PermissionError):
            pass

    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill()
        try:
            p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        raise
    except BaseException:
        kill()
        raise
    return p.returncode, out or "", err or ""


class StopRequested(Exception):
    pass


class Runner:
    def __init__(self, args: argparse.Namespace, sleep=time.sleep, clock=None) -> None:
        self.a = args
        self.sleep = sleep
        self.clock = clock or (lambda: dt.datetime.now().astimezone())
        self.dir = Path(args.state_dir)
        self.state = State.load(self.dir / "state.json")
        self.log_path = self.dir / "runs.jsonl"
        self.stop_file = self.dir / "STOP"

    # 記録と通知
    def log(self, event: str, **kw) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        rec = {"ts": self.clock().isoformat(timespec="seconds"), "event": event, **kw}
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def say(self, msg: str, notify: bool = False) -> None:
        print(f"[limit-resume {self.clock().strftime('%m-%d %H:%M')}] {msg}", flush=True)
        if notify and self.a.notify_cmd:
            try:
                subprocess.run(shlex.split(self.a.notify_cmd) + [msg], timeout=30, check=False)
            except Exception as e:  # noqa: BLE001 - 通知の失敗で本体を止めない
                print(t(f"通知に失敗: {e}", f"notify failed: {e}"), file=sys.stderr)

    def check_stop(self) -> None:
        if self.stop_file.exists():
            raise StopRequested()

    # 待機
    def wait_until(self, target: dt.datetime, reason: str) -> None:
        now = self.clock()
        secs = max(0.0, (target - now).total_seconds())
        if secs > self.a.max_wait_hours * 3600:
            raise SystemExit(t(
                f"解除まで {secs / 3600:.1f} 時間あり、--max-wait-hours({self.a.max_wait_hours})を超えるので終了します。同じコマンドで後から再開できます",
                f"reset is {secs / 3600:.1f}h away, beyond --max-wait-hours ({self.a.max_wait_hours}); exiting. Re-run the same command later to resume",
            ))
        self.log("wait", reason=reason, until=target.isoformat(timespec="seconds"), seconds=int(secs))
        self.say(t(f"{reason}: {target.strftime('%m-%d %H:%M')} まで待機します", f"{reason}: waiting until {target.strftime('%m-%d %H:%M')}"), notify=True)
        # 残り時間は毎回壁時計で測り直す。macOS の time.monotonic() はスリープ中に進まないため、
        # それで測るとスリープした分だけ再開が遅れる
        while True:
            self.check_stop()
            left = (target - self.clock()).total_seconds()
            if left <= 0:
                break
            self.sleep(min(60.0, left))
        self.log("resume", reason=reason)

    # 1 回の実行
    def command(self, task: Task, st: dict) -> list[str]:
        # 形の合わないセッション ID(`--` で始まるものなど)は引数に入れず、最初からやり直す
        sid = st.get("session_id") if valid_session_id(st.get("session_id")) else None
        if self.a.agent == "claude":
            exe = os.environ.get("LIMIT_RESUME_CLAUDE_BIN", "claude")
            cmd = [exe, "-p", "--output-format", "json", "--permission-mode", self.a.permission_mode]
            if self.a.max_turns:
                cmd += ["--max-turns", str(self.a.max_turns)]
            if self.a.model:
                cmd += ["--model", self.a.model]
            if sid:
                return cmd + ["--resume", sid, CONTINUE_PROMPT]
            return cmd + [UNATTENDED_HEADER + task.prompt]
        exe = os.environ.get("LIMIT_RESUME_CODEX_BIN", "codex")
        model = ["--model", self.a.model] if self.a.model else []
        if sid:
            # 中断したセッションを続ける
            return [exe, "exec", "resume", "--json", *model, sid, CONTINUE_PROMPT]
        return [exe, "exec", "--json", *model, UNATTENDED_HEADER + task.prompt]

    def run_once(self, task: Task, st: dict) -> tuple[str, str]:
        """1 回実行し、(分類, 解除時刻を読むためのエラー本文)を返す。"""
        cmd = self.command(task, st)
        started = time.monotonic()
        try:
            returncode, stdout, stderr = run_agent(cmd, self.a.task_timeout_min * 60)
        except subprocess.TimeoutExpired:
            self.log("run", task=task.id, outcome="timeout", seconds=int(time.monotonic() - started))
            return "error", t("タスクがタイムアウトしました", "task timed out")
        except FileNotFoundError:
            raise SystemExit(t(f"{cmd[0]} が見つかりません", f"{cmd[0]} not found"))

        parse = parse_claude_output if self.a.agent == "claude" else parse_codex_output
        r = parse(stdout, stderr)
        if valid_session_id(r.session_id):
            st["session_id"] = r.session_id
        kind = classify(returncode, r.error_text, r.is_error)
        tail = (r.error_text if kind != "ok" else r.summary).strip()[-300:]
        self.log("run", task=task.id, outcome=kind, exit_code=returncode, seconds=int(time.monotonic() - started),
                 cost_usd_api_equivalent=r.cost_usd, tokens=r.tokens, tail=tail)
        return kind, r.error_text

    # 全体
    def run(self, tasks: list[Task]) -> int:
        backoff = self.a.backoff_min * 60
        try:
            for task in tasks:
                st = self.state.get(task.id)
                sha = prompt_hash(task.prompt)
                if st.get("prompt_sha") not in (None, sha):
                    # 同じ id で本文が変わった。前回の done / failed / 中断したセッションを引き継ぐと、新しい本文が実行されない
                    self.say(t(f"{task.id}: 本文が前回から変わったので、状態を pending に戻して最初から実行します",
                               f"{task.id}: the task body changed since the last run; resetting it to pending"))
                    st.update(status="pending", attempts=0, session_id=None)
                st["prompt_sha"] = sha
                if st["status"] == "done":
                    continue
                if st["status"] == "failed" and not self.a.retry_failed:
                    continue
                if st["status"] == "failed":
                    st.update(status="pending", attempts=0, session_id=None)
                limit_waits = 0
                while True:
                    self.check_stop()
                    self.say(t(f"開始: {task.id}", f"start: {task.id}"))
                    kind, out = self.run_once(task, st)
                    if kind == "ok":
                        st.update(status="done", session_id=None)
                        self.state.save()
                        backoff = self.a.backoff_min * 60
                        self.say(t(f"完了: {task.id}", f"done: {task.id}"), notify=True)
                        break
                    if kind == "limit":
                        self.state.save()
                        limit_waits += 1
                        if limit_waits > self.a.max_limit_waits:
                            # 上限ではないエラーを上限と読み違えていると、待機と再実行が永久に続く。回数で打ち切る
                            st.update(status="failed", session_id=None)
                            self.state.save()
                            self.say(t(f"失敗: {task.id}(使用上限の待機が {self.a.max_limit_waits} 回続いたので打ち切りました。runs.jsonl の tail を確認してください)",
                                       f"failed: {task.id} (gave up after {self.a.max_limit_waits} consecutive usage-limit waits; check the tail in runs.jsonl)"), notify=True)
                            if self.a.stop_on_failure:
                                return 1
                            break
                        now = self.clock()
                        reset = parse_reset_time(out, now)
                        if reset is not None and reset + dt.timedelta(seconds=self.a.margin_sec) <= now:
                            reset = None  # 解除時刻が過去。信用せずバックオフで待つ(待機なしの連続実行を防ぐ)
                        if reset is None:
                            target = self.clock() + dt.timedelta(seconds=backoff)
                            backoff = min(backoff * 2, self.a.backoff_max_min * 60)
                            self.wait_until(target, t("使用上限(解除時刻不明)", "usage limit (reset time unknown)"))
                        else:
                            self.wait_until(reset + dt.timedelta(seconds=self.a.margin_sec), t("使用上限", "usage limit"))
                        continue  # 上限による中断は試行回数に数えない
                    st["attempts"] += 1
                    if kind == "transient" and st["attempts"] < self.a.max_attempts:
                        self.state.save()
                        self.wait_until(self.clock() + dt.timedelta(minutes=5), t("一時エラー", "transient error"))
                        continue
                    if st["attempts"] < self.a.max_attempts:
                        st["session_id"] = None  # 失敗したセッションは引き継がず最初からやり直す
                        self.state.save()
                        continue
                    st.update(status="failed", session_id=None)
                    self.state.save()
                    self.say(t(f"失敗: {task.id}(試行 {st['attempts']} 回)", f"failed: {task.id} ({st['attempts']} attempts)"), notify=True)
                    if self.a.stop_on_failure:
                        return 1
                    break
        except StopRequested:
            self.state.save()
            self.log("stopped")
            self.say(t(f"STOP ファイルを検知して停止しました({self.stop_file} を消してから再実行で再開)",
                       f"stopped by STOP file (delete {self.stop_file} and re-run to resume)"), notify=True)
            return 3
        except KeyboardInterrupt:
            self.state.save()
            self.log("stopped", reason="interrupt")
            self.say(t("中断しました(同じコマンドで続きから再開できます)", "interrupted (re-run the same command to resume)"))
            return 130
        self.say(t("キューを最後まで処理しました", "queue finished"), notify=True)
        return 0 if not any(self.state.get(x.id)["status"] == "failed" for x in tasks) else 1


# ── 事前チェックと CLI ────────────────────────────────────────

# Claude Code をサブスク以外(API キー・別の認証トークン・Bedrock / Vertex / Foundry・別のエンドポイント)へ向ける環境変数。
# settings の apiKeyHelper は環境変数からは分からないので、skill の準備手順でユーザーに確認する
CLAUDE_METERED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                      "CLAUDE_CODE_USE_FOUNDRY", "ANTHROPIC_BASE_URL")


def preflight(a: argparse.Namespace) -> list[str]:
    """続行できない問題を返す(空なら可)。"""
    problems: list[str] = []
    if a.agent == "claude":
        if a.permission_mode == "bypassPermissions":
            problems.append(t("bypassPermissions は使えません(無人実行で全確認を外すと、ガードレールが deny と hooks だけになります)",
                              "bypassPermissions is refused (unattended runs keep the permission layer)"))
        keys = [k for k in CLAUDE_METERED_ENV if os.environ.get(k)]
        if keys and not a.allow_api_key:
            problems.append(t(f"{' / '.join(keys)} が設定されています。サブスクではなく API・クラウド側の従量課金になり、上限を待つ意味がありません。"
                              "外すか、従量課金で回すと決めたなら --allow-api-key を付けてください",
                              f"{' / '.join(keys)} is set: runs bill the API or a cloud provider instead of the subscription, so waiting for limits is pointless. "
                              "Unset it, or pass --allow-api-key if you mean to pay per use"))
    elif not a.allow_api_key:
        keys = [k for k in ("CODEX_API_KEY", "OPENAI_API_KEY") if os.environ.get(k)]
        if keys:
            problems.append(t(f"{' / '.join(keys)} が設定されています。Codex がこれを使うと、サブスク(ChatGPT)ではなく API の従量課金になり、上限を待つ意味がありません。"
                              "外すか、従量課金で回すと決めたなら --allow-api-key を付けてください",
                              f"{' / '.join(keys)} is set: if Codex uses it, runs bill the API instead of the ChatGPT subscription. "
                              "Unset it, or pass --allow-api-key if you mean to pay per use"))
        if codex_login_method() == "apikey":
            problems.append(t("Codex が API キーでログインしています(`codex login status`)。サブスクの上限ではなく従量課金で動きます。"
                              "`codex logout` のあと `codex login` で ChatGPT にサインインするか、--allow-api-key を付けてください",
                              "Codex is logged in with an API key (`codex login status`), so runs are billed per use. "
                              "Run `codex logout` then `codex login` with ChatGPT, or pass --allow-api-key"))
    return problems


def codex_login_method() -> str | None:
    """`codex login status` からログイン方法を返す("apikey" / "chatgpt" / 不明なら None)。モデルは呼ばない。"""
    exe = os.environ.get("LIMIT_RESUME_CODEX_BIN", "codex")
    try:
        p = subprocess.run([exe, "login", "status"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = ((p.stdout or "") + (p.stderr or "")).lower()
    if "api key" in out:
        return "apikey"
    if "chatgpt" in out:
        return "chatgpt"
    return None


def model_name(value: str) -> str:
    """--model の値。`--model=--some-flag` の形で CLI のオプションを紛れ込ませない。"""
    if not MODEL_RE.match(value):
        raise argparse.ArgumentTypeError(t(f"モデル名として使えない値です: {value}", f"not a valid model name: {value}"))
    return value


def acquire_lock(state_dir: Path):
    """同じ状態ディレクトリでの二重起動を防ぐ。取れなければ None。戻り値は終了まで保持する。"""
    state_dir.mkdir(parents=True, exist_ok=True)
    f = (state_dir / "lock").open("w")
    if fcntl is None:  # pragma: no cover - Windows
        return f
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=t("使用上限の解除を待ってキューを無人で回す", "Run a task queue unattended, waiting out usage limits"))
    ap.add_argument("--queue", required=True, help=t("タスクキュー(`## <id>` 見出しごとに 1 タスク)", "task queue (one task per `## <id>` heading)"))
    ap.add_argument("--agent", choices=["claude", "codex"], default="claude")
    ap.add_argument("--state-dir", default="testreport/limit-resume")
    ap.add_argument("--permission-mode", default="dontAsk", choices=["dontAsk", "acceptEdits", "default", "plan", "auto", "bypassPermissions"],
                    help=t("Claude Code の権限モード(既定 dontAsk: allow にない操作は拒否)", "Claude Code permission mode (default dontAsk)"))
    ap.add_argument("--model", type=model_name)
    ap.add_argument("--max-turns", type=int)
    ap.add_argument("--margin-sec", type=int, default=120, help=t("解除時刻に足す余裕(秒)", "seconds added after the reset time"))
    ap.add_argument("--max-wait-hours", type=float, default=170, help=t("これより長い待機は行わず終了する", "exit instead of waiting longer than this"))
    ap.add_argument("--backoff-min", type=float, default=15, help=t("解除時刻が読めないときの初回待機(分)", "first wait when the reset time is unknown (minutes)"))
    ap.add_argument("--backoff-max-min", type=float, default=120)
    ap.add_argument("--max-attempts", type=int, default=2, help=t("上限以外の失敗で再試行する回数の上限", "attempts per task for non-limit failures"))
    ap.add_argument("--task-timeout-min", type=float, default=120)
    ap.add_argument("--max-limit-waits", type=int, default=120,
                    help=t("1 タスクで使用上限の待機がこの回数続いたら failed にする(上限の読み違いによる無限ループを防ぐ)",
                           "mark a task failed after this many consecutive usage-limit waits (guards against a misread error looping forever)"))
    ap.add_argument("--notify-cmd", help=t("通知コマンド。最後の引数にメッセージを渡す", "notification command; the message is passed as the last argument"))
    ap.add_argument("--stop-on-failure", action="store_true")
    ap.add_argument("--retry-failed", action="store_true", help=t("failed のタスクも再実行する", "re-run tasks marked failed"))
    ap.add_argument("--allow-api-key", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help=t("実行せず、処理対象と組み立てるコマンドを表示する", "show what would run"))
    ap.add_argument("--status", action="store_true", help=t("状態の集計を表示して終了する", "print a status summary and exit"))
    return ap


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    qpath = Path(a.queue)
    if not qpath.is_file():
        print(t(f"キューが見つかりません: {qpath}", f"queue not found: {qpath}"), file=sys.stderr)
        return 2
    try:
        tasks = parse_queue(qpath.read_text(encoding="utf-8"))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    if not tasks:
        print(t("キューにタスクがありません(`## <id>` 見出しの下に本文を書く)", "no tasks in the queue"), file=sys.stderr)
        return 2

    try:
        runner = Runner(a)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    if a.status or a.dry_run:
        counts: dict[str, int] = {}
        for task in tasks:
            st = runner.state.get(task.id)
            counts[st["status"]] = counts.get(st["status"], 0) + 1
            line = f"  {st['status']:<8} {task.id}"
            if a.dry_run and st["status"] != "done":
                line += "  $ " + " ".join(shlex.quote(c) for c in runner.command(task, st))[:160]
            print(line)
        print(" / ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        if a.dry_run:
            problems = preflight(a)
            for p in problems:
                print("NG: " + p)
            if problems:
                return 2
        return 0

    problems = preflight(a)
    if problems:
        for p in problems:
            print("ERROR: " + p, file=sys.stderr)
        return 2
    if runner.stop_file.exists():
        print(t(f"{runner.stop_file} があります。消してから実行してください", f"{runner.stop_file} exists; delete it first"), file=sys.stderr)
        return 2
    lock = acquire_lock(runner.dir)
    if lock is None:
        print(t(f"{runner.dir} を使うランナーがすでに動いています(二重に起動すると同じタスクを並行して実行します)",
                f"another runner is already using {runner.dir} (a second one would run the same tasks in parallel)"), file=sys.stderr)
        return 2
    try:
        runner.log("start", queue=str(qpath), agent=a.agent, tasks=len(tasks))
        return runner.run(tasks)
    finally:
        lock.close()


if __name__ == "__main__":
    sys.exit(main())
