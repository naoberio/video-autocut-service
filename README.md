# video_autocut_service (ローカルMVP)

音楽に合わせて、複数の動画素材から区間を選び、1本の動画に自動編集する **CLIベースのMVP** です。  
UI層（CLI）とコアロジック（`app/core`）を分離しているので、後から FastAPI / Next.js に接続しやすい構造です。

## 現在の仕様サマリ

- 入力:
  - 複数の動画素材
  - 音源ファイル、または YouTube URL
  - 音源の使用範囲指定 (`--music-start`, `--music-end`)
- 編集ルール:
  - 基本は 4拍ごとにカット切り替え
  - beat に合うことを最優先し、必要なら output 尺が少し短くても許容する
  - 4拍ブロックごとに新しい clip を選ぶ方針を優先する
  - 同じ source でも別区間なら再利用できる
- 出力:
  - 日時付きフォルダに mp4 を出力
  - デバッグJSONと cut report を保存
  - BGM を最終動画に載せる
  - 最後はフェードアウト + 少し余韻を持たせる

## 現状の到達点

- YouTube URL から音源を取得できる
- `render --music-url ...` でダウンロードから編集まで一発実行できる
- 音源範囲を秒数指定できるため、将来 UI でスライダー指定に置き換えやすい
- FastAPI から project 単位で音源取得・音源トリム・動画アップロード・自動編集・timeline 保存/再レンダリングができる
- UI 用に `music/file`, `music`, `output/file`, `timeline` を API 経由で取得できる
- `timeline.json` を自動出力でき、手動編集UIに接続しやすい形になっている
- 出力アスペクト比を横長/縦長で切り替えられる
- 動画解析は source 単位キャッシュ対応になっており、再実行が以前より速い
- editor preview は backend の `output/file` API に接続済み
- 自動編集 / 再レンダリング / 書き出しの進捗 UI は backend の project state に接続済み
- ビート同期は `librosa + HPSS + BPM候補比較 + onset複数パターン比較` まで入り、かなり改善している
- 音源トリム範囲は解析だけでなく最終出力の BGM にも反映される
- `target_duration_sec` は backend 側で勝手に短縮せず、音源 trim 範囲の長さを優先して使う
- 素材のハズレ率は下がっているが、さらに改善余地がある
- 読み込めない壊れた動画は pipeline の入口で除外する
- export は concat / BGM 付与で不要な video 再 encode を避けるよう整理済み
- editor はモバイル前提の dark UI へ寄せており、preview / timeline / clip 差し替え / 書き出しまで一通り操作できる

## できること（MVP）

- 音楽ファイルを解析（`librosa` があれば BPM/ビート/盛り上がり推定）
- 動画素材を一定秒数で分割
- 分析用の短いウィンドウを重ねながら評価し、実際の出力尺は beat 長さに合わせて切り出し
- 基本は `editor.beats_per_cut` 拍ごとに素材を切り替え（デフォルト 4拍）
- beat に合うことを優先し、1 block ごとに clip を選ぶ
- 同じ source ファイルでも別区間なら再利用できる
- 音楽の盛り上がり推移から自然な終点候補を推定し、その近辺で終える
- 最後のBGMはフェードアウトし、最後の動画カットは少しだけ余韻を持たせる
- 区間ごとに簡易「見どころ」スコア（`opencv`/`mediapipe` があれば本実装、なければダミー）
- ビートと盛り上がりに応じて区間を選択
- 選択した動画にBGMを載せて1本のmp4として出力
- `ffmpeg` があれば mp4 を書き出し、無ければダミー出力（`.txt`）にフォールバック
- 解析結果を `debug/*.json` に保存

## 現在の課題

