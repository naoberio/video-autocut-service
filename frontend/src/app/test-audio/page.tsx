'use client';

import { useState } from 'react';
import AudioTrimmer from '@/components/AudioTrimmer';

export default function TestAudioPage() {
  const [projectId, setProjectId] = useState('');

  return (
    <div className="min-h-screen bg-gray-50 py-12 px-4">
      <div className="max-w-2xl mx-auto">
        <h1 className="text-2xl font-bold text-center mb-8">
          AudioTrimmer テストページ
        </h1>

        <div className="bg-white p-6 rounded-lg shadow-sm mb-6">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            プロジェクトIDを入力してください
          </label>
          <div className="flex space-x-2">
            <input
              type="text"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              placeholder="例: proj_123456789"
              className="flex-1 px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <p className="text-xs text-gray-500 mt-2">
            music-inputページからプロジェクトを作成して、そのIDをここに入力してください
          </p>
        </div>

        {projectId && (
          <div className="bg-white rounded-lg shadow-sm">
            <AudioTrimmer projectId={projectId} />
          </div>
        )}
      </div>
    </div>
  );
}
