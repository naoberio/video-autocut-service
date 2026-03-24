'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import apiClient from '@/lib/api';
import { ProjectState } from '@/types';
import AutoEditProgress from '@/components/AutoEditProgress';

function isDisallowedUploadFileName(fileName: string): boolean {
  return /^edited_\d{8}_\d{6}\.mp4$/i.test(fileName.trim());
}

export default function UploadPage() {
  const [project, setProject] = useState<ProjectState | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadCurrentIndex, setUploadCurrentIndex] = useState(0);
  const [showProgress, setShowProgress] = useState(false);
  const [error, setError] = useState('');
  const [uploadedFiles, setUploadedFiles] = useState<string[]>([]);
  const [showPickerNotice, setShowPickerNotice] = useState(false);
  const [openingPicker, setOpeningPicker] = useState(false);
  const [showAutoEditNotice, setShowAutoEditNotice] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const pollRef = useRef<number | null>(null);
  const searchParams = useSearchParams();
  const router = useRouter();

  const projectId = searchParams.get('projectId');
  const isReadyToProceed = uploadedFiles.length > 0 && files.length === 0;

  useEffect(() => {
    if (!projectId) {
      setError('プロジェクトIDが見つかりません');
      return;
    }
    void loadProject();
    pollRef.current = window.setInterval(() => {
      void loadProject();
    }, 1500);

    return () => {
      if (pollRef.current !== null) {
        window.clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [projectId]);

  useEffect(() => {
    const handleWindowFocus = () => {
      if (!uploading) {
        setOpeningPicker(false);
      }
    };

    window.addEventListener('focus', handleWindowFocus);
    return () => window.removeEventListener('focus', handleWindowFocus);
  }, [uploading]);

  useEffect(() => {
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible' && projectId) {
        void loadProject();
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    return () => document.removeEventListener('visibilitychange', handleVisibilityChange);
  }, [projectId]);

  const loadProject = async () => {
    try {
      const [response, videosResponse] = await Promise.all([
        apiClient.getProject(projectId!),
        apiClient.getProjectVideos(projectId!),
      ]);
      setProject(response.project);
      setUploadedFiles(videosResponse.videos.map((video) => video.file_name));

      if (response.project.export_status === 'running') {
        if (!showProgress) {
          setShowAutoEditNotice(true);
        }
        setShowProgress(true);
      } else if (response.project.export_status === 'completed' && response.project.latest_output_path) {
        router.replace(`/editor?projectId=${projectId!}`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'プロジェクトの読み込みに失敗しました');
    }
  };

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    setOpeningPicker(false);
    const selectedFiles = Array.from(e.target.files || []);
    if (selectedFiles.length === 0) {
      return;
    }
    const allowedFiles = selectedFiles.filter((file) => !isDisallowedUploadFileName(file.name));
    const blockedCount = selectedFiles.length - allowedFiles.length;
    if (blockedCount > 0) {
      setError('このアプリで書き出した動画は素材として追加できません');
    }
    if (allowedFiles.length === 0) {
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      return;
    }
    setFiles(allowedFiles);
    void handleUpload(allowedFiles);
  };

  const removeFile = (index: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const handleUpload = async (filesToUpload: File[] = files) => {
    if (!projectId || filesToUpload.length === 0) return;

    setUploading(true);
    setUploadProgress(0);
    setUploadCurrentIndex(0);
    setError('');
    try {
      for (let index = 0; index < filesToUpload.length; index += 1) {
        const file = filesToUpload[index];
        setUploadCurrentIndex(index + 1);
        const response = await apiClient.uploadVideos(projectId, [file]);
        setUploadedFiles((prev) => [...prev, ...response.files.map((f) => f.file_name)]);
        setUploadProgress(Math.round(((index + 1) / filesToUpload.length) * 100));
      }

      setFiles([]);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      await loadProject();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'アップロードに失敗しました');
    } finally {
      setUploading(false);
      setUploadCurrentIndex(0);
    }
  };

  const handleProgressComplete = () => {
    if (!projectId) {
      setShowProgress(false);
      setError('プロジェクトIDが見つかりません');
      return;
    }
    const nextUrl = `/editor?projectId=${projectId}`;
    router.push(nextUrl);
  };

  const handleProgressError = (message: string) => {
    setShowProgress(false);
    setError(message);
  };

  const handleUploadButtonClick = () => {
    if (uploadedFiles.length > 0 && files.length === 0) {
      setShowProgress(true);
      setShowAutoEditNotice(true);
      return;
    }

    if (files.length === 0) {
      setShowPickerNotice(true);
      return;
    }

    void handleUpload();
  };

  const handleOpenPicker = () => {
    setShowPickerNotice(false);
    setOpeningPicker(true);
    window.setTimeout(() => {
      fileInputRef.current?.click();
    }, 60);
  };

  if (!projectId) {
    return (
      <div className="min-h-screen bg-[#121212] px-4 py-12 text-white">
        <div className="mx-auto max-w-md rounded-[2rem] bg-[#171718] p-6 text-center">
          <h1 className="mb-3 text-xl font-semibold text-red-400">エラー</h1>
          <p className="text-sm text-white/70">プロジェクトIDが見つかりません</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#121212] text-white">
      {showPickerNotice && (
        <div className="fixed inset-0 z-40 flex items-end bg-black/60 p-4">
          <div className="mx-auto w-full max-w-md rounded-[1.75rem] bg-[#171718] p-5 shadow-[0_24px_70px_rgba(0,0,0,0.45)]">
            <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Notice</p>
            <h2 className="mt-3 text-xl font-semibold">動画ライブラリを開きます</h2>
            <p className="mt-3 text-sm leading-6 text-white/72">
              iPhoneでは、このあと10〜15秒ほど止まって見えることがあります。閉じずにそのまま待てば大丈夫です。
            </p>
            <div className="mt-5 flex gap-3">
              <button
                type="button"
                onClick={() => setShowPickerNotice(false)}
                className="flex-1 rounded-2xl bg-white/8 px-4 py-3 text-sm font-semibold text-white/82"
              >
                キャンセル
              </button>
              <button
                type="button"
                onClick={handleOpenPicker}
                className="flex-1 rounded-2xl bg-white px-4 py-3 text-sm font-semibold text-slate-950"
              >
                続ける
              </button>
            </div>
          </div>
        </div>
      )}

      {openingPicker && !uploading && (
        <div className="fixed inset-0 z-30 flex items-center justify-center bg-[#121212]/88 px-6">
          <div className="w-full max-w-sm rounded-[1.75rem] border border-white/10 bg-[#171718] px-5 py-6 text-center shadow-[0_24px_70px_rgba(0,0,0,0.45)]">
            <div className="mx-auto h-8 w-8 animate-spin rounded-full border-2 border-white/20 border-t-[#f5ef63]" />
            <p className="mt-4 text-base font-semibold text-white">動画ライブラリを開いています</p>
            <p className="mt-2 text-sm leading-6 text-white/60">
              少し固まって見えても、そのまま待ってください。
            </p>
          </div>
        </div>
      )}

      {showAutoEditNotice && showProgress && (
        <div className="fixed inset-0 z-40 flex items-end bg-black/60 p-4">
          <div className="mx-auto w-full max-w-md rounded-[1.75rem] bg-[#171718] p-5 shadow-[0_24px_70px_rgba(0,0,0,0.45)]">
            <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Auto Edit</p>
            <h2 className="mt-3 text-xl font-semibold">自動編集を進めています</h2>
            <p className="mt-3 text-sm leading-6 text-white/72">
              1〜2分くらいかかります。TikTokとか見ながら待っててください。
            </p>
            <button
              type="button"
              onClick={() => setShowAutoEditNotice(false)}
              className="mt-5 w-full rounded-2xl bg-white px-4 py-3 text-sm font-semibold text-slate-950"
            >
              OK
            </button>
          </div>
        </div>
      )}

      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col px-3 py-3 lg:max-w-4xl">
        <div className="flex min-h-0 flex-1 flex-col rounded-[2.25rem] bg-[#171718] shadow-[0_24px_70px_rgba(0,0,0,0.4)]">
          {showProgress ? (
            <div className="flex flex-1 flex-col">
              <header className="flex items-center justify-between px-5 pt-5">
                <button
                  type="button"
                  onClick={() => setShowProgress(false)}
                  className="text-base font-medium text-white/90"
                >
                  戻る
                </button>
                <div className="text-sm text-white/55">自動編集</div>
              </header>
              <main className="flex min-h-0 flex-1 flex-col px-4 pb-5 pt-4">
                <div className="flex-1 overflow-hidden rounded-[1.75rem] bg-[#101011]">
                  <AutoEditProgress
                    projectId={projectId}
                    onComplete={handleProgressComplete}
                    onError={handleProgressError}
                  />
                </div>
              </main>
            </div>
          ) : (
            <>
              <header className="flex items-center justify-between px-5 pt-5">
                <button
                  type="button"
                  onClick={() => router.push(`/music-range?projectId=${projectId}`)}
                  className="text-base font-medium text-white/90"
                >
                  戻る
                </button>
                <button
                  type="button"
                  onClick={() => setShowProgress(true)}
                  disabled={uploadedFiles.length === 0}
                  className="rounded-full bg-white px-4 py-2 text-sm font-semibold text-slate-950 disabled:opacity-40"
                >
                  次へ
                </button>
              </header>

              <main className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 pb-5 pt-4">
                {project && (
                  <div className="mb-4 rounded-[1.5rem] bg-[#101011] px-4 py-3">
                    <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Project</p>
                    <p className="mt-2 text-sm text-white/75">{project.project_id}</p>
                    <p className="mt-1 text-xs text-white/45">
                      音源範囲: {project.music_trim_start_sec || 0}秒 - {project.music_trim_end_sec || '終了まで'}秒
                    </p>
                  </div>
                )}

                <div className="rounded-[1.75rem] bg-[#101011] p-5">
                  <div>
                    <div>
                      <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Upload</p>
                      <h1 className="mt-3 text-2xl font-semibold">動画素材を追加</h1>
                    </div>
                    <div className="mt-3 rounded-2xl border border-amber-300/15 bg-amber-300/10 px-4 py-3">
                      <p className="text-xs leading-5 text-amber-100/85">
                        追加ボタンを押したあと止まります。10〜15秒くらい待ってください。
                      </p>
                    </div>
                  </div>

                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    accept="video/*"
                    onChange={handleFileSelect}
                    className="hidden"
                  />

                  <div className="mt-5 space-y-4">
                    {files.length > 0 && (
                      <div className="space-y-2">
                        <p className="text-sm font-medium text-white/80">選択中 ({files.length})</p>
                        {files.map((file, index) => (
                          <div key={`${file.name}_${index}`} className="flex items-center justify-between rounded-2xl bg-white/5 px-4 py-3">
                            <span className="truncate text-sm text-white/75">{file.name}</span>
                            <button
                              type="button"
                              onClick={() => removeFile(index)}
                              className="text-sm text-red-300"
                            >
                              削除
                            </button>
                          </div>
                        ))}
                      </div>
                    )}

                    {uploadedFiles.length > 0 && (
                      <div className="space-y-2">
                        <p className="text-sm font-medium text-white/80">アップロード済み ({uploadedFiles.length})</p>
                        {uploadedFiles.map((fileName, index) => (
                          <div key={`${fileName}_${index}`} className="rounded-2xl bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
                            {fileName}
                          </div>
                        ))}
                      </div>
                    )}

                    {error && (
                      <div className="rounded-2xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
                        {error}
                      </div>
                    )}

                    {uploading && files.length > 0 && (
                      <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-4">
                        <div className="flex items-center justify-between gap-3">
                          <p className="text-sm font-medium text-white/80">
                            動画をアップロードしています
                          </p>
                          <span className="text-sm text-white/55">
                            {uploadCurrentIndex}/{files.length}
                          </span>
                        </div>
                        <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-white/10">
                          <div
                            className="h-full rounded-full bg-[#f5ef63] transition-all duration-300"
                            style={{ width: `${uploadProgress}%` }}
                          />
                        </div>
                        <p className="mt-3 text-xs leading-5 text-white/45">
                          {files.length}本中 {uploadCurrentIndex}本目を処理しています。少し止まって見えてもそのまま待っててください。
                        </p>
                      </div>
                    )}

                    <button
                      type="button"
                      onClick={handleUploadButtonClick}
                      disabled={uploading}
                      className={`w-full rounded-2xl px-4 py-3 text-sm font-semibold disabled:opacity-40 ${
                        isReadyToProceed
                          ? 'border border-white bg-white text-slate-950 shadow-[0_0_0_1px_rgba(255,255,255,0.2)]'
                          : files.length > 0
                            ? 'border border-[#f5ef63] bg-[#f5ef63]/12 text-[#f5ef63] shadow-[0_0_0_1px_rgba(245,239,99,0.35)]'
                          : 'bg-[#2a2a2d] text-white'
                      }`}
                    >
                      {uploading
                        ? 'アップロード中...'
                        : isReadyToProceed
                          ? '次へ'
                          : files.length === 0
                            ? 'タップして素材を追加'
                            : 'アップロード'}
                    </button>
                  </div>
                </div>
              </main>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