- ワンコーラス終点の自動判定はまだ近似で、曲によっては短く終わりすぎる
- ビート同期は体感上かなり良くなったが、曲によっては BPM は合っていても開始位置（最初の拍）が後ろ寄りになる
- 特に slow tempo の曲や冒頭に無音・非楽曲区間が長い曲では、half/double や subdivision 側の BPM を採って外すことがある
- 素材選別は改善中だが、手ブレ・失敗カット・構図の悪い区間をまだ拾うことがある
- `fetch-music` / `render --music-url` は動くが、URLキャッシュや重複回避は未実装
- target の音源尺に対して actual の出力尺が短くなるケースは減ったが、まだ warning と説明 UI は必要
- 音源トリムUIは改善中で、特にスマホ Safari では seek / 再生開始位置が不安定なケースがまだ残る
- 編集画面の timeline 手修正は「クリップ選択 / 差し替え / timeline 保存 / 再レンダリング」までは通っているが、in/out の精密調整までは未対応
- `deeprhythm` は手動実行では有望だが、この環境では backend からの自動実行が不安定なため未採用

## 最近の進捗

- FastAPI を追加し、backend を project ベースで扱う構成に整理
- `workspace/projects/{project_id}` に音源・動画・output・debug を分離保存
- YouTube 音源取得エラーを構造化し、`yt-dlp 未導入 / ffmpeg 未導入 / URL不正 / download failure` を区別
- 音源ファイルを `GET /api/projects/{project_id}/music/file` で返せるように変更
- 音源メタ情報を `GET /api/projects/{project_id}/music` で返せるように変更
- 生成済み動画を `GET /api/projects/{project_id}/output/file` で返せるように変更
- `timeline.json` を保存し、`render-from-timeline` / timeline API から再レンダリング可能に変更
- 動画解析を「セグメントごと」ではなく「動画ごと1回読む」方式に変更
- `._*` の AppleDouble ファイルを入力対象から除外
- 切り出し時の出力形式を揃え、concat 後の freeze を低減
- 出力を `horizontal / vertical` で切り替え可能に変更
- editor preview を `GET /api/projects/{project_id}/output/file` へ接続
- 自動編集完了後に editor へ遷移しない問題を修正
- dev mode で `auto-edit` が二重実行される問題を修正
- 出力 mp4 の stream 構成を整理し、browser 再生できる形へ修正
- editor の clip 選択方針を「長尺優先」から「beat 優先」へ変更
- 音楽解析を `HPSS`（harmonic/percussive 分離）ベースへ変更
- `BPM候補比較` と `onset`（音の立ち上がり）由来候補を入れて、half/double 問題を減らす方向へ変更
- `onset` 検出は 1 設定固定ではなく、複数 profile を試して一番自然なものを選ぶ方式へ変更
- export 時にも音源トリム範囲を反映し、無音部分が戻らないように修正
- `suggested_end_sec` が勝手に target を 24 秒へ縮める挙動を止めた
- 音源 trim 範囲の長さを `editor.target_duration_sec` に反映し、1分指定なら 1分 target で出力できるように修正
- 壊れた動画は `ffprobe` で unreadable 判定して自動除外するように修正
- export は cut 後の concat と BGM 付与で video copy を優先し、以前より速くなった
- frontend 全体を dark ベースのモバイル UI に寄せ、top / YouTube URL / trim / upload / editor の見た目を揃えた
- editor で再生ヘッドが生成動画と同期するように修正し、timeline クリックで seek できるようにした
- clip を選択して `差し替え` から、既存素材または新規アップロード素材へ差し替えできるようにした
- 差し替えは即レンダリングではなく pending 扱いにし、timeline のサムネイルだけ先に更新して `変更を反映` で一括再レンダリングする方式に変更
- project 内の素材一覧 API と素材ファイル配信 API を追加し、editor からサムネイル付き候補を表示できるようにした
- editor の `書き出し` で縦長 / 横長を選び、そのまま再レンダリングしてダウンロードできるようにした
- export / auto-edit の進捗を backend から `project.json` 経由で返すように変更し、疑似進捗依存を減らした
- LAN 越しアクセス用に frontend の API base を `window.location.hostname:8000` へ自動切替するように変更
- backend の CORS を `localhost` だけでなく家庭内 LAN の private IP origin も許可するように変更
- YouTube 音源取得は `mp3` 固定をやめ、`m4a` 優先 + 実ファイル拡張子に応じた配信へ変更
- export 時の色味差を減らすため、再 encode 経路で `bt709` / `yuv420p` を明示するように変更

