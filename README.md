# My Teams

好きなチームの **日程・結果・順位・選手成績・ハイライト動画・トレード情報** を1つのページで見られる、個人用のスポーツサイトです。

**公開ページ: https://ishida-works.github.io/natsumi-web/**

## 見られるもの

対象チーム(`server.py` の `TEAMS` で追加・変更できます)

| リーグ | チーム |
|---|---|
| NBA | Celtics / Pelicans |
| NHL | Bruins |
| MLB | Dodgers |
| WNBA | Aces |

ページ上部のボタンでチームを切り替えます。

- **日程・結果**: 「結果」「予定」の切り替えと、過去4シーズンまでのシーズン選択ができます。試合をクリックすると詳細が開きます。
- **試合の詳細**: クォーター(ピリオド・イニング)ごとのスコアと、選手ごとの成績表が出ます。選手名にカーソルを合わせると、顔写真・ポジション・背番号・身長・体重・年齢・経験・出身校が表示されます。成績表の略語(PTS、REB など)も、カーソルを合わせると日本語の説明が出ます。
- **順位**: 所属ディビジョン(カンファレンス)の順位表です。自チームがハイライトされます。
- **ハイライト**: リーグ公式 YouTube チャンネル(NBA / NHL / MLB / WNBA)の最新動画から、そのチームのものを表示します。クリックするとページ内で再生します。
- **トレード情報**: ESPN の取引データ(英語)を、リーグ別に表示します。「推しチームのみ」「トレードだけ」などで絞り込めます。
- **デザイン**: チームごとにテーマ色が変わり、背景にそのチームの本拠地の写真(Wikimedia Commons のフリー写真)を表示します。「別の写真」で切り替えられます。

## しくみ

GitHub Pages では Python(`server.py`)を動かせないので、**GitHub Actions が定期的にデータを集めて JSON ファイルにし、ページはそれを読むだけ**の作りにしています。

```
GitHub Actions(毎時)
  └ build_data.py が server.py の関数で ESPN / YouTube / Wikimedia からデータを取得
      └ data/ に JSON を保存してコミット
          └ GitHub Pages が index.html を公開 → index.html が data/*.json を読む
```

| ファイル | 役割 |
|---|---|
| `index.html` | 画面(HTML・CSS・JavaScript が1ファイル)。`data/` の JSON を読んで表示します |
| `server.py` | データ取得の本体(Python 標準ライブラリのみ)。`build_data.py` から関数を呼びます |
| `build_data.py` | 取得したデータを `data/` に JSON として保存します |
| `.github/workflows/update-data.yml` | `build_data.py` を毎時17分(UTC)に動かし、変更があればコミットします |
| `data/` | 自動生成される JSON(手で編集しません) |

### データの更新頻度と制限

- 日程・結果・順位・ハイライト・トレード情報は、**約1時間ごと**に更新されます。試合中の得点を秒単位で追うことはできません。
- 試合ごとの選手成績は、**直近30日の試合**だけ保存します。それより古い試合を開くと「データがまだありません」と表示されます。
- 本拠地の写真は、最初の1回だけ取得します。取り直すときは `data/venue/` の該当ファイルを削除して、Actions を再実行します。
- 更新を今すぐ行いたいときは、**Actions → Update data → Run workflow** を押します。

## 自分のパソコンで動かす

Python 3 が入っていれば動きます(追加のライブラリは不要です)。

```bash
python build_data.py          # data/ を作る(数分かかります)
python -m http.server 8000    # http://localhost:8000 を開く
```

## カスタマイズ

- **チームを変える**: `server.py` の `TEAMS` に ESPN のチームID(または略称 `abbr`)を、`index.html` の `T` と `LOGO` にチーム名・色・ロゴ情報を足します。
- **更新間隔を変える**: `update-data.yml` の `cron` を編集します。
- **YouTube 検索を強化する**: YouTube Data API のキーを、**Settings → Secrets and variables → Actions** に `YT_API_KEY` という名前で登録します(なくても動きます)。キーはコードに書かないでください。
- **独自のロゴを使う**: `logos/<チーム名>.png`(例: `logos/celtics.png`)を置くと、ESPN のロゴより優先されます。背景の透かしは `logos/<チーム名>-mark.png` です。

## データの出典と注意

- 試合・順位・選手・取引のデータ: ESPN の公開 API(非公式のため、仕様が変わると動かなくなることがあります)
- ハイライト動画: YouTube の各リーグ公式チャンネル
- 球場の写真: [Wikimedia Commons](https://commons.wikimedia.org/)(写真ごとに作者とライセンスを画面に表示しています)
- チーム名・ロゴ・選手の名前や写真は、それぞれの権利者のものです。

個人の学習・趣味のために作ったもので、各団体とは関係ありません。
