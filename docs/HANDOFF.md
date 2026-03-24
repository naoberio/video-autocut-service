# Handoff

最終更新: 2026-03-11

## プロジェクト概要

複数の旅行動画クリップと1本の音楽を入力し、ビートに合わせて自動でハイライト動画を生成する Python ベースの MVP。

現状は CLI ベースで、主な処理は以下です。

- 音楽解析
- 動画分割と特徴量抽出
- ハイライト候補のスコアリング
- beat ベースの編集決定
- ffmpeg による書き出し

## 現在の実装状態

### できていること

- `python -m app.main --config config.yaml --output-name xxx.mp4` で実行できる
- 出力は `output/YYYYmmdd_HHMMSS/` 配下に保存される
- デバッグ JSON を `debug/debug_*.json` に保存する
- カット確認用レポートを `debug/cut_report_*.txt` に保存する
- BGM を最終動画に載せる
- 4拍ごとのカット切り替えを基本ルールとしている
- 4拍 block を満たせる素材を優先する
- 同じ素材ファイルの再利用を抑える
- 必要なときは1素材で複数 block をまとめて担当できる
- onset peak で cut 境界を少し補正する
- 音楽の盛り上がりから自然な終点候補を推定する
- 最後のBGMはフェードアウトし、最後の動画カットに少し余韻を足す
- `render --music-url` で YouTube URL からダウンロードしてそのまま編集できる
- `--music-start` / `--music-end` で音源使用範囲を秒数指定できる

### 現在の主要仕様

- 分析窓:
  - `video.segment_seconds`: 1.0
  - `video.analysis_stride_seconds`: 0.5
- 編集単位:
  - `editor.beats_per_cut`: 4
- 長尺化用:
  - `editor.max_blocks_per_source`: 2
- 終了演出:
  - `editor.end_hold_sec`: 0.35
  - `export.audio_fade_out_sec`: 1.25
- 音源範囲指定:
  - `audio.trim_start_sec`
  - `audio.trim_end_sec`
- 出力:
  - `export.reencode: true`

### 既知の挙動

- ビートの一致感は以前より改善しているが、完全ではない
- ハズレ素材は減ってきている
- 8拍相当まで伸ばした素材は現時点では自然に見える
- 出力尺は以前より伸び、約28秒前後まで出るケースがある
- 自然終点推定はまだ近似で、曲によっては早く終わりすぎる
- UI が無いので、現時点では `music_start/end` は CLI から秒数指定する

## 最近追加した主な変更

- Pydantic の debug JSON 保存クラッシュを修正
- CLI の `render` 付き/無し両対応
- 出力動画に BGM を付与
- 出力先を日時フォルダへ変更
- 同一区間の重複利用を防止
- 4拍ごとの planned cut を導入
- 4拍 block を満たす素材優先へ変更
- カット確認レポート `cut_report_*.txt` を追加
- onset peak による cut 境界微調整を追加
- `near_clip_edge` による素材除外を追加
- 1素材で複数 block をまとめて使えるように変更
- YouTube 音源取得を `app/core/music_fetcher.py` に集約
- `render --music-url` を追加
- `music-start` / `music-end` を追加
- 自然終点候補の推定と終端フェードアウトを追加

## 重要ファイル

- [`app/core/audio_analysis.py`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/app/core/audio_analysis.py)
  - beat / onset peak / excitement の解析
- [`app/core/video_analysis.py`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/app/core/video_analysis.py)
  - 動画分割と特徴量抽出、reject 判定
- [`app/core/editor.py`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/app/core/editor.py)
  - 4拍 block 生成、素材選択、長尺化ロジック、終端の余韻処理
- [`app/core/exporter.py`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/app/core/exporter.py)
  - cut / concat / BGM 付与 / BGM フェードアウト
- [`app/core/music_fetcher.py`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/app/core/music_fetcher.py)
  - YouTube URL から音源を取得する本体処理
- [`app/core/engine.py`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/app/core/engine.py)
  - パイプライン全体と debug/report 保存
- [`config.yaml`](/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service/config.yaml)
  - 現在の挙動を変える主要設定

## デバッグ時にまず見るもの

### 1. カットレポート

最新レポートを見る:

```bash
cat "$(ls -t debug/cut_report_*.txt | head -n 1)"
```

特に見るセクション:

- `[beat_times]`
- `[onset_peak_times]`
- `[planned_cuts]`
- `[selected_segments]`
- `audio_backend`
- `output`

### 2. 実行コマンド

```bash
cd "/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service"
source .venv/bin/activate
python -m app.main render --config config.yaml --output-name test.mp4
```

## 次の実装候補

優先度順:

1. UI から `music_start/end` を指定できる形に接続する
2. 素材選別をさらに強くする
3. ビート同期の微ズレを詰める
4. 自然終点推定を改善する
5. YouTube 音源取得のキャッシュ・再利用を追加する

### 直近で合意している方向

- もっと長尺にしたい
- ハズレ素材はさらに減らしたい
- UI では YouTube URL と音源使用範囲をユーザー入力できるようにしたい

## YouTube URL 対応の方向性メモ

初期版を実装済み。

- コマンド:
  - `python -m app.main fetch-music --url "..." --output-name trip_song`
  - `python -m app.main render --music-url "..." --output-name edited.mp4`
  - `python -m app.main render --music-url "..." --music-start 12.5 --music-end 38.0 --output-name edited.mp4`
- 本体処理:
  - CLI から直接実装せず、`app/core/music_fetcher.py` を呼ぶ構成
- 依存:
  - `yt-dlp`
  - `ffmpeg`
- 保存先:
  - `downloads/music/trip_song_YYYYmmdd_HHMMSS.mp3`

現時点の制約:

- `render --music-url` で一発実行できる
- 音源の使用範囲は `--music-start` / `--music-end` で指定可能
- まだ URL キャッシュや既存ダウンロード再利用は無い
- キャッシュ管理や同一URL再利用は未実装
- 実ダウンロード検証にはネットワークと `yt-dlp` の導入が必要

## 次のAI向けの具体的な着手候補

### もし UI に着手するなら

- YouTube URL 入力欄
- 音源の start/end を選ぶスライダー
- 複数動画アップロード
- `music_url`, `music_start_sec`, `music_end_sec`, `videos[]` を受けて `render` 相当を呼ぶ API

### もし品質改善に着手するなら

- `video_analysis.py` の reject 条件を増やす
- 手ブレ・静止しすぎ・極端な露出不良をより強く落とす
- 使われた素材の傾向を `cut_report` から見て重みを再調整する

### もし音楽終端改善に着手するなら

- `audio_analysis.py` の `suggested_end_sec` 推定を改善
- 最低尺の導入、または探索レンジ制限
- ユーザー指定 `music_start/end` がある場合は自動終点推定よりそちらを優先

## 注意点

- 今の Codex 実行環境では `librosa` や `opencv` が未導入のことがあるが、ユーザーの `.venv` 側では導入済みの前提で進めている
- `pytest` ランナーは環境依存で不安定だったため、軽い確認は Python 直接実行でも行っている
- `output/` と `debug/` には過去実行の生成物が残る