## 現在の開発方針

- 第一優先は beat に合うこと
- 素材が足りなくて少し短くなることは二の次
- frontend は backend API 経由で preview / output / timeline を扱う
- backend は project ベース構成を維持する
- overengineering は避け、1テーマずつ進める

### ビート同期の今の考え方

- `librosa` の生の beat 列をそのまま採用しない
- まず `HPSS` で percussive（リズム成分）を抽出する
- その上で `BPM候補` と `開始位置候補` を比較する
- `onset`（音の立ち上がり）検出は複数の設定を試し、4拍まとまりとして自然なものを選ぶ
- ただし最近の実検証では、問題曲は `balanced` / `strict` の選択よりも `slow tempo の候補を保持できるか` が支配的だった
- 今後は onset profile 固定より、half/double/subdivision を含む BPM 採択ロジックの改善を優先する

### 未採用の案

- `deeprhythm`
  - 手動 CLI では有望
  - ただしこの macOS / Python 3.13 環境では backend からの非対話実行で `segfault` が出るため、現時点では本体に組み込まない

## 今後の優先方針

1. slow tempo の曲で half/double / subdivision を誤採択しやすい問題を改善する
2. `target_duration_sec` と `actual_duration_sec` の差、および warning を UI で明示する
3. backend 進捗を UI に返せるようにし、疑似進捗から段階的に脱却する
4. timeline 上の clip 調整 UI を進める
5. 終盤の尺合わせに fade out を使った救済ロジックを検討する

## 新しいトークへ引き継ぐ時の要点

- backend は `librosa_hpss_candidate_grid` ベース
- BPM 精度は最近かなり改善したが、slow tempo の曲では 90 を 120/136/178 といった subdivision 側に誤るケースが残っている
- 音源トリムは解析だけでなく export にも反映済み
- target は 30 秒固定ではなく、trim 範囲の長さを優先する
- 次の主テーマは slow tempo 向け BPM 採択、UI 側の warning / progress / timeline 改善
- editor はスマホ前提の構成へ寄せてあるが、音源トリムのスマホ操作精度はまだ継続改善ポイント

## 問題の再発防止メモ

### 1. macOS の `._*` ファイルを入力に混ぜない

外付け SSD や macOS 環境では `input/videos/._xxxx.mp4` のようなメタデータファイルが混ざることがあります。  
これは実動画ではないため OpenCV / ffmpeg でエラーやノイズになります。

現状は backend 側で除外済みですが、素材確認時にも次を意識してください。

- `._*` は動画ではない
- `.DS_Store` も入力対象にしない

### 2. 動画切り出し後の形式差に注意

素材の解像度・fps・pixel format が混在すると、concat 後に静止や破綻が起きやすいです。  
現状は reencode 時に出力形式を揃えるよう修正済みです。

方針:

- mixed source のときは `export.reencode: true` を基本にする
- preview / final render ともに API 経由で返して browser 再生確認する

### 3. フロントはローカル絶対パスを使わない

frontend から `/Volumes/...` のような絶対パスを直接使わないでください。  
音源と生成動画は backend API 経由で取得する前提です。

使うべきもの:

- 音源: `GET /api/projects/{project_id}/music/file`
- 音源メタ: `GET /api/projects/{project_id}/music`
- 生成動画: `GET /api/projects/{project_id}/output/file`
- timeline: `GET /api/projects/{project_id}/timeline`

