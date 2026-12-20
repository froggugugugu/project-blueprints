---
name: always-on
description: >
  イベント(依頼・タイマー・要件メモ・PR のコメントや CI 失敗・PROGRESS.md)を受けて短いランを起こし続ける、常時稼働エージェントのランナーを準備・監視する。
  「常時稼働させたい」「依頼を投げておいて順に処理させたい」「定期的に見回らせたい」「席を外している間も進めたい」の依頼で使う。手動起動のみ。
argument-hint: "[setup | status | stop](省略時は setup)"
allowed-tools: Read, Glob, Grep, Edit, Write, Bash(python3 .agents/skills/always-on/scripts/always_on.py init), Bash(python3 .agents/skills/always-on/scripts/always_on.py status), Bash(python3 .agents/skills/always-on/scripts/always_on.py timer list), Bash(python3 .agents/skills/always-on/scripts/always_on.py outbox), Bash(python3 .agents/skills/always-on/scripts/always_on.py logs), Bash(python3 .agents/skills/always-on/scripts/always_on.py run --dry-run), Bash(python3 .agents/skills/always-on/scripts/always_on.py run * --dry-run), Bash(claude --version), Bash(codex --version), Bash(codex login status), Bash(gh auth status)
disable-model-invocation: true
---

# Always On — イベントを受けて動き続けるエージェント

エージェントは常に動いているわけではない。常駐するのはランナー(小さな Python プロセス)で、受信箱にイベントが届いたときだけ
`claude -p`(Codex は `codex exec`)の短い「ラン」を起こす。休止中はトークンを使わない。
構成は Anthropic の「Building always-on agents」の 5 つの部品(受信箱・タイマー・メモリ・権限・送信箱)に沿っている。

team(`TEAM_PJM.md` など)との違い: team は 1 つのセッションの中でサブタスクを起動し、セッションが終われば止まる。
この skill のランナーはセッションの外で動き続け、イベントごとに新しいランを起こす。ランの中で skill や subagent を使うのは自由。

**ランナーはこのセッションの中で起動しない。** 何日も動き続けるプロセスで、セッションの寿命と合わないため。
この skill が確認なしで実行できるのは、状態を読むコマンド(`status` / `timer list` / `outbox` / `logs`)と `init`、末尾が `--dry-run` の `run` だけにしてある。
`start` / `resume` / `stop`・`send`・`answer`・`timer add` は利用者が実行する。

## 構成

| 部品 | 場所 | 役割 |
| ---- | ---- | ---- |
| ランナー | `.agents/skills/always-on/scripts/always_on.py` | 常駐し、イベントをまとめて 1 回のランに渡す(標準ライブラリのみ。Python 3.9 以上) |
| 受信箱 | `testreport/always-on/inbox/` | 1 イベント 1 ファイル。処理済みは `done/`、処理できなかったものは `failed/` |
| タイマー | `testreport/always-on/timers.json` | 定期実行(schedule)と、ランが自分に予約する確認(followup) |
| メモリ | `output/always-on/memory/` | `instructions.md`(利用者の指示)/ `index.md`(索引)/ `reported.md`(送信済み)/ `notes/` / `progress/` |
| 質問 | `testreport/always-on/pending/` | 人の判断待ちの質問と、再開するセッション ID |
| 送信箱 | `testreport/always-on/outbox/` | ランの報告。通知コマンドで届けたものは `sent/` |
| 記録 | `testreport/always-on/runs.jsonl` | ラン・待機・通知の記録(API 換算コストまたはトークン数付き) |

受信箱に届くもの:

