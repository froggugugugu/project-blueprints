#!/usr/bin/env python3
"""codex_delegate.py — Claude Code の作業を Codex CLI に委譲するモードの切り替えと呼び出し口。

OpenAI 公式プラグイン codex-plugin-cc(`codex@openai-codex`)の companion スクリプトを、決まった場所から呼ぶ。
プラグインの `/codex:review` などは `disable-model-invocation` で、利用者が打たないと動かない。利用者がこのモードを
on にしている間だけ、Claude がここを通して同じ処理を起こせるようにする。ジョブの記録はプラグインと共有するので、
`/codex:status` `/codex:result` `/codex:cancel` でも同じものが見える。

使い方(プロジェクトのルートで実行する。D = .agents/skills/codex-delegate/scripts/codex_delegate.py):
  python3 D on [--level full|review]   # モードを on にする(既定 full)
  python3 D off                        # off にする
  python3 D status                     # モード・準備状況・直近 7 日の委譲件数
  python3 D run review [--base main]
  python3 D run adversarial-review [--base main] [観点]
  python3 D run task [--write] [--resume] [--model M] [--effort E] "<依頼>"   # /codex:rescue に相当
  python3 D recover [--force]          # 途中で止まった書込みタスクを確認して片付ける
  python3 D run transfer | jobs | result [id] | cancel [id]

ユーザー環境に入れたとき(setup.sh --user。D = ~/.claude/skills/codex-delegate/scripts/codex_delegate.py)は、作業中の
git リポジトリを対象にし、モードの記録も ~/.claude/codex-delegate/ に置く。on / off はリポジトリごと。

標準ライブラリだけで動く(Python 3.9 以上)。日英ミラーで同一のファイル。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

PLUGIN = "codex@openai-codex"
PROJECT_SELF = ".agents/skills/codex-delegate/scripts/codex_delegate.py"
LEVELS = ("full", "review")
EXIT_REFUSED = 2      # モードが off、または段階の外
EXIT_PROTECTED = 3    # Codex が保護対象を変えた

# 書込みタスクの前後で比べるもの。プラグインは sandbox を明示して Codex を起動するため、権限プロファイル
# (.codex/config.toml)が外れ、.claude/settings.json などへの書込が止まらない(codex-cli 0.180.0 で実測)
PROTECTED = (
    ".agents", ".codex", ".claude", "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "AGENTS.override.md", "REVIEW.md", "constitution.md",
    "project-config.md", ".mcp.json", "input/requirements",
)
# このうち、どの階層に置いてもエージェントが読むもの。macOS の既定では claude.md も CLAUDE.md として開けるので、小文字で比べる
NESTED = {".agents", ".codex", ".claude", "claude.md", "claude.local.md", "agents.md", "agents.override.md", ".mcp.json"}
# 比べないのはこの 2 か所だけ(.claude を置いたディレクトリからの完全なパス)。名前だけで除くと .agents/hooks/node_modules/ などに置かれたものを見落とす
SKIP_PATHS = {".claude/worktrees", ".claude/agent-memory-local"}
# --prompt-file で読んでよい場所と、その中でも送らない名前(.claude/settings.json の Read() deny と同じ対象)
PROMPT_DIRS = ("testreport/codex-delegate", "output")
SECRET_NAME = re.compile(
    r"^(\.env(\..*)?|\.npmrc|credentials\.json|service-account\.json|id_(rsa|ed25519|ecdsa|dsa)|.*\.(pem|key|p12|pfx|jks|keystore)|secrets)$", re.I)
# verify-gate.sh の NON_SOURCE_RE と同じ対象(検証を求めないファイル)
NON_SOURCE = re.compile(
    r"(^|/)(output|docs|input|testreport|\.claude|\.agents|\.codex|\.github|node_modules|dist|build|coverage)(/|$)"
    r"|\.(md|txt|json|ya?ml|toml|lock|csv|svg|png|jpg)$"
)


def claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def shell_path(path: Path) -> str:
    """シェルに貼れる形。既定の ~/.claude なら ~ で書く(SKILL.md の allowed-tools と同じ文字列にする)。"""
    try:
        rel = path.relative_to(Path.home() / ".claude").as_posix()
        return "~/.claude/" + shlex.quote(rel)
    except ValueError:
        return shlex.quote(str(path))


SKILL_DIR = Path(__file__).resolve().parents[1]
# ユーザー環境(~/.claude/skills/)に入れたものか。プロジェクトに入れたものは .agents/skills/ にある
USER = SKILL_DIR == (claude_home() / "skills" / "codex-delegate").resolve()
SELF = shell_path(claude_home() / "skills" / "codex-delegate" / "scripts" / "codex_delegate.py") if USER else PROJECT_SELF


def git_top(path: Path) -> Path | None:
    try:
        r = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(r.stdout.rstrip("\n")).resolve() if r.returncode == 0 and r.stdout.strip() else None


def project_dir() -> Path:
    if USER:
        # フックと Bash で同じ答えになるよう、環境変数ではなく今いるディレクトリから決める
        cwd = Path.cwd().resolve()
        return git_top(cwd) or cwd
    env = os.environ.get("BLUEPRINT_PROJECT_DIR") or os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env).resolve()
    # <root>/.agents/skills/codex-delegate/scripts/codex_delegate.py
    return Path(__file__).resolve().parents[4]


ROOT = project_dir()
ROOT_KEY = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
PROJECT_STATE = ROOT / "testreport" / "codex-delegate"
# ユーザー環境ではリポジトリの中を状態として読まない(clone したものに on の記録が入っていても on にならない)
STATE = claude_home() / "codex-delegate" / ROOT_KEY if USER else PROJECT_STATE
STATE_FILE = STATE / "state.json"
RUNS = STATE / "runs.jsonl"


def is_ja() -> bool:
    manifest = SKILL_DIR / "blueprint-manifest.txt" if USER else ROOT / ".agents" / "blueprint-manifest.txt"
    if manifest.is_file():
        m = re.search(r"^# mirror: (\w+)", manifest.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            return m.group(1) == "ja"
    return "project-blueprint-en" not in Path(__file__).resolve().parts


JA = is_ja()


def t(ja: str, en: str) -> str:
    return ja if JA else en


# ── モードの状態 ─────────────────────────────────────────────
def level() -> str | None:
    """on なら段階、off なら None。読めない状態ファイルは off とみなす。"""
    try:
        value = json.loads(STATE_FILE.read_text(encoding="utf-8")).get("level")
    except (OSError, ValueError, AttributeError):
        return None
    return value if value in LEVELS else None


def rules(lv: str) -> str:
    d = f"python3 {SELF} run"
    lines = [
        t(f"[codex-delegate] Codex 委譲モード: on(段階 {lv})。利用者は Codex(OpenAI の契約)に作業を回して、Claude の使用量を抑えたい。",
          f"[codex-delegate] Codex delegation mode: on (level {lv}). The user wants work routed to Codex (their OpenAI plan) to save Claude usage."),
        t("下に当たる作業は、利用者に聞かずに Codex へ回す(プロジェクトのルートで実行する):",
          "Route the following to Codex without asking first (run from the project root):"),
        t(f"- 実装後のレビュー: `{d} review`(ブランチ全体は `--base main`)。Claude 側の `/code-review` と重ねて回さない",
          f"- Review after implementing: `{d} review` (`--base main` for the whole branch). Do not also run Claude's `/code-review`"),
        t(f"- 設計判断・認証・データ移行など、前提を疑うべき変更: `{d} adversarial-review \"<観点>\"`",
          f"- Changes whose assumptions need challenging (design decisions, auth, data migration): `{d} adversarial-review \"<focus>\"`"),
        t(f"- 広い範囲を読む調査・原因究明: `{d} task \"<依頼>\"`(読取専用)",
          f"- Investigation and root-cause analysis that reads widely: `{d} task \"<request>\"` (read-only)"),
    ]
    if lv == "full":
        lines += [
            t(f"- 仕様と完了条件が決まっている実装・修正・テスト追加: `{d} task --write \"<依頼>\"`",
              f"- Implementation, fixes and tests whose spec and done criteria are settled: `{d} task --write \"<request>\"`"),
            t("  依頼文には目的・対象ファイル・完了条件・検証コマンドを書く(Codex はこの会話を知らない)。長い依頼は `--prompt-file -` で標準入力から渡す。"
              "書込みタスクは 1 本ずつ。走っている間は作業ツリーを編集しない",
              "  State the goal, target files, done criteria and verification command (Codex has not seen this conversation). Pass long requests on standard input with `--prompt-file -`. "
              "One write task at a time; do not edit the working tree while it runs"),
        ]
    else:
        lines.append(t("- 実装と修正は Claude が行う(段階 review では `--write` を使えない)",
                       "- Claude does the implementation and fixes (`--write` is refused at level review)"))
    lines += [
        t("Claude が受け持つ: 要件・設計の決定、品質ゲートの判定、数回のツール呼び出しで済む作業、秘密情報に触れる作業、commit / push。",
          "Claude keeps: requirement and design decisions, quality-gate verdicts, work that takes only a few tool calls, anything touching secrets, commit / push."),
        t("数分かかるので Bash の `run_in_background: true` で起動する。結果は出典を Codex と書いて伝え、指摘は採否を自分で判断する。"
          "Codex が書いた差分は自分で読み、検証コマンドを自分で実行してから完了にする。",
          "Runs take minutes, so start them with Bash `run_in_background: true`. Attribute results to Codex and judge each finding yourself. "
          "Read any diff Codex wrote and run the verification command yourself before calling it done."),
        t("Codex が失敗したら(使用上限・未ログインなど)、その旨を伝えて Claude で続ける。`/codex-delegate off` で解除。",
          "If Codex fails (usage limit, not logged in), say so and continue with Claude. `/codex-delegate off` turns this off."),
    ]
    return "\n".join(lines)


# ── プラグインの場所と準備状況 ───────────────────────────────
def pending_file() -> Path:
    """書込みタスクの開始前の状態。Codex が書き換えられないよう、作業ツリーの外(~/.claude/codex-delegate/)に置く。"""
    return claude_home() / "codex-delegate" / (ROOT_KEY + ".json")


def find_companion() -> Path | None:
    """installed_plugins.json の記録から companion を探す(版ごとにパスが変わるため固定しない)。"""
    try:
        data = json.loads((claude_home() / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
        entries = data["plugins"][PLUGIN]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(entries, list):
        return None
    for e in entries:
        if not isinstance(e, dict) or not e.get("installPath"):
            continue
        # project / local スコープの導入は、そのプロジェクトのものだけを使う
        if e.get("projectPath") and Path(e["projectPath"]).resolve() != ROOT:
            continue
        script = Path(e["installPath"]) / "scripts" / "codex-companion.mjs"
        if script.is_file():
            return script
    return None


def readiness() -> list[str]:
    """足りないものと直し方。空なら準備完了。"""
    problems = []
    if USER:
        home = claude_home().resolve()
        if git_top(ROOT) is None:
            problems.append(t("git リポジトリの中ではありません: ", "Not inside a git repository: ") + str(ROOT))
        elif ROOT == home or ROOT in home.parents or home in ROOT.parents:
            problems.append(t("Claude Code の設定(~/.claude)を含むリポジトリでは使えません: ",
                              "Not available in a repository that contains the Claude Code settings (~/.claude): ") + str(ROOT))
    if not shutil.which("node"):
        problems.append(t("node がありません(18.18 以上を入れる)", "node is missing (install 18.18 or later)"))
    if find_companion() is None:
        problems.append(t("プラグイン codex-plugin-cc がありません。Claude Code で次を実行: ",
                          "The codex-plugin-cc plugin is missing. In Claude Code run: ")
                        + "/plugin marketplace add openai/codex-plugin-cc → /plugin install codex@openai-codex → /reload-plugins")
    if not shutil.which("codex"):
        problems.append(t("codex がありません: npm install -g @openai/codex", "codex is missing: npm install -g @openai/codex"))
    else:
        try:
            r = subprocess.run(["codex", "login", "status"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
            out = (r.stdout + r.stderr).strip()
            if r.returncode != 0:
                problems.append(t("Codex に未ログインです: ! codex login", "Codex is not logged in: ! codex login"))
            elif "api key" in out.lower():
                problems.append(t("Codex が API キーでログインしています。契約の枠ではなく従量課金になります: ! codex login で ChatGPT に切り替える",
                                  "Codex is logged in with an API key, which bills per use instead of your plan: switch to ChatGPT with ! codex login"))
        except (OSError, subprocess.TimeoutExpired):
            problems.append(t("codex login status を実行できません", "could not run codex login status"))
    return problems


# ── ファイルの比較 ───────────────────────────────────────────
def digest(path: Path) -> str:
    try:
        if path.is_symlink():
            return "link:" + os.readlink(path)
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "unreadable"


def protected_tops() -> list[Path]:
    """比べる対象。ルート直下の PROTECTED と、下の階層にあるエージェントの設定(モノレポの packages/a/.claude など)。"""
    tops = [ROOT / rel for rel in PROTECTED]
    for base, dirs, files in os.walk(ROOT):
        here = Path(base)
        if here != ROOT:
            tops += [here / n for n in dirs + files if n.lower() in NESTED]
        # 見つけた設定の中は protected_snapshot が見る。node_modules の中も名前だけは探す(Claude はそこの CLAUDE.md も読む)
        dirs[:] = [d for d in dirs if d.lower() not in NESTED and d != ".git"]
    return tops


def protected_snapshot() -> dict[str, str]:
    snap: dict[str, str] = {}
    for top in protected_tops():
        if top.is_file() or top.is_symlink():
            snap[top.relative_to(ROOT).as_posix()] = digest(top)
        elif top.is_dir():
            for base, dirs, files in os.walk(top):
                # ディレクトリへのリンク(.claude/skills/<名前>)は中へ入らず、リンク先だけを比べる
                links = [d for d in dirs if (Path(base) / d).is_symlink()]
                dirs[:] = [d for d in dirs if d not in links
                           and f"{top.name}/{(Path(base) / d).relative_to(top).as_posix()}" not in SKIP_PATHS]
                for name in files + links:
                    p = Path(base) / name
                    snap[p.relative_to(ROOT).as_posix()] = digest(p)
    return snap


def worktree_snapshot() -> dict[str, str]:
    """コミットと違うファイル(未追跡を含む)の内容。git リポジトリでなければ空。"""
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "-z", "--no-renames", "-uall", "--", "."],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if r.returncode != 0 or top.returncode != 0:
        return {}
    base = Path(top.stdout.strip())
    snap = {}
    for item in r.stdout.decode("utf-8", "surrogateescape").split("\0"):
        if len(item) > 3:
            path = base / item[3:]
            snap[os.path.relpath(path, ROOT)] = digest(path) if path.exists() or path.is_symlink() else "deleted"
    return snap


def changed(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def show(names: list[str]) -> None:
    """ファイル名は Codex が決められるので、改行などで指示を紛れ込ませないよう引用符つきで出す。"""
    for n in names[:50]:
        print("  " + json.dumps(n[:200], ensure_ascii=not n.isprintable()))
    if len(names) > 50:
        print(t(f"  ほか {len(names) - 50} 件", f"  and {len(names) - 50} more"))


def print_touched(touched: list[str]) -> None:
    print("\n" + t("[codex-delegate] 警告: 委譲中に保護対象が変わりました。自動では戻していません。内容を利用者に示し、判断を仰ぐこと:",
                   "[codex-delegate] WARNING: protected files changed during the run. Nothing was reverted. Show the user and let them decide:"))
    show(touched)


def processes() -> dict[int, tuple[int, str, str]]:
    """pid → (親 pid, 開始時刻, コマンド)。取得できなければ空。"""
    try:
        r = subprocess.run(["ps", "-axo", "pid=,ppid=,lstart=,command="], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           errors="replace", timeout=10, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return {}
    table = {}
    for line in r.stdout.splitlines():
        a = line.split(None, 7)   # lstart は「Mon Dec 28 19:37:48 2026」の 5 語
        if len(a) == 8 and a[0].isdigit() and a[1].isdigit():
            table[int(a[0])] = (int(a[1]), " ".join(a[2:7]), a[7])
    return table


def started_at(pid: object) -> str:
    """プロセスの開始時刻。無ければ空。pid が使い回されても別物と分かるように、pid と組で比べる。"""
    return processes().get(pid, (0, "", ""))[1] if isinstance(pid, int) else ""


def broker_pid() -> int:
    """このリポジトリ用の broker(プラグインの常駐プロセス)の pid。無ければ 0。置き場所はプラグインの state.mjs と同じ計算。"""
    data = companion_env().get("CLAUDE_PLUGIN_DATA")
    if not data:
        return 0
    try:
        top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=20)
        root = os.path.realpath(top.stdout.strip() if top.returncode == 0 else ROOT)
        key = hashlib.sha256(root.encode()).hexdigest()[:16]
        for p in (Path(data) / "state").glob(f"*-{key}/broker.json"):
            pid = json.loads(p.read_text(encoding="utf-8")).get("pid")
            return pid if isinstance(pid, int) else 0
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        pass
    return 0


def is_app_server(cmd: str) -> bool:
    """`codex app-server`(node 経由も含む)だけに一致する。文字列を含むだけのコマンドを見逃さないよう、並びまで見る。"""
    a = cmd.split()
    return len(a) in (2, 3) and a[-1] == "app-server" and os.path.basename(a[-2]) in ("codex", "codex.js") \
        and (len(a) == 2 or os.path.basename(a[0]) == "node")


def codex_children(roots: list[int]) -> dict[int, str]:
    """roots の子孫のうち、Codex が起動したコマンド(pid → 開始時刻)。app-server 自体は含めない。"""
    table = processes()
    found: dict[int, str] = {}
    todo = [r for r in roots if r]
    infra = set(todo)   # app-server とみなすのは、broker / companion から直に続くものだけ
    while todo:
        parent = todo.pop()
        for pid, (ppid, start, cmd) in table.items():
            if ppid == parent and pid not in found:
                todo.append(pid)
                if parent in infra and is_app_server(cmd):
                    infra.add(pid)
                    found[pid] = ""
                else:
                    found[pid] = start
    return {p: st for p, st in found.items() if st}


def save_pending(data: dict, create: bool = False) -> None:
    path = pending_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if create:   # 同時に 2 本始まっても、片方だけが作れる
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(data, f)
        return
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def leftover() -> tuple[str, dict, list[str]]:
    """終わっていない書込みタスク。(none / running / interrupted / broken, 記録, 変わっている保護対象)。"""
    path = pending_file()
    if not path.exists():
        return "none", {}, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        before = data["protected"]
        if not isinstance(before, dict):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        return "broken", {}, []
    alive = bool(data.get("start")) and started_at(data.get("pid")) == data["start"]
    return ("running" if alive else "interrupted"), data, changed(before, protected_snapshot())


def report_leftover() -> str:
    state, _, touched = leftover()
    if state == "running":
        print(t("[codex-delegate] 書込みタスクが走っています。", "[codex-delegate] A write task is running."))
    elif state == "interrupted":
        print(t("[codex-delegate] 前の書込みタスクが途中で止まっています。確認して片付ける: ",
                "[codex-delegate] The previous write task was interrupted. Check and clear it with: ") + f"python3 {SELF} recover")
    elif state == "broken":
        print(t("[codex-delegate] 開始前の記録が壊れていて、保護対象を比べられません。git diff で確かめ、利用者が片付ける: ",
                "[codex-delegate] The baseline is unreadable, so protected files cannot be compared. Check with git diff; the user clears it with: ")
              + f"python3 {SELF} recover --force")
    if touched:
        print_touched(touched)
    return state


def stop_codex(companion: Path, data: dict) -> bool:
    """書込みタスクの Codex を止める。何も残っていないと確かめられたときだけ True。

    Codex 本体は broker の中で動くので、companion を止めても編集は続く。プラグインの cancel で本体の応答は止まるが、
    本体が起動したシェルコマンドは残って書込を続ける(codex-cli 0.180.0 で実測)。そのため、cancel のあとに
    このタスクの間に増えた子孫プロセスも止める。broker は一度に 1 つの作業しか受けないので、ほかの作業のものは混ざらない。
    """
    pid = data.get("companion")
    if not isinstance(pid, int) or data.get("unconfirmed"):
        return False
    env = {**companion_env(), "CODEX_COMPANION_SESSION_ID": str(data.get("session") or "")}

    def ask(*args: str) -> dict:
        r = subprocess.run(["node", str(companion), *args, "--json"], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise ValueError(r.stderr[-300:])
        return json.loads(r.stdout)

    try:
        known = {(int(p), st) for p, st in data["known"]}
        alive = started_at(pid) == data.get("companion_start") != ""
        jobs = [j for j in ask("status")["running"] if j.get("pid") == pid]
        # 走っているジョブが無くても、/codex:cancel のあとや異常終了ではコマンドが残りうるので、子孫は必ず調べる。
        # 辿る起点(companion か broker)がどちらも無ければ、残っていないとは言えない
        roots = [pid if alive else 0, broker_pid()]
        traceable = alive or (not jobs and bool(started_at(roots[1])))
        left = {(p, st) for p, st in codex_children(roots).items()} - known
        if not all(ask("cancel", str(j["id"])).get("turnInterrupted") is True for j in jobs):
            return False
        for sig in (signal.SIGTERM, signal.SIGKILL, signal.SIGKILL):
            left |= {(p, st) for p, st in codex_children([broker_pid()]).items()} - known
            table = processes()
            if not table:
                return False
            left = {(p, st) for p, st in left if table.get(p, (0, "", ""))[1] == st}
            if not left:
                return traceable
            for p, _ in left:
                try:
                    os.kill(p, sig)
                except OSError:
                    pass
            time.sleep(1)
        table = processes()
        return traceable and bool(table) and not any(table.get(p, (0, "", ""))[1] == st for p, st in left)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired):
        return False


class Interrupted(Exception):
    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


def kill_group(proc: subprocess.Popen) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            continue


def call_write(companion: Path, cmd: list[str], data: dict) -> tuple[int, bool]:
    """書込みタスクを呼ぶ。(終了コード, Codex が止まっていると確かめられたか)。

    止められても比較まで進めるようにシグナルを受け止める。後始末の間は二度目のシグナルを無視する。
    """
    signals = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
    proc = None
    ready = False
    early: list[int] = []

    def on_signal(signum, _frame):
        # 起動の途中で抜けると pid を記録できないまま Codex が残る。記録し終えるまで待ってから中断する
        if ready:
            raise Interrupted(signum)
        early.append(signum)

    old = {s: signal.signal(s, on_signal) for s in signals}
    try:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=companion_env(), stdin=subprocess.DEVNULL, start_new_session=True)
        data.update(companion=proc.pid, companion_start=started_at(proc.pid))
        save_pending(data)
        ready = True
        if early:
            raise Interrupted(early[0])
        code, stopped = proc.wait(), True
        if code < 0:   # /codex:cancel などで companion が外から止められた。起動済みのコマンドは残りうる
            stopped = stop_codex(companion, data)
        elif code:     # 失敗で終わった。Codex の応答は終わっているので、残ったコマンドの後始末だけをする
            stop_codex(companion, data)
        return code, stopped
    except Interrupted as e:
        for s in signals:
            signal.signal(s, signal.SIG_IGN)
        stopped = proc is None or stop_codex(companion, data)
        if proc is not None:
            kill_group(proc)
        return 128 + e.signum, stopped
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def prompt_from_file(name: str) -> str | None:
    """依頼文のファイル。中身は OpenAI に送られるので、決まった場所の、秘密情報でない名前だけを読む(リンクは辿った先で判定)。"""
    path = Path(name).resolve()
    for d in PROMPT_DIRS:
        base = ROOT / d
        # 許可した場所そのものがリンクなら、外を読ませる抜け道になるので使わない
        if base.resolve() == base and base in path.parents and not any(SECRET_NAME.match(x) for x in path.relative_to(ROOT).parts):
            return path.read_text(encoding="utf-8").strip()
    return None


def mark_edit() -> None:
    """Codex の編集を verify-gate.sh に伝える(フックは Claude の Edit / Write しか見ていない)。"""
    if USER and not (ROOT / ".agents" / "hooks" / "verify-gate.sh").is_file():
        return   # 読み手のフックが無いリポジトリにはファイルを作らない
    sid = os.environ.get("CODEX_COMPANION_SESSION_ID", "")[:16]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", sid):
        return
    try:
        d = ROOT / "testreport" / ".verify"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{sid}.edit").write_text(f"{int(time.time())}\n", encoding="utf-8")
    except OSError:
        pass


# ── Codex の呼び出し ─────────────────────────────────────────
def task_prompt(text: str, write: bool) -> str:
    head = [
        t("Claude Code から委譲された作業です。AGENTS.md があれば、その規則に従ってください。",
          "This work is delegated from Claude Code. Follow the rules in AGENTS.md if there is one."),
        t("- .env・秘密鍵・認証情報のファイルは読まない", "- Do not read .env, private keys or credential files"),
    ]
    if write:
        head += [
            t("- 変更しない(下の階層にある同じ名前のものも): ", "- Do not change (including the same names in subdirectories): ") + ", ".join(PROTECTED),
            t("- git commit / push はしない。依頼の範囲だけを変更する", "- Do not git commit or push. Change only what the request covers"),
            t("- 最後に、変更したファイル・実行した検証コマンドと結果・残った問題を書く",
              "- End with the files changed, the verification commands run with their results, and open problems"),
        ]
    else:
        head.append(t("- ファイルは変更しない。根拠をファイル名と行番号で示す", "- Do not change files. Cite file names and line numbers as evidence"))
    return "\n".join(head) + "\n\n" + text


def companion_env() -> dict[str, str]:
    env = dict(os.environ)
    # ほかのプラグインが CLAUDE_PLUGIN_DATA を上書きしていても、/codex:status と同じ場所に記録させる
    data = claude_home() / "plugins" / "data" / re.sub(r"[^A-Za-z0-9_-]", "-", PLUGIN)
    if data.is_dir():
        env["CLAUDE_PLUGIN_DATA"] = str(data)
    return env


def log_run(kind: str, write: bool, seconds: float, code: int) -> None:
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        with RUNS.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "kind": kind,
                                "write": write, "seconds": round(seconds), "exit": code}) + "\n")
    except OSError:
        pass


def cmd_run(a: argparse.Namespace) -> int:
    # 確認と中止は off でもできるようにする(off にしたあと、走っているジョブを止められなくなるため)
    lv = level()
    if lv is None and a.kind not in ("jobs", "result", "cancel"):
        print(t("Codex 委譲モードは off です。利用者が /codex-delegate on で有効にします。",
                "Codex delegation mode is off. The user turns it on with /codex-delegate on."), file=sys.stderr)
        return EXIT_REFUSED
    write = bool(getattr(a, "write", False))
    if write and lv != "full":
        print(t("段階 review では書込みタスクを委譲できません(/codex-delegate on full で広げる)。",
                "Write tasks are refused at level review (widen with /codex-delegate on full)."), file=sys.stderr)
        return EXIT_REFUSED
    companion = find_companion()
    if companion is None or not shutil.which("node"):
        for p in readiness():
            print("NG: " + p, file=sys.stderr)
        return 1

    args: list[str]
    if a.kind in ("review", "adversarial-review"):
        # `--wait` は companion では何もしない印。引数が 1 個だけだと companion が空白で分割するので、必ず 2 個以上にする
        args = [a.kind, "--wait"]
        for flag in ("base", "scope", "model"):
            if getattr(a, flag):
                args += [f"--{flag}", getattr(a, flag)]
        focus = " ".join(getattr(a, "focus", []) or [])
        if focus:
            args += ["--", focus]
    elif a.kind == "task":
        text = " ".join(a.prompt).strip()
        if a.prompt_file:
            try:
                loaded = sys.stdin.read().strip() if a.prompt_file == "-" else prompt_from_file(a.prompt_file)
            except (OSError, UnicodeDecodeError) as e:
                print(f"--prompt-file: {e}", file=sys.stderr)
                return 1
            if loaded is None:
                print(t("--prompt-file に使えるのは標準入力(-)か、次の配下のファイルだけです(秘密情報の名前は不可): ",
                        "--prompt-file accepts only standard input (-) or files under these directories (and no secret file names): ")
                      + ", ".join(PROMPT_DIRS), file=sys.stderr)
                return EXIT_REFUSED
            text = loaded
        if not text:
            print(t("依頼文がありません", "The request is empty"), file=sys.stderr)
            return 1
        args = ["task", "--resume-last" if a.resume else "--fresh"]
        if write:
            args.append("--write")
        for flag in ("model", "effort"):
            if getattr(a, flag):
                args += [f"--{flag}", getattr(a, flag)]
        args += ["--", task_prompt(text, write)]
    else:
        args = ["status" if a.kind == "jobs" else a.kind]
        if getattr(a, "id", None):
            args.append(a.id)

    if write and leftover()[0] != "none":
        # 記録を消すのは、正常に終わったときと recover だけ
        return EXIT_REFUSED if report_leftover() == "running" else EXIT_PROTECTED
    before_protected = protected_snapshot() if write else {}
    before_tree = worktree_snapshot() if write else {}
    pending = {"pid": os.getpid(), "start": started_at(os.getpid()), "protected": before_protected,
               "session": os.environ.get("CODEX_COMPANION_SESSION_ID", ""),
               "known": sorted(codex_children([broker_pid()]).items()) if write else []}
    if write:
        try:
            save_pending(pending, create=True)
        except OSError as e:
            print(t("開始前の状態を記録できないため、起動しませんでした: ", "Not started, because the baseline could not be saved: ") + str(e),
                  file=sys.stderr)
            return 1
    started = time.time()
    cmd = ["node", str(companion), *args]
    if write:
        code, stopped = call_write(companion, cmd, pending)
    else:
        code, stopped = subprocess.call(cmd, cwd=ROOT, env=companion_env(), stdin=subprocess.DEVNULL), True
    if a.kind in ("review", "adversarial-review", "task", "transfer"):
        log_run(a.kind, write, time.time() - started, code)
    if not write:
        return code

    sys.stdout.flush()
    files = changed(before_tree, worktree_snapshot())
    if files:
        print("\n" + t("[codex-delegate] この間に変わったファイル:", "[codex-delegate] Files changed during the run:"))
        show(files)
        if any(not NON_SOURCE.search(f) for f in files):
            mark_edit()
        print(t("差分を読み、検証コマンドを実行してから完了にすること。", "Read the diff and run the verification command before calling it done."))
    touched = changed(before_protected, protected_snapshot())
    if stopped:
        pending_file().unlink(missing_ok=True)
    else:
        save_pending({**pending, "unconfirmed": True})
        print(t("[codex-delegate] Codex が止まったことを確かめられません。まだ編集している可能性があります。/codex:status で確かめること。",
                "[codex-delegate] Could not confirm that Codex stopped; it may still be editing. Check /codex:status."))
    if touched:
        print_touched(touched)
        return EXIT_PROTECTED
    return code


def cmd_recover(a: argparse.Namespace) -> int:
    """途中で止まった書込みタスクを片付ける。Codex を止め、保護対象を比べてから記録を消す。"""
    state, data, _ = leftover()
    if state == "none":
        print(t("途中で止まった書込みタスクはありません。", "There is no interrupted write task."))
        return 0
    if state == "running":
        report_leftover()
        return EXIT_REFUSED
    companion = find_companion()
    stopped = state != "broken" and companion is not None and stop_codex(companion, data)
    touched = leftover()[2]   # 止めたあとに比べる
    if stopped or a.force:
        pending_file().unlink(missing_ok=True)
        print(t("片付けました。書込みタスクを再び使えます。", "Cleared. Write tasks are available again."))
    else:
        if state != "broken":
            save_pending({**data, "unconfirmed": True})
        print(t("Codex が止まったことを確かめられないため、記録を残しました。利用者が Claude Code を終了して Codex が動いていないことを確かめてから: ",
                "Kept the record, because Codex could not be confirmed stopped. The user should quit Claude Code, make sure Codex is not running, then: ")
              + f"python3 {SELF} recover --force")
    if touched:
        print_touched(touched)
    return EXIT_PROTECTED if touched or not (stopped or a.force) else 0


# ── モードの切り替え ─────────────────────────────────────────
def clear_project_state() -> None:
    """同じ名前の skill は、ユーザー環境のものがプロジェクトのものより優先される。切り替えの記録が 2 か所に残って
    off が効かなくならないよう、プロジェクト側の on を消す(リンクの先には触らない)。"""
    f = PROJECT_STATE / "state.json"
    if USER and (ROOT / PROJECT_SELF).is_file() and f.is_file() and f.resolve() == f:
        f.unlink()


def cmd_on(a: argparse.Namespace) -> int:
    problems = readiness()
    if problems:
        print(t("準備が足りないため on にしませんでした:", "Not turned on because the setup is incomplete:"))
        for p in problems:
            print("NG: " + p)
        return 1
    clear_project_state()
    STATE.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"level": a.level}) + "\n", encoding="utf-8")
    print(rules(a.level))
    return 0


def cmd_off(_: argparse.Namespace) -> int:
    clear_project_state()
    if STATE_FILE.exists():
        STATE_FILE.unlink()
    print(t("Codex 委譲モード: off。以後は Claude が自分で行う。走っているジョブは止めていない(run jobs / run cancel)。",
            "Codex delegation mode: off. Claude does the work itself from here. Running jobs were not stopped (run jobs / run cancel)."))
    return 0


def recent_runs(days: int = 7) -> dict[str, int]:
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    counts: dict[str, int] = {}
    try:
        lines = RUNS.read_text(encoding="utf-8").splitlines()
    except OSError:
        return counts
    for line in lines:
        try:
            r = json.loads(line)
            if dt.datetime.fromisoformat(r["ts"]) >= since:
                kind = r["kind"] + (" --write" if r.get("write") else "")
                counts[kind] = counts.get(kind, 0) + 1
        except (ValueError, KeyError, TypeError):
            continue
    return counts


def cmd_status(_: argparse.Namespace) -> int:
    lv = level()
    print(t("モード: ", "Mode: ") + (f"on ({lv})" if lv else "off"))
    if USER:
        print(t("対象のリポジトリ: ", "Repository: ") + str(ROOT))
    problems = readiness()
    for p in problems:
        print("NG: " + p)
    if not problems:
        print(t("準備: OK(node・プラグイン・codex のログイン)", "Setup: OK (node, plugin, codex login)"))
    counts = recent_runs()
    print(t("直近 7 日の委譲: ", "Delegated in the last 7 days: ")
          + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "0"))
    report_leftover()
    return 0 if not problems else 1


def cmd_context(_: argparse.Namespace) -> int:
    """session-start.sh が呼ぶ。on のときだけ方針を出す。"""
    lv = level()
    if lv:
        print(rules(lv))
    report_leftover()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="codex_delegate.py", description=t("Codex 委譲モード", "Codex delegation mode"))
    sub = p.add_subparsers(dest="cmd", required=True)
    on = sub.add_parser("on", help=t("on にする", "turn on"))
    on.add_argument("--level", choices=LEVELS, default="full")
    on.set_defaults(func=cmd_on)
    sub.add_parser("off", help=t("off にする", "turn off")).set_defaults(func=cmd_off)
    sub.add_parser("status", help=t("状態を見る", "show the state")).set_defaults(func=cmd_status)
    sub.add_parser("context", help=t("方針を出力する(フック用)", "print the rules (for the hook)")).set_defaults(func=cmd_context)

    rec = sub.add_parser("recover", help=t("途中で止まった書込みタスクを片付ける", "clear an interrupted write task"))
    rec.add_argument("--force", action="store_true")
    rec.set_defaults(func=cmd_recover)

    run = sub.add_parser("run", help=t("Codex を呼ぶ", "call Codex"))
    run.set_defaults(func=cmd_run)
    kinds = run.add_subparsers(dest="kind", required=True)
    for kind in ("review", "adversarial-review"):
        r = kinds.add_parser(kind)
        r.add_argument("--base")
        r.add_argument("--scope", choices=("auto", "working-tree", "branch"))
        r.add_argument("--model")
        if kind == "adversarial-review":
            r.add_argument("focus", nargs="*")
    task = kinds.add_parser("task")
    task.add_argument("--write", action="store_true")
    task.add_argument("--resume", action="store_true")
    task.add_argument("--model")
    task.add_argument("--effort", choices=("none", "minimal", "low", "medium", "high", "xhigh"))
    task.add_argument("--prompt-file")
    task.add_argument("prompt", nargs="*")
    kinds.add_parser("transfer")
    kinds.add_parser("jobs").add_argument("id", nargs="?")
    kinds.add_parser("result").add_argument("id", nargs="?")
    kinds.add_parser("cancel").add_argument("id", nargs="?")
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
