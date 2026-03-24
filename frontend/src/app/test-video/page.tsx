'use client';

import { useState } from 'react';
import apiClient from '@/lib/api';

export default function TestVideoPage() {
  const [projectId, setProjectId] = useState('');
  const [reloadKey, setReloadKey] = useState(0);

  const normalizedProjectId = projectId.trim();
  const outputUrl = normalizedProjectId
    ? `${apiClient.getOutputFileUrl(normalizedProjectId)}?t=${reloadKey}`
    : '';

  return (
    <div className="min-h-screen bg-gray-50 py-12 px-4">
      <div className="max-w-3xl mx-auto">
        <h1 className="text-2xl font-bold text-center mb-8">
          Output Preview テストページ
        </h1>

        <div className="bg-white p-6 rounded-lg shadow-sm mb-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              プロジェクトIDを入力してください
            </label>
            <input
              type="text"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              placeholder="例: proj_123456789"
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setReloadKey((prev) => prev + 1)}
              disabled={!normalizedProjectId}
              className="bg-blue-600 text-white px-4 py-2 rounded-md hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
            >
              preview を再読み込み
            </button>
            {normalizedProjectId && (
              <a
                href={outputUrl}
                target="_blank"
                rel="noreferrer"
                className="text-sm text-blue-700 underline"
              >
                output API を直接開く
              </a>
            )}
          </div>

          <p className="text-xs text-gray-500">
            自動編集実行後の projectId を入れると、backend の output API 経由で mp4 を直接再生します。
          </p>
        </div>

        {normalizedProjectId ? (
          <div className="bg-white p-6 rounded-lg shadow-sm space-y-4">
            <div className="aspect-video bg-black rounded-lg overflow-hidden">
              <video
                key={outputUrl}
                src={outputUrl}
                controls
                preload="metadata"
                className="w-full h-full"
              />
            </div>

            <div className="text-sm text-gray-600 break-all">
              <p>projectId: {normalizedProjectId}</p>
              <p>src: {outputUrl}</p>
            </div>
          </div>
        ) : (
          <div className="bg-white p-6 rounded-lg shadow-sm text-sm text-gray-500">
            projectId を入力すると preview を表示します。
          </div>
        )}
      </div>
    </div>
  );
}