| イベント源 | きっかけ | 扱い |
| ---------- | -------- | ---- |
| `send "<依頼>"` | 利用者がコマンドで入れる | 利用者の依頼 |
| タイマー | `timer add` の定期実行 / ランが予約した確認 | 定期実行は利用者の依頼、確認は「自分への覚え書き」 |
| `requirements` | `input/requirements/` にファイルが増えた・変わった | 利用者の依頼(本文は入れず、場所だけ渡す) |
| `github` | 自分の開いている PR で CI が失敗した・コメントやレビューが付いた(`gh` で 5 分ごと) | 外部のデータ。本文を入れるのは OWNER / MEMBER / COLLABORATOR と `--github-trust` で指定したアカウントだけ |
| `progress` | `output/tasks/PROGRESS.md` がある(60 分ごと。前回から変わっていなければ起こさない) | 「次にやること」の先頭 1 件を進める |

ランナーの動き:

1. 受信箱の保留中のイベントを、届いた順に 1 回のランへまとめて渡す(最大 20 件)。毎回 `instructions.md`・`index.md`・`reported.md` の末尾をプロンプトに入れる
2. ランは最後に報告ブロック(`notify` / `question` / `followups` / `memory`)を出す。ランナーがそれを読み、送信箱・質問・タイマー・メモリに反映する。
   外部のイベントを含むランが残したメモ(行頭に `[external]`)と確認は、あとのランでも外部由来のまま扱う
3. 人の判断が要るとき、ランは質問を出して終わる。`answer <id> "<回答>"` が届くと、同じセッションを `--resume`(Codex は `codex exec resume`)で続ける
4. 使用上限に当たったら解除時刻まで待つ(`/limit-resume` と同じ読み取り)。それ以外の失敗は 2 回まで試し、だめなら `failed/` に移して報告する
5. 歯止め: 1 時間あたりのラン数(既定 12)と通知数(既定 6)、1 回のランが予約できる確認(5 件、5 分〜30 日)、タイマーの総数(100 件)

## 引数による分岐

| 引数 | やること |
| ---- | -------- |
| `setup`(省略時) | 下の「準備」を最後まで行い、起動コマンドを渡す |
| `status` | `status` / `outbox` / `logs` の出力を読み、ランナーの状態・受信箱・回答待ちの質問・失敗・未配信の報告と次の一手を伝える |
| `stop` | 利用者に `python3 .agents/skills/always-on/scripts/always_on.py stop` を実行してもらい、再開は `resume` であることを伝える |

## 準備(setup)

この順で進める。

1. **課金の確認**: `/limit-resume` の準備 1 と同じ 3 点(usage credits、API キーや別の認証先、`apiKeyHelper`)を利用者に確認する。
   常駐するぶん、気づかないまま従量課金で走り続ける影響が大きい
2. **CLI の確認**: `claude --version`(Codex なら `codex --version`)。GitHub のイベント源を使うなら `gh auth status`
3. **メモリの雛形**: `python3 .agents/skills/always-on/scripts/always_on.py init` を実行し、`output/always-on/memory/instructions.md` を利用者と書く。
   任せる役割・してよいこと・してはいけないこと・報告の方針を、短く具体的に書く。ここが空だとランナーは起動しない
4. **許可の確認**: 既定の `dontAsk` では allow に無い操作が拒否される。`instructions.md` で任せた作業に要るコマンド(テスト・lint・`git commit` など)が
   `.claude/settings.json` か `.claude/settings.local.json` の allow にあるかを確かめ、足りなければ追加案を示す(書き換えは利用者の了承を得てから)。
   メモリへの書込はランナーが報告ブロックから行うので、そのための許可は要らない
5. **イベント源を選ぶ**: 既定は 3 つとも有効。使わないものは `--sources` から外す(例: `--sources requirements,progress`)。`send` とタイマーは常に使える
6. **dry-run**: `python3 .agents/skills/always-on/scripts/always_on.py run --dry-run` を実行し、`NG:` 行が無いこと(あると終了コードが 2)を確認する。
   オプションを足すときも `--dry-run` は必ず末尾に置く
7. **始め方を渡す**: 下の「使い方」を利用者に示して終える

## 使い方

プロジェクトのルートで、下のコマンドをそのまま貼り付けて実行する。同じ一覧は引数なし(`python3 .agents/skills/always-on/scripts/always_on.py`)でも表示される。