### 4. 自動編集・書き出しの待ち時間は長い前提で設計する

動画解析は軽くはなったものの、素材数が多いとまだ待ち時間があります。  
そのため UI は「処理中に何も起きていないように見えない」設計が必要です。

現時点の実装:

- backend が project state に段階と進捗率を書き込む
  - 音源解析中
  - 動画解析中
  - カット選定中
  - 書き出し中
  - 最終化中
- frontend は polling して表示する
- ただし ffmpeg の細かい内部進捗まではまだ追っていないので、長いステップ内では進み方が荒い

### 5. モバイル / LAN 利用では localhost 前提にしない

PC とスマホの両方から触る前提なら、frontend から `localhost:8000` を直接見に行かないようにする必要があります。

現状:

- frontend は `NEXT_PUBLIC_API_BASE_URL` 未設定時、`window.location.hostname:8000` を使う
- backend は `localhost` と private LAN origin を CORS 許可している

起動例:

```bash
# backend
source .venv/bin/activate
python -m uvicorn app.interfaces.api:app --reload --host 0.0.0.0 --port 8000

# frontend
cd frontend
npm run dev -- --hostname 0.0.0.0 --port 3000
```

別ネットワークやトンネルを使うときは、frontend 側に次を設定します。

```bash
NEXT_PUBLIC_API_BASE_URL=https://<backend-public-url>
```

### 6. 「出力が短い」は素材不足とは限らない

今の `actual_duration_sec < target_duration_sec` は、単純な素材不足だけでなく以下でも起こりえます。

- 自然終点推定が早く効きすぎる
- 4拍 block 制約で候補が減る
- reject 条件が厳しすぎる
- 終盤で尺合わせの救済ロジックが弱い

今後の改善候補:

- UI に `target` と `actual` の差分を明示
- `insufficient material` を backend warning として明確に返す
- 終盤は beat 厳守を少し緩め、映像・音声フェードで帳尻を合わせる

### 7. export の色味差は copy 優先だけでは吸収しきれない

スマホ動画や mixed source を混ぜると、素材ごとの color tag 差で一部の clip の色味が崩れることがあります。

現状:

- 安全側の export では再 encode 時に `bt709` / `yuv420p` を明示
- 最終段の BGM 付与でも必要に応じて再 encode する

それでも素材自体の metadata が極端に崩れている場合は完全には防げません。

### 8. slow tempo は BPM 数値だけで判断しない

最近の実検証では、`90 BPM` 前後の曲で `120 / 136 / 178` のような subdivision 側を採るケースがありました。  
このときは profile 選択よりも、BPM 候補の階層（half / double / subdivision）をどう扱うかが重要です。

現時点の認識:

- `balanced` と `strict` は通常曲ではどちらもそこそこ当たる
- 失敗曲では両方とも外れることがある
- そのため、次に改善すべき主対象は onset profile より BPM 採択ロジック

## ディレクトリ構成

```text
project_root/
  app/
    main.py
    config.py
    core/
      audio_analysis.py
      video_analysis.py
      scoring.py
      editor.py
      exporter.py
      engine.py
    interfaces/
      cli.py
    models/
      schemas.py
    utils/
      ffmpeg_utils.py
      file_utils.py
      logger.py
  config.yaml
  input/
    videos/
    music/
  output/
  debug/
  tests/
  requirements.txt
  README.md
```

## セットアップ（macOS優先）

