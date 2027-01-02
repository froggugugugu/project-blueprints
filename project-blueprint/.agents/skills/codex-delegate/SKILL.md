---
name: codex-delegate
description: >
  レビュー・調査・実装を OpenAI の Codex CLI に任せる委譲モードを切り替える(Claude Code 用)。
  「Codex に任せたい」「OpenAI の契約を使い切りたい」「Claude の使用量を抑えたい」の依頼で使う。手動起動のみ。
argument-hint: "[on [full | review] | off | status](省略時は status)"
allowed-tools: Read, Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py on), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py on --level full), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py on --level review), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py off), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py status), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py run jobs)
disable-model-invocation: true
---

# Codex Delegate — Codex に作業を回すモード

on の間、Claude はレビュー・調査・(段階 `full` なら)実装を、頼まれなくても Codex CLI に回す。
モードは次のセッションにも残り、SessionStart フックが方針を知らせる。on / off はリポジトリごと。

| 導入先 | 対象 | モードの記録 |
| ------ | ---- | ------------ |
| プロジェクト(`setup.sh <dir> --with codex-delegate`) | そのプロジェクト | `testreport/codex-delegate/` |
| ユーザー環境(`setup.sh --user --with codex-delegate`) | 今いる git リポジトリ | `~/.claude/codex-delegate/`(リポジトリには何も作らない) |

両方に入っているときは、ユーザー環境のものが動く(Claude Code は個人の skill を優先する)。

呼び出しには OpenAI 公式プラグイン [codex-plugin-cc](https://github.com/openai/codex-plugin-cc) を使う。プラグインのコマンドは
`/codex:rescue` と `/codex:setup` 以外、利用者が打たないと動かない。このモードの on が、Claude から起こしてよいという利用者の許可になる。

Codex から `$codex-delegate` で呼ばれたときは、Claude Code 用のモードであることを伝えて終える(Codex から Codex へは委譲しない)。

## 引数による分岐

`$D` は `.agents/skills/codex-delegate/scripts/codex_delegate.py`。プロジェクトのルートで実行する。

| 引数 | やること |
| ---- | -------- |
| `on` / `on full` | `python3 $D on --level full` を実行する |
| `on review` | `python3 $D on --level review` を実行する |
| `off` | `python3 $D off` を実行し、以後は Codex に回さない |
| `status`(省略時) | `python3 $D status` と `python3 $D run jobs` を実行し、モード・準備・件数・走っているジョブを伝える |

`on` が方針を出力したら、このセッションでもすぐに従う。`NG:` が出たら on になっていない。直し方をそのまま利用者に伝える
(プラグインの導入と `codex login` は利用者が行う)。on にできたら「注意」の 1 と 2 を利用者に伝える。

## 段階

| 段階 | レビュー | 調査 | 実装・修正 | 向く場面 |
| ---- | -------- | ---- | ---------- | -------- |
| `full`(既定) | Codex | Codex | 仕様が固まったものは Codex。Claude が差分を読んで検証する | Claude の使用量を抑えたい |
| `review` | Codex | Codex | Claude | 書込は任せず、別のモデルの目だけを足したい |

## プラグインのコマンドとの対応

| プラグイン(利用者が打つ) | このモードで Claude が実行する |
| -------------------------- | ------------------------------ |
| `/codex:review` | `python3 $D run review [--base <ref>]` |
| `/codex:adversarial-review` | `python3 $D run adversarial-review [--base <ref>] "<観点>"` |
| `/codex:rescue` | `python3 $D run task [--write] [--resume] "<依頼>"`(長い依頼は `--prompt-file -` で標準入力から渡すか、`testreport/codex-delegate/` か `output/` に書いて `--prompt-file <path>`) |
| `/codex:transfer` | `python3 $D run transfer`。利用者が Codex で続けたいと言ったときだけ |
| `/codex:status` `/codex:result` `/codex:cancel` | `python3 $D run jobs` / `run result [id]` / `run cancel [id]` |

ジョブの記録は共通なので、どちらから起こしても両方で見える。

## 終了コード

| コード | 意味 | 次の一手 |
| ------ | ---- | -------- |
| 0 | 完了 | レビューは指摘の採否を判断する。書込みは差分を読み、検証コマンドを実行する |
| 2 | モードが off、段階 `review` で `--write` を使った、別の書込みタスクが走っている、または `--prompt-file` の場所が範囲外 | 別の経路で Codex を呼ばず、Claude が行うか利用者に確認する |
| 3 | 委譲中に保護対象(`.claude/` `.agents/` `AGENTS.md` など)が変わった。または前の書込みタスクが途中で止まっている | 変わったファイルを示し、残すか戻すかを利用者に聞く。途中で止まっているなら `python3 $D recover` で Codex を止めて片付ける(`--force` は利用者が実行する) |
| それ以外 | Codex の失敗(使用上限・未ログインなど) | 出力を伝え、Claude で続ける |

## 注意

1. **コードは OpenAI に送られる**。社外に出せないコードのプロジェクトでは on にしない
2. **`.env` の読取禁止は Codex に効かない**。プラグインはサンドボックスを明示して Codex を起動するため、`.codex/config.toml` の権限プロファイルが外れる
   (codex-cli 0.180.0 で実測)。依頼文で禁じているが、強制ではない。本物の秘密情報は作業ツリーに置かない
3. 書込みタスクは確認なしで進む(プラグインが承認を `never` にする)。サンドボックスでネットワークと作業ツリーの外への書込は止まる
4. 走っているジョブは Claude Code のセッションが終わると止まる。途中で止めるときは、書込みタスクを起動した Bash を止める。
   `/codex:cancel` や `run cancel` は Codex の応答を止めるだけで、起動済みのシェルコマンドは動き続ける(codex-cli 0.180.0 で実測)。書込みタスクなら、起動した側が後始末をする
5. プラグインの review gate(`/codex:setup --enable-review-gate`)は、応答のたびに Codex が走って枠を早く使うため、このモードでは有効にしない
6. プロジェクトに入れた場合、`minimal` プロファイルには SessionStart フックが無い。セッションごとに `/codex-delegate on` を実行する