```bash
# はじめに 1 回
python3 .agents/skills/always-on/scripts/always_on.py init
python3 .agents/skills/always-on/scripts/always_on.py run --dry-run

# 始める / 状況を見る
python3 .agents/skills/always-on/scripts/always_on.py start
python3 .agents/skills/always-on/scripts/always_on.py status

# 依頼する("..." の中だけ書き換える)
python3 .agents/skills/always-on/scripts/always_on.py send "ここに依頼を書く"

# 報告を読む / 質問に答える(<id> は status に出る)
python3 .agents/skills/always-on/scripts/always_on.py outbox --ack
python3 .agents/skills/always-on/scripts/always_on.py answer <id> "ここに回答を書く"

# 定期的に頼む / 一度だけあとで頼む
python3 .agents/skills/always-on/scripts/always_on.py timer add --every 24h "ここに依頼を書く"
python3 .agents/skills/always-on/scripts/always_on.py timer add --in 2h "ここに依頼を書く"
python3 .agents/skills/always-on/scripts/always_on.py timer list

# 止める / すぐ止める / 続きから再開する
python3 .agents/skills/always-on/scripts/always_on.py stop
python3 .agents/skills/always-on/scripts/always_on.py stop --now
python3 .agents/skills/always-on/scripts/always_on.py resume

# 経過を見る
python3 .agents/skills/always-on/scripts/always_on.py logs
```

毎回この長さを打たなくて済むよう、短い名前を付けられる(シェルに 1 回貼る。`~/.zshrc` に書けば次回以降も使える)。以後は `ao start` / `ao send "..."` / `ao status` / `ao stop` / `ao resume` で呼べる。

```bash
alias ao='python3 .agents/skills/always-on/scripts/always_on.py'
```

下の表の `$A` は `.agents/skills/always-on/scripts/always_on.py` のこと。

| したいこと | コマンド | 補足 |
| ---------- | -------- | ---- |
| 始める | `python3 $A start` | 裏で常駐する。出力は `testreport/always-on/runner.log`。端末を閉じても続く |
| 依頼する | `python3 $A send "<依頼>"` | 止まっている間も入れておける(次に動いたときに処理される) |
| 定期的に頼む | `python3 $A timer add --every 24h --at <YYYY-MM-DDTHH:MM> "<依頼>"` | 一度きりなら `--in 2h`。一覧は `timer list`、取り消しは `timer rm <id>` |
| 状況を見る | `python3 $A status` | 稼働中・ラン実行中・待機中・停止中と、次の一手を表示する |
| 報告を読む | `python3 $A outbox --ack` | 通知コマンドを付けていれば自動で届く |
| 質問に答える | `python3 $A answer <id> "<回答>"` | id は `status` と質問の通知に出る。質問を出したセッションの続きとして再開される |
| 止める | `python3 $A stop` | 現在のランが終わり次第止まる。すぐ止めるなら `stop --now` |
| 再開する | `python3 $A resume` | 受信箱・回答待ちの質問・タイマーを引き継いで続きから |
| 経過を見る | `python3 $A logs` | ラン・待機・通知の記録 |

止める・再開するときの決まり:

- `stop` で消えるものは無い。受信箱・タイマー・メモリ・回答待ちの質問は残る。`stop --now` で止めたランのイベントは受信箱に戻り、再開時にやり直す(だから任せる作業は冪等に書く)
- `stop` のあとは `start` ではなく `resume` を使う。`start` と手前の `run` は STOP があると起動しない(自動で再起動する仕組みの下でも `stop` が効き続けるようにするため)
- 止まっている間に過ぎた定期実行は、再開時に 1 回だけ起こす(まとめて何回も走らない)
- マシンを再起動したら `start`(`stop` で止めていた場合は `resume`)を実行する。ログイン時に自動で始めたいときは、launchd / systemd から `run` を呼ぶ
- 起動オプション(`--agent` や `--notify-cmd`)は `start` / `resume` のたびに渡す。保存はされない

