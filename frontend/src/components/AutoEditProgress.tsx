'use client';

import { useEffect, useRef, useState } from 'react';
import apiClient from '@/lib/api';

interface AutoEditProgressProps {
  onComplete: () => void;
  onError: (error: string) => void;
  projectId: string;
}

interface StepConfig {
  label: string;
}

const STEPS: StepConfig[] = [
  { label: '音源を解析しています' },
  { label: '動画素材を解析しています' },
  { label: 'カットを選定しています' },
  { label: '動画を書き出しています' },
  { label: 'プレビューを準備しています' },
  { label: '結果を保存しています' },
];

function stepToIndex(step?: string | null): number {
  switch (step) {
    case 'audio_analysis':
      return 0;
    case 'video_loading':
    case 'video_analysis':
      return 1;
    case 'timeline_selection':
      return 2;
    case 'exporting':
    case 'cutting':
    case 'concatenating':
    case 'muxing':
      return 3;
    case 'preview_preparing':
      return 4;
    case 'finalizing':
    case 'completed':
      return 5;
    default:
      return 0;
  }
}

export default function AutoEditProgress({ onComplete, onError, projectId }: AutoEditProgressProps) {
  const [progress, setProgress] = useState(0);
  const [currentStep, setCurrentStep] = useState(0);
  const [isComplete, setIsComplete] = useState(false);
  const [isError, setIsError] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [statusMessage, setStatusMessage] = useState(STEPS[0].label);
  const hasStartedRef = useRef(false);
  const pollRef = useRef<number | null>(null);
  const syncStatusRef = useRef<(() => Promise<void>) | null>(null);
  const completionHandledRef = useRef(false);

  // Start auto-edit when component mounts
  useEffect(() => {
    if (hasStartedRef.current) {
      return;
    }
    hasStartedRef.current = true;

    const startAutoEdit = async () => {
      try {
        const syncProjectStatus = async () => {
          const projectResponse = await apiClient.getProject(projectId);
          const nextProject = projectResponse.project;
          setProgress(nextProject.export_progress ?? 0);
          setCurrentStep(stepToIndex(nextProject.export_step));
          setStatusMessage(nextProject.export_message || STEPS[stepToIndex(nextProject.export_step)].label);

          if (nextProject.export_status === 'completed' && !completionHandledRef.current) {
            completionHandledRef.current = true;
            setIsComplete(true);
            setProgress(100);
            setStatusMessage('プレビューを準備しています');
            if (pollRef.current !== null) {
              window.clearInterval(pollRef.current);
              pollRef.current = null;
            }
            const previewUrl = nextProject.latest_preview_path
              ? apiClient.getPreviewFileUrl(projectId)
              : apiClient.getOutputFileUrl(projectId);
            fetch(previewUrl, { cache: 'force-cache' })
              .then(async (response) => {
                if (response.ok) {
                  await response.blob();
                }
              })
              .catch(() => {
                // Warm cache is best-effort only.
              })
              .finally(() => {
                setTimeout(() => onComplete(), 250);
              });
          }

          if (nextProject.export_status === 'failed') {
            const message = nextProject.export_message || '自動編集に失敗しました';
            setIsError(true);
            setErrorMessage(message);
            if (pollRef.current !== null) {
              window.clearInterval(pollRef.current);
              pollRef.current = null;
            }
            onError(message);
          }

          return nextProject;
        };

        syncStatusRef.current = async () => {
          await syncProjectStatus();
        };

        const currentProject = await syncProjectStatus();
        pollRef.current = window.setInterval(() => {
          syncProjectStatus().catch(() => {
            // wait for the main request to resolve/fail
          });
        }, 1000);

        if (currentProject?.export_status !== 'running') {
          await apiClient.runAutoEdit(projectId, {});
        }
        await syncProjectStatus();
      } catch (error) {
        const message = error instanceof Error ? error.message : '自動編集に失敗しました';
        setIsError(true);
        setErrorMessage(message);
        if (pollRef.current !== null) {
          window.clearInterval(pollRef.current);
          pollRef.current = null;
        }
        onError(message);
      }
    };

    startAutoEdit();
    return () => {
      syncStatusRef.current = null;
      if (pollRef.current !== null) {
        window.clearInterval(pollRef.current);
      }
    };
  }, [onComplete, onError, projectId]);

  useEffect(() => {
    const handleResume = () => {
      if (document.visibilityState === 'hidden') {
        return;
      }
      syncStatusRef.current?.().catch(() => {
        // keep the current UI state if the immediate refresh fails
      });
    };

    window.addEventListener('focus', handleResume);
    document.addEventListener('visibilitychange', handleResume);

    return () => {
      window.removeEventListener('focus', handleResume);
      document.removeEventListener('visibilitychange', handleResume);
    };
  }, []);

  const getCurrentStepLabel = () => {
    if (isComplete) return '完了';
    if (isError) return 'エラー';
    return statusMessage;
  };

  const getProgressColor = () => {
    if (isError) return 'bg-red-600';
    if (isComplete) return 'bg-green-600';
    return 'bg-blue-600';
  };

  return (
    <div className="space-y-6 p-8 text-white">
      {/* Header */}
      <div className="text-center">
        <h2 className="text-2xl font-semibold mb-2">自動編集を実行中</h2>
        <p className="text-white/60">
          {isComplete ? '編集が完了しました' : 
           isError ? '編集中にエラーが発生しました' : 
           '音源と動画素材を使って自動編集を行っています'}
        </p>
        {!isComplete && !isError && (
          <p className="mt-2 text-xs text-white/45">
            1分くらいの音源だと、1〜2分かかります。ちょっとだけ待ってて。
          </p>
        )}
      </div>

      {/* Progress Bar */}
      <div className="space-y-4">
        <div className="flex justify-between items-center">
          <span className="text-sm font-medium text-white/70">
            {getCurrentStepLabel()}
          </span>
          <span className="text-sm font-medium text-white/70">
            {Math.floor(progress)}%
          </span>
        </div>
        
        <div className="h-3 w-full overflow-hidden rounded-full bg-white/10">
          <div
            className={`h-full transition-all duration-300 ease-out ${getProgressColor()}`}
            style={{ width: `${progress}%` }}
          />
        </div>
      </div>

      {/* Step Indicators */}
      <div className="space-y-2">
        <p className="mb-3 text-sm text-white/55">処理ステップ:</p>
        <div className="space-y-1">
          {STEPS.map((step, index) => (
            <div
              key={index}
              className={`flex items-center space-x-2 text-sm ${
                index < currentStep ? 'text-green-600' :
                index === currentStep && !isComplete && !isError ? 'text-blue-600 font-medium' :
                'text-white/35'
              }`}
            >
              <div className={`w-2 h-2 rounded-full ${
                index < currentStep ? 'bg-green-600' :
                index === currentStep && !isComplete && !isError ? 'bg-blue-600' :
                'bg-white/20'
              }`} />
              <span>{step.label}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Error State */}
      {isError && (
        <div className="rounded-2xl border border-red-500/30 bg-red-500/10 p-4">
          <p className="text-sm text-red-200">{errorMessage}</p>
        </div>
      )}

      {/* Complete State */}
      {isComplete && (
        <div className="rounded-2xl border border-green-500/30 bg-green-500/10 p-4">
          <p className="text-sm text-green-200">自動編集が正常に完了しました。まもなく編集画面に移動します...</p>
        </div>
      )}

      {/* Loading Animation */}
      {!isComplete && !isError && (
        <div className="flex justify-center">
          <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-blue-600"></div>
        </div>
      )}
    </div>
  );
}
