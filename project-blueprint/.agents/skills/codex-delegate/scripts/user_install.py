#!/usr/bin/env python3
"""user_install.py — codex-delegate をユーザー環境(~/.claude)に入れる・外す。setup.sh --user が呼ぶ。

変えるのは次の 2 か所だけ(CLAUDE_CONFIG_DIR があればその中):
  skills/codex-delegate/   SKILL.md とスクリプト
  settings.json            SessionStart フックを 1 件(on のリポジトリで方針を伝える)。変える前に控えを取る

  python3 user_install.py install [--mirror ja|en] [--version x.y.z]   # もう一度実行すると更新になる
  python3 user_install.py remove                                       # モードの記録と控えは残す

標準ライブラリだけで動く(Python 3.9 以上)。日英ミラーで同一のファイル。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from codex_delegate import PROJECT_SELF, claude_home, shell_path  # noqa: E402

SOURCE = Path(__file__).resolve().parents[1]
FILES = ("SKILL.md", "scripts/codex_delegate.py", "scripts/user_install.py")
MANIFEST = "blueprint-manifest.txt"
HOME = claude_home()
DEST = HOME / "skills" / "codex-delegate"
SETTINGS = HOME / "settings.json"
SCRIPT = shell_path(DEST / "scripts" / "codex_delegate.py")
HOOK = f"python3 -B {SCRIPT} context 2>/dev/null || true"
JA = True


class Stop(Exception):
    pass


def t(ja: str, en: str) -> str:
    return ja if JA else en


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def backup_dir() -> Path:
    # ~/.claude/skills/ の中に控えを置くと、別の skill として読み込まれてしまう
    d = HOME / "codex-delegate" / "backup"
    d.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=dt.datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=d))


# ── settings.json ────────────────────────────────────────────
def load_settings() -> tuple[bytes | None, dict]:
    """(元の内容, 読み取った値)。読めない形なら何も変えずに止める。"""
    if not SETTINGS.exists():
        if SETTINGS.is_symlink():
            raise Stop(t("settings.json のリンク先がありません: ", "settings.json is a dangling link: ") + str(SETTINGS))
        return None, {}
    raw = SETTINGS.read_bytes()
    try:
        data = json.loads(raw) if raw.strip() else {}
        groups = data.get("hooks", {}).get("SessionStart", [])
        if not all(isinstance(g, dict) and isinstance(g.get("hooks", []), list) for g in groups) or not isinstance(groups, list):
            raise ValueError("hooks.SessionStart")
    except (ValueError, AttributeError, TypeError) as e:
        raise Stop(t("settings.json を読み取れないため、何も変えていません: ", "settings.json could not be read, so nothing was changed: ") + str(e))
    return raw, data


def is_ours(hook: object) -> bool:
    return isinstance(hook, dict) and re.search(r"skills/codex-delegate/scripts/codex_delegate\.py\S* context\b", str(hook.get("command", ""))) is not None


def with_hook(data: dict, add: bool) -> dict:
    """自分のフックだけを入れ替えた写し。ほかの設定と順序は変えない。"""
    new = json.loads(json.dumps(data))
    groups = new.get("hooks", {}).get("SessionStart", [])
    kept = []
    for g in groups:
        rest = [h for h in g.get("hooks", []) if not is_ours(h)]
        if len(rest) != len(g.get("hooks", [])):
            if not rest:
                continue
            g["hooks"] = rest
        kept.append(g)
    if add:
        kept.append({"hooks": [{"type": "command", "command": HOOK, "timeout": 30}]})
    if kept:
        new.setdefault("hooks", {})["SessionStart"] = kept
    elif groups:
        del new["hooks"]["SessionStart"]
        if not new["hooks"]:
            del new["hooks"]
    return new


def hook_count(data: dict) -> int:
    return sum(h.get("command") == HOOK for g in data.get("hooks", {}).get("SessionStart", []) for h in g.get("hooks", []) if isinstance(h, dict))


def save_settings(add: bool) -> None:
    raw, data = load_settings()   # ほかの道具が書き換えていてもよいよう、書く直前に読み直す
    if add and hook_count(data) == 1 and hook_count(with_hook(data, False)) == 0:
        print("  settings.json  " + t("(変更なし)", "(unchanged)"))
        return
    new = with_hook(data, add)
    if new == data:
        return
    target = Path(os.path.realpath(SETTINGS))   # dotfiles へのリンクを、ただのファイルで置き換えない
    if raw is not None:
        keep = backup_dir() / "settings.json"
        shutil.copy2(target, keep)
        print("  " + t("控え: ", "Backup: ") + str(keep))
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(new, ensure_ascii=False, indent=2) + "\n")
        os.chmod(tmp, (target.stat().st_mode & 0o777) if raw is not None else 0o600)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    print("  settings.json  " + (t("SessionStart フックを追加", "added the SessionStart hook") if add
                                 else t("SessionStart フックを削除", "removed the SessionStart hook")))


# ── skill ────────────────────────────────────────────────────
def recorded() -> dict[str, str]:
    try:
        lines = (DEST / MANIFEST).read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    return {name: h for h, _, name in (x.partition("  ") for x in lines if x and not x.startswith("#"))}


def check_dest() -> None:
    if DEST.is_symlink() or (DEST.exists() and not (DEST / MANIFEST).is_file()):
        raise Stop(t("このスクリプトが入れたものではない skill があるため、何も変えていません: ",
                     "A skill that this script did not install is already there, so nothing was changed: ") + str(DEST))


def clear_dest() -> None:
    """入れてあるものを消す。利用者が変えた・足したファイルがあれば、先に全体を控える。"""
    if not DEST.exists():
        return
    have = {p.relative_to(DEST).as_posix(): sha(p.read_bytes()) for p in DEST.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.name != MANIFEST}
    if have != recorded():
        keep = backup_dir() / "skill"
        shutil.copytree(DEST, keep, symlinks=True)
        print("  " + t("変更されたファイルがあったので控えました: ", "Files had been modified, so a copy was kept: ") + str(keep))
    shutil.rmtree(DEST)


def install(version: str) -> None:
    load_settings()
    check_dest()
    bodies = {}
    for name in FILES:
        data = (SOURCE / name).read_bytes()
        if name == "SKILL.md":   # 本文と allowed-tools のパスを、入れた先の場所にする
            data = data.replace(PROJECT_SELF.encode(), SCRIPT.encode())
        bodies[name] = data
    clear_dest()
    for name, data in bodies.items():
        (DEST / name).parent.mkdir(parents=True, exist_ok=True)
        (DEST / name).write_bytes(data)
    head = ["# codex-delegate (user install) — generated by setup.sh --user. Do not edit by hand",
            f"# version: {version}", f"# mirror: {'ja' if JA else 'en'}"]
    (DEST / MANIFEST).write_text("\n".join(head + [f"{sha(d)}  {n}" for n, d in bodies.items()]) + "\n", encoding="utf-8")
    print(f"  skill          {DEST}")
    save_settings(add=True)


def remove() -> None:
    load_settings()
    check_dest()
    save_settings(add=False)   # 先にフックを外す(スクリプトの無いフックを残さない)
    clear_dest()
    print("  " + t("削除しました。モードの記録は残しています: ", "Removed. The mode records were kept: ") + str(HOME / "codex-delegate"))


def main() -> int:
    global JA
    p = argparse.ArgumentParser(prog="user_install.py")
    p.add_argument("action", choices=("install", "remove"))
    p.add_argument("--mirror", choices=("ja", "en"), default="ja")
    p.add_argument("--version", default="unknown")
    a = p.parse_args()
    JA = a.mirror == "ja"
    try:
        install(a.version) if a.action == "install" else remove()
    except (Stop, OSError) as e:
        print(f"NG: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