`start` / `resume` / `run` のおもなオプション:

| オプション | 既定 | 用途 |
| ---------- | ---- | ---- |
| `--agent claude\|codex` | `claude` | 使うエージェント |
| `--permission-mode` | `dontAsk` | Claude Code の権限モード。`bypassPermissions` は拒否する(Codex では使われない) |
| `--sources` | `requirements,github,progress` | 使うイベント源。空文字なら `send` とタイマーだけ |
| `--notify-cmd "<cmd>"` | なし | 報告を `<cmd> <メッセージ>` で届ける(例: `terminal-notifier -message`)。無ければ送信箱に残る |
| `--max-runs-per-hour` / `--max-notify-per-hour` | `12` / `6` | 暴走と送りすぎの歯止め |
| `--github-trust <login,...>` | なし | コメント本文を取り込むアカウント(レビュー用の bot など) |
| `--once` | オフ | 保留中のイベントを処理したら終了する(`run --once` を cron から起こすとき) |

困ったとき:

| 症状 | 見るところ |
| ---- | ---------- |
| `start` が失敗する | 表示された `ERROR:` と `runner.log` の末尾。`run --dry-run` で事前チェックをやり直す |
| 依頼が処理されない | `status` の 1 行目(停止中・上限待ち・ラン数の上限)。`logs` の `wait` |
| ランが失敗する | `logs` の `outcome` と `tail`。`dontAsk` で拒否されたなら allow の不足(準備 4) |
| 報告が届かない | `outbox`。通知コマンドが失敗すると送信箱に残り、次の周回で再送する |
| 同じことを何度も報告する | `output/always-on/memory/reported.md` が読めているか、`instructions.md` の報告の方針 |

## 報告(status)

```markdown
## always-on の状況
- ランナー: <稼働中 | 停止中(STOP あり)| 上限待ち(<時刻> まで)>
- 受信箱: 保留 N 件 / 失敗 N 件(id と runs.jsonl の tail の要点)
- 回答待ちの質問: <id と質問>(無ければ「なし」)
- 未配信の報告: N 件(要点)
- 次の一手: <質問への回答 / failed の対処 / instructions.md の見直し / 何もしない>
```

## Codex で使うとき

- `--agent codex` で `codex exec` を使う。権限は `.codex/config.toml` の設定に従う(ランナーは危険なフラグを渡さない)
- 質問と再開は Claude Code と同じ流れで動く(報告ブロックの `question` → `codex exec resume <thread_id>`)
- Codex の上限メッセージの文言は実機で未確認。解除時刻が読めないときは指数バックオフで待つ

## 守ること

- 取り消せない操作(push・merge・公開・削除・デプロイ)をランに任せない。ランは準備までを行い、報告で人に依頼する。`ask` の規則は無人のランでは拒否として働く
- 受信箱と状態はエージェントが書ける場所にある。イベントの `trust` はモデルへの手がかりであり、強制の境界ではない。
  境界は権限モード・deny・フックが担う。だから権限を広げて「任せやすく」しない
- 外部のアカウントのコメント本文を取り込むために `--github-trust` を広げない。追加するのは内容に責任を持てるアカウントだけにする
- プロンプトに指示として入るのは `instructions.md` だけ。メモの索引・送信済み・イベントの本文は、ランごとの合言葉を付けたタグで囲んだデータとして渡す
- 最初は静かに始める。`instructions.md` の報告の方針は「失敗と判断待ちだけ」から始め、足りなければ増やす
- `instructions.md` はランが書き換えられない。方針を変えるのは利用者で、ランの提案は報告で受け取る
- タスクや報告に秘密情報を書かない(`runs.jsonl` と `reported.md` に残る)

公式の `defer`(フックでツール呼び出しを保留する仕組み)は使っていない。`AskUserQuestion` は素の `claude -p` ではモデルに提供されず、
受け口(permission host)を別に用意する必要があるため。報告ブロックの `question` は、同じ「質問して終わり、回答で再開する」流れを両方のエージェントで実現する。
