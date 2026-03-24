'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import apiClient from '@/lib/api';

const FEATURES = [
  'YouTube音源の取り込み',
  '音源範囲の選択',
  '複数動画素材のアップロード',
  '自動編集とタイムライン編集',
];

export default function Home() {
  const router = useRouter();
  const [creatingProject, setCreatingProject] = useState(false);

  const handleStart = async () => {
    if (creatingProject) {
      return;
    }

    setCreatingProject(true);
    try {
      const response = await apiClient.createProject({});
      router.push(`/music-input?projectId=${response.project.project_id}`);
    } catch {
      router.push('/music-input');
    } finally {
      setCreatingProject(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#121212] text-white">
      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col px-3 py-3 lg:max-w-4xl">
        <div className="flex flex-1 flex-col rounded-[2.25rem] bg-[#171718] shadow-[0_24px_70px_rgba(0,0,0,0.4)]">
          <header className="flex items-center justify-end px-5 pt-5">
            <button
              type="button"
              onClick={() => void handleStart()}
              disabled={creatingProject}
              className="rounded-full bg-white px-4 py-2 text-sm font-semibold text-slate-950"
            >
              {creatingProject ? '準備中...' : '開始'}
            </button>
          </header>

          <main className="flex flex-1 flex-col px-4 pb-6 pt-4">
            <section className="rounded-[1.75rem] bg-[#101011] p-6">
              <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Video Autocut</p>
              <h1 className="mt-4 whitespace-nowrap text-[1.7rem] font-semibold leading-tight">
                いい感じVlogメーカー
              </h1>
              <p className="mt-4 text-sm leading-6 text-white/60">
                動画素材をつなげて、いい感じのVlogに仕上げます。
              </p>
            </section>

            <section className="mt-4 rounded-[1.75rem] bg-[#101011] p-5">
              <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Flow</p>
              <div className="mt-4 space-y-3">
                {FEATURES.map((feature, index) => (
                  <div
                    key={feature}
                    className="flex items-center gap-3 rounded-2xl bg-white/5 px-4 py-3"
                  >
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-white text-sm font-semibold text-slate-950">
                      {index + 1}
                    </div>
                    <p className="text-sm text-white/80">{feature}</p>
                  </div>
                ))}
              </div>
            </section>

            <div className="mt-auto pt-4">
              <button
                type="button"
                onClick={() => void handleStart()}
                disabled={creatingProject}
                className="w-full rounded-[1.75rem] bg-[#ff5f7c] px-6 py-4 text-base font-semibold text-white"
              >
                {creatingProject ? '準備中...' : '開始する'}
              </button>
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
