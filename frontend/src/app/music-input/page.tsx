'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import apiClient from '@/lib/api';

const STEP_LABELS: Record<string, string> = {
  preparing: '音源取得の準備をしています',
  validating: 'YouTube URL を確認しています',
  downloading: 'YouTube から音源を取得しています',
  processing: '音源ファイルを整えています',
  finalizing: '音源を保存しています',
  completed: '音源の保存が完了しました',
  failed: '音源取得に失敗しました',
};

export default function MusicInputPage() {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [progress, setProgress] = useState(0);
  const [step, setStep] = useState('準備待ち');
  const router = useRouter();
  const searchParams = useSearchParams();
  const pollTimerRef = useRef<number | null>(null);
  const existingProjectId = searchParams.get('projectId');

  const stopPolling = () => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  };

  useEffect(() => {
    return () => stopPolling();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim()) {
      setError('URLを入力してください');
      return;
    }

    setLoading(true);
    setError('');
    setProgress(4);
    setStep('プロジェクトを作成しています');

    try {
      const projectId = existingProjectId
        ? existingProjectId
        : (await apiClient.createProject({})).project.project_id;
      setProgress(8);
      setStep('音源取得を開始しています');

      const pollProject = async () => {
        try {
          const response = await apiClient.getProject(projectId);
          const status = response.project.music_fetch_status;
          const nextStep = response.project.music_fetch_message
            || (response.project.music_fetch_step ? STEP_LABELS[response.project.music_fetch_step] : '')
            || '音源取得を開始しています';
          if (status) {
            setStep(nextStep);
          }
          if (typeof response.project.music_fetch_progress === 'number') {
            setProgress(response.project.music_fetch_progress);
          }
        } catch {
          // Keep current UI state and let the main request surface the real error.
        }
      };

      await pollProject();
      pollTimerRef.current = window.setInterval(() => {
        void pollProject();
      }, 500);

      await apiClient.fetchMusic(projectId, { url });
      stopPolling();
      setProgress(100);
      setStep('音源の保存が完了しました');
      router.push(`/music-range?projectId=${projectId}`);
    } catch (err) {
      stopPolling();
      setError(err instanceof Error ? err.message : 'エラーが発生しました');
      setStep('音源取得に失敗しました');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#121212] text-white">
      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col px-3 py-3 lg:max-w-4xl">
        <div className="flex flex-1 flex-col rounded-[2.25rem] bg-[#171718] shadow-[0_24px_70px_rgba(0,0,0,0.4)]">
          <header className="flex items-center justify-between px-5 pt-5">
            <button
              type="button"
              onClick={() => router.push('/')}
              className="text-base font-medium text-white/90"
            >
              戻る
            </button>
            <button
              type="submit"
              form="music-input-form"
              disabled={loading || !url.trim()}
              className="rounded-full bg-white px-4 py-2 text-sm font-semibold text-slate-950 disabled:opacity-40"
            >
              {loading ? '取得中...' : '次へ'}
            </button>
          </header>

          <main className="flex flex-1 flex-col px-4 pb-5 pt-4">
            <div className="rounded-[1.75rem] bg-[#101011] p-5">
              <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Music</p>
              <h1 className="mt-3 text-2xl font-semibold">YouTube URL を入力</h1>
              <p className="mt-2 text-sm text-white/55">
                先に音源を取り込んで、次の画面で使う範囲を切ります。
              </p>

              <form id="music-input-form" onSubmit={handleSubmit} className="mt-6 space-y-4">
                <div className="space-y-2">
                  <label htmlFor="url" className="block text-sm font-medium text-white/80">
                    YouTube URL
                  </label>
                  <textarea
                    id="url"
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    placeholder="https://www.youtube.com/watch?v=..."
                    disabled={loading}
                    rows={4}
                    className="w-full rounded-2xl border border-white/10 bg-white/5 px-4 py-4 text-sm text-white placeholder:text-white/30 focus:border-white/20 focus:outline-none"
                  />
                </div>

                {error && (
                  <div className="rounded-2xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
                    {error}
                  </div>
                )}
              </form>

              {loading && (
                <div className="mt-5 rounded-[1.5rem] border border-white/10 bg-white/5 p-4">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-medium text-white/80">
                      {step}
                    </p>
                    <span className="text-sm text-white/55">{Math.floor(progress)}%</span>
                  </div>

                  <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-white/10">
                    <div
                      className="h-full rounded-full bg-[#f5ef63] transition-all duration-300"
                      style={{ width: `${progress}%` }}
                    />
                  </div>
                </div>
              )}
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
