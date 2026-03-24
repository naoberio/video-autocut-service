'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import AudioTrimmer from '@/components/AudioTrimmer';

export default function MusicRangePage() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const projectId = searchParams.get('projectId');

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
      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col px-3 py-3 lg:max-w-4xl">
        <div className="flex flex-1 flex-col rounded-[2.25rem] bg-[#171718] shadow-[0_24px_70px_rgba(0,0,0,0.4)]">
          <header className="flex items-center justify-between px-5 pt-5">
            <button
              type="button"
              onClick={() => router.push('/music-input')}
              className="text-base font-medium text-white/90"
            >
              戻る
            </button>
            <div className="text-sm text-white/55">音源トリミング</div>
          </header>

          <main className="flex flex-1 flex-col px-4 pb-5 pt-4">
            <div className="mb-4 rounded-[1.5rem] bg-[#101011] px-4 py-3">
              <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Project</p>
              <p className="mt-2 text-sm text-white/75">{projectId}</p>
            </div>
            <div className="flex-1 overflow-hidden rounded-[1.75rem] bg-[#101011]">
              <AudioTrimmer projectId={projectId} />
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