### 1) Python 仮想環境

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
```

`librosa` が正しく入っていれば、音楽の実ビート解析を使います。実行ログに `dummy audio analysis` と出る場合は、まだダミー解析で動いています。

### 2) ffmpeg（推奨）

mp4 書き出しには `ffmpeg` が必要です（無い場合はダミー出力になります）。

```bash
brew install ffmpeg
```

## 入力の置き場所

- 動画素材: `input/videos/` に複数ファイル（`.mp4`, `.mov` など）
- 音楽: `input/music/` に1ファイル

デフォルトは `config.yaml` の `input_music_path: input/music/music.mp3` を参照します。  
ファイル名が違う場合は `config.yaml` を変えるか、CLIオプションで上書きできます。

## 実行方法（CLI）

```bash
python -m app.main render --config config.yaml --output-name edited.mp4
```

音楽/動画ディレクトリを上書きする例:

```bash
python -m app.main render --music input/music/my_song.mp3 --videos input/videos --output-name edited.mp4
```

YouTube URL から音源を取得する例:

```bash
python -m app.main fetch-music --url "https://www.youtube.com/watch?v=..." --output-name trip_song
```

YouTube URL を指定して、そのまま編集まで進める例:

```bash
python -m app.main render --music-url "https://www.youtube.com/watch?v=..." --output-name edited.mp4
```

音源の使う範囲を秒数で指定する例:

```bash
python -m app.main render --music-url "https://www.youtube.com/watch?v=..." --music-start 12.5 --music-end 38.0 --output-name edited.mp4
```

保存先:

- `downloads/music/trip_song_YYYYmmdd_HHMMSS.mp3`

デバッグ出力:

- 生成物: `output/YYYYmmdd_HHMMSS/edited_YYYYmmdd_HHMMSS.mp4`
  - `--output-name travel.mp4` の場合は `output/YYYYmmdd_HHMMSS/travel_YYYYmmdd_HHMMSS.mp4`
  - ffmpeg が無い場合は同じフォルダ内に `.txt` を出力
- 解析JSON: `debug/debug_YYYYmmdd_HHMMSS_microseconds.json`
- カット確認用テキスト: `debug/cut_report_YYYYmmdd_HHMMSS_microseconds.txt`
- UI/手動編集向け timeline: `output/YYYYmmdd_HHMMSS/*_timeline.json`

## FastAPI API

将来の UI 接続向けに、FastAPI の API も用意しています。  
動画編集ロジックは `app/services/` 配下に寄せ、API は service を呼ぶだけの構成です。

起動例:

```bash
source .venv/bin/activate
python -m uvicorn app.interfaces.api:app --reload --host 0.0.0.0 --port 8000
```

主なエンドポイント:

- `POST /api/projects`
  - 作業用 project を作成
- `POST /api/projects/{project_id}/music/fetch`
  - YouTube URL から音源取得
- `GET /api/projects/{project_id}/music`
  - 音源メタ情報を取得
- `GET /api/projects/{project_id}/music/file`
  - 保存済み音源ファイルを返す（現状は `m4a` 優先、実ファイル拡張子に応じて配信）
- `PATCH /api/projects/{project_id}/music-range`
  - 音源 start/end を設定
- `POST /api/projects/{project_id}/videos`
  - 動画素材を複数アップロード
- `GET /api/projects/{project_id}/videos`
  - project 内の素材一覧を取得
- `GET /api/projects/{project_id}/videos/{file_name}/file`
  - 素材動画ファイルを返す
- `POST /api/projects/{project_id}/auto-edit`
  - 自動編集を実行
- `GET /api/projects/{project_id}/output/file`
  - 最新生成 mp4 を返す
- `GET /api/projects/{project_id}/timeline`
  - 最新 timeline を取得
- `PUT /api/projects/{project_id}/timeline`
  - UI で編集した timeline を保存
- `POST /api/projects/{project_id}/timeline/render`
  - 保存済み timeline から再レンダリング

## Next.js frontend

frontend は `frontend/` 配下の Next.js app です。  
トップ / YouTube URL 入力 / 音源トリム / 素材アップロード / editor まで、モバイル前提の dark UI で一通りつながっています。

起動例:

```bash
cd frontend
npm install
npm run dev -- --hostname 0.0.0.0 --port 3000
```

主な画面:

- top
  - `いい感じVlogメーカー`
- music input
  - YouTube URL 入力と取得進捗
- music range
  - 音源トリム
- upload
  - 動画素材の追加 / アップロード進捗 / 次へ導線
- editor
  - preview / timeline / clip 差し替え / 縦横選択付き書き出し

editor の現状:

- 生成済み動画と timeline の再生ヘッドが同期する
- timeline の clip を選んで `差し替え` できる
- 差し替え候補はサムネイル付きで確認できる
- 新しい素材は editor 内の `+` から project library に追加できる
- 差し替えは pending 扱いで、timeline サムネイルだけ先に変わる
- `変更を反映` で保存済み timeline から再レンダリングする
- `書き出し` で縦長 / 横長を選び、そのままダウンロードできる

## 設定（config.yaml）

- `video.segment_seconds`: 動画の区間分割秒数
- `video.analysis_stride_seconds`: 分析窓を何秒ずつずらして評価するか
- `video.reject_edge_margin_sec`: 動画の冒頭末尾をどれだけ除外するか
- `scoring_weights`: 重み（将来改善しやすいように config 化）
- `editor.target_duration_sec`: 最終動画の最大目標尺
- `editor.target_duration_sec`: 最終動画の目標尺
- `editor.beats_per_cut`: 何拍ごとに素材を切り替えるか
- `editor.max_blocks_per_source`: 1素材で最大いくつの4拍ブロックをまとめて使うか
- `editor.end_hold_sec`: 最後のカットに足す余韻秒数
- `audio.trim_start_sec`: 音源の使用開始秒
- `audio.trim_end_sec`: 音源の使用終了秒
- `audio.min_suggested_end_sec`: 自然終点が短く出すぎるのを抑える下限
- `export.reencode`: `true` が安全側の標準。`false` は高速だが、素材によってはカットずれ・停止・黒画面が出やすい
- `export.audio_fade_out_sec`: 最後のBGMフェードアウト秒数
- `export.aspect_mode`: `horizontal` / `vertical`
- `export.output_fps`: 出力fps

## 開発メモ（将来のWeb化）

- CLI は `app/interfaces/cli.py` のみ
- コア処理は `app/core/*` に閉じているので、FastAPI から `app.core.engine.run_pipeline()` を呼ぶだけで流用できます
- YouTube 音源取得の本体処理は `app/core/music_fetcher.py`
- 将来 UI を作る場合は、まず `music_url`, `music_start_sec`, `music_end_sec`, `videos[]` を API に渡す形を想定している

## 今後の優先方針

優先度順:

1. 編集画面の preview 再生と timeline UI を backend API に完全接続する
2. `target_duration_sec` に対して `actual_duration_sec` が短い問題を詰める
3. 音源トリムUIと自動編集進捗UIを安定させる
4. 素材選別をさらに強化して、ハズレ素材を減らす
5. ビート同期の微ズレを詰める
6. YouTube 音源取得のキャッシュ、同一URL再利用、メタデータ整理を入れる

## 今後の開発方針

### backend

- backend は「UI が使う project state と file serving API」を揃える
- 編集ロジックは service / core に残し、API は薄く保つ
- timeline 編集は `timeline.json` を唯一の編集データ源として扱う

### frontend

- frontend はローカル path を使わず API のみ参照する
- まずは機能優先で UI を成立させる
- デザイン最適化は機能が一通り通ってから行う

### 編集体験

- 音源トリムは「再生しながら選ぶ」ことを最優先にする
- 自動編集は preview が必須
- timeline 上の clip 操作は段階的に追加する
  - まず表示
  - 次に選択
  - その後 in/out 編集

## 引き継ぎ

- 現在の実装状況と次の方針は [`docs/HANDOFF.md`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/docs/HANDOFF.md) にまとめています
- YouTube 音源取得の本体処理は [`app/core/music_fetcher.py`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/app/core/music_fetcher.py) にあります
