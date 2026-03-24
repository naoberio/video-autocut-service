'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import apiClient from '@/lib/api';
import {
  ProjectState,
  ProjectVideoAsset,
  TimelineClip,
  TimelineSchema,
} from '@/types';

function formatTime(seconds: number): string {
  const safeSeconds = Number.isFinite(seconds) ? Math.max(0, seconds) : 0;
  const mins = Math.floor(safeSeconds / 60);
  const secs = Math.floor(safeSeconds % 60);
  return `${mins}:${secs.toString().padStart(2, '0')}`;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

function buildReplacementClip(
  clip: TimelineClip,
  asset: ProjectVideoAsset,
  sourceStartSec?: number,
): TimelineClip {
  const nextDuration = clip.duration_sec;
  const assetDuration = asset.duration_sec ?? nextDuration;
  const maxStart = Math.max(0, assetDuration - nextDuration);
  const requestedStart = sourceStartSec ?? clip.source_start_sec;
  const nextStart = Math.min(Math.max(0, requestedStart), maxStart);
  const nextEnd = nextStart + nextDuration;

  return {
    ...clip,
    source_segment_id: `${asset.file_name}_${Math.round(nextStart * 1000)}_${Math.round(nextEnd * 1000)}`,
    source_path: asset.path,
    source_start_sec: nextStart,
    source_end_sec: nextEnd,
    source_duration_sec: assetDuration,
    auto_selected: false,
  };
}

function isClipReplacementChanged(baseClip: TimelineClip, nextClip: TimelineClip): boolean {
  return (
    baseClip.source_path !== nextClip.source_path
    || baseClip.source_start_sec !== nextClip.source_start_sec
    || baseClip.source_end_sec !== nextClip.source_end_sec
    || baseClip.source_segment_id !== nextClip.source_segment_id
  );
}

type AssetSheetMode = 'root' | 'existing' | 'trim';
type ExportAspectMode = 'horizontal' | 'vertical';

const EXPORT_STEPS = [
  '変更内容を保存しています',
  '動画を書き出しています',
  'プレビューを準備しています',
  '保存を開始しています',
];

function exportStepToIndex(step?: string | null): number {
  switch (step) {
    case 'cutting':
    case 'concatenating':
    case 'muxing':
      return 1;
    case 'preview_preparing':
      return 2;
    case 'finalizing':
    case 'completed':
      return 3;
    case 'preparing':
    default:
      return 0;
  }
}

export default function EditorPage() {
  const [project, setProject] = useState<ProjectState | null>(null);
  const [timeline, setTimeline] = useState<TimelineSchema | null>(null);
  const [videoAssets, setVideoAssets] = useState<ProjectVideoAsset[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [previewError, setPreviewError] = useState('');
  const [previewBlobUrl, setPreviewBlobUrl] = useState('');
  const [previewReloadKey, setPreviewReloadKey] = useState(0);
  const [currentTime, setCurrentTime] = useState(0);
  const [videoDuration, setVideoDuration] = useState(0);
  const [isVideoPaused, setIsVideoPaused] = useState(true);
  const [selectedClipId, setSelectedClipId] = useState<string | null>(null);
  const [pendingTimeline, setPendingTimeline] = useState<TimelineSchema | null>(null);
  const [pendingAssetByClipId, setPendingAssetByClipId] = useState<Record<string, ProjectVideoAsset>>({});
  const [isApplyingChanges, setIsApplyingChanges] = useState(false);
  const [applyProgress, setApplyProgress] = useState(0);
  const [applyMessage, setApplyMessage] = useState('変更内容を保存しています');
  const [applyStepIndex, setApplyStepIndex] = useState(0);
  const [isExportSheetOpen, setIsExportSheetOpen] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [exportAspectMode, setExportAspectMode] = useState<ExportAspectMode>('vertical');
  const [exportMusicVolume, setExportMusicVolume] = useState(1);
  const [hasExportedPreview, setHasExportedPreview] = useState(false);
  const [exportProgress, setExportProgress] = useState(0);
  const [exportStepIndex, setExportStepIndex] = useState(0);
  const [exportMessage, setExportMessage] = useState(EXPORT_STEPS[0]);
  const [isUploadingAssets, setIsUploadingAssets] = useState(false);
  const [isAssetSheetOpen, setIsAssetSheetOpen] = useState(false);
  const [assetSheetMode, setAssetSheetMode] = useState<AssetSheetMode>('root');
  const [trimAsset, setTrimAsset] = useState<ProjectVideoAsset | null>(null);
  const [trimStartSec, setTrimStartSec] = useState(0);
  const [isDraggingTrimRange, setIsDraggingTrimRange] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const assetInputRef = useRef<HTMLInputElement | null>(null);
  const trimPreviewRef = useRef<HTMLVideoElement | null>(null);
  const trimTimelineRef = useRef<HTMLDivElement | null>(null);
  const timelineScrollRef = useRef<HTMLDivElement | null>(null);
  const exportPollRef = useRef<number | null>(null);
  const previewBlobRef = useRef<string | null>(null);
  const searchParams = useSearchParams();
  const router = useRouter();

  const projectId = searchParams.get('projectId');

  const refreshVideoAssets = async (targetProjectId: string) => {
    const videosResponse = await apiClient.getProjectVideos(targetProjectId);
    setVideoAssets(videosResponse.videos);
    return videosResponse.videos;
  };

  useEffect(() => {
    if (!projectId) {
      setError('プロジェクトIDが見つかりません');
      setLoading(false);
      return;
    }

    const loadEditorData = async () => {
      try {
        const [timelineResponse] = await Promise.all([
          apiClient.getTimeline(projectId),
          refreshVideoAssets(projectId),
        ]);
        setProject(timelineResponse.project);
        setTimeline(timelineResponse.timeline);
        setPendingTimeline(timelineResponse.timeline);
        setPendingAssetByClipId({});
        setExportMusicVolume(timelineResponse.project.music_volume ?? 1);
      } catch (err) {
        setError(err instanceof Error ? err.message : '編集画面の読み込みに失敗しました');
      } finally {
        setLoading(false);
      }
    };

    loadEditorData();
  }, [projectId]);

  useEffect(() => {
    if (!pendingTimeline || pendingTimeline.clips.length === 0) {
      setSelectedClipId(null);
      return;
    }

    const stillExists = selectedClipId && pendingTimeline.clips.some((clip) => clip.clip_id === selectedClipId);
    if (!stillExists) {
      setSelectedClipId(pendingTimeline.clips[0].clip_id);
    }
  }, [pendingTimeline, selectedClipId]);

  useEffect(() => () => {
    if (exportPollRef.current !== null) {
      window.clearInterval(exportPollRef.current);
    }
    if (previewBlobRef.current) {
      URL.revokeObjectURL(previewBlobRef.current);
      previewBlobRef.current = null;
    }
  }, []);

  const basePreviewUrl = projectId && project?.latest_preview_path
    ? apiClient.getPreviewFileUrl(projectId)
    : (projectId ? apiClient.getOutputFileUrl(projectId) : '');
  const previewUrl = basePreviewUrl
    ? `${basePreviewUrl}${basePreviewUrl.includes('?') ? '&' : '?'}t=${previewReloadKey}`
    : '';
  const previewSourceUrl = previewBlobUrl || previewUrl;
  const canAttemptPreview = Boolean(projectId);

  const activeTimeline = pendingTimeline ?? timeline;
  const timelineDuration = activeTimeline?.actual_duration_sec || timeline?.actual_duration_sec || videoDuration || 0;
  const previewDuration = videoDuration || timelineDuration;
  const playheadPercent = timelineDuration > 0
    ? Math.min(100, (currentTime / timelineDuration) * 100)
    : 0;
  const selectedClip = activeTimeline?.clips.find((clip) => clip.clip_id === selectedClipId) ?? null;
  const originalClipById = useMemo(() => {
    const clips = timeline?.clips ?? [];
    return new Map(clips.map((clip) => [clip.clip_id, clip] as const));
  }, [timeline]);

  const changedClipIds = useMemo(() => {
    if (!activeTimeline) return new Set<string>();
    const nextChangedClipIds = new Set<string>();

    activeTimeline.clips.forEach((clip) => {
      const originalClip = originalClipById.get(clip.clip_id);
      if (originalClip && isClipReplacementChanged(originalClip, clip)) {
        nextChangedClipIds.add(clip.clip_id);
      }
    });

    return nextChangedClipIds;
  }, [activeTimeline, originalClipById]);

  const hasPendingChanges = changedClipIds.size > 0;
  const selectedClipHasPendingChange = selectedClip ? changedClipIds.has(selectedClip.clip_id) : false;
  const trimMaxStartSec = trimAsset && selectedClip
    ? Math.max(0, (trimAsset.duration_sec ?? 0) - selectedClip.duration_sec)
    : 0;
  const trimPreviewEndSec = selectedClip ? trimStartSec + selectedClip.duration_sec : trimStartSec;
  const trimAssetDurationSec = trimAsset?.duration_sec ?? 0;
  const trimStartPercent = trimAssetDurationSec > 0 ? (trimStartSec / trimAssetDurationSec) * 100 : 0;
  const trimEndPercent = trimAssetDurationSec > 0 ? (trimPreviewEndSec / trimAssetDurationSec) * 100 : 0;

  const pendingTimelineWithAssets = useMemo(() => {
    if (!activeTimeline) return [];
    return activeTimeline.clips.map((clip) => ({
      clip,
      pendingAsset: changedClipIds.has(clip.clip_id) ? pendingAssetByClipId[clip.clip_id] ?? null : null,
    }));
  }, [activeTimeline, changedClipIds, pendingAssetByClipId]);

  const videoAssetByPath = useMemo(() => {
    const entries = videoAssets.map((asset) => [asset.path, asset] as const);
    return new Map(entries);
  }, [videoAssets]);

  useEffect(() => {
    if (!basePreviewUrl || (!project?.latest_preview_path && !project?.latest_output_path)) {
      setPreviewBlobUrl('');
      return;
    }

    const controller = new AbortController();
    const fetchPreviewBlob = async () => {
      try {
        const response = await fetch(previewUrl, {
          signal: controller.signal,
          cache: 'force-cache',
        });
        if (!response.ok) {
          return;
        }
        const blob = await response.blob();
        if (controller.signal.aborted) {
          return;
        }
        if (previewBlobRef.current) {
          URL.revokeObjectURL(previewBlobRef.current);
        }
        const objectUrl = URL.createObjectURL(blob);
        previewBlobRef.current = objectUrl;
        setPreviewBlobUrl(objectUrl);
      } catch {
        if (!controller.signal.aborted) {
          setPreviewBlobUrl('');
        }
      }
    };

    void fetchPreviewBlob();

    return () => {
      controller.abort();
    };
  }, [basePreviewUrl, previewUrl, project?.latest_output_path, project?.latest_preview_path]);

  useEffect(() => {
    if (!videoRef.current || !previewSourceUrl) {
      return;
    }
    videoRef.current.load();
  }, [previewSourceUrl]);

  const seekPreview = (nextTime: number) => {
    if (!videoRef.current || previewDuration <= 0) return;
    const clamped = Math.min(Math.max(nextTime, 0), previewDuration);
    videoRef.current.currentTime = clamped;
    setCurrentTime(clamped);
  };

  const syncTrimPreviewFrame = (nextStart: number) => {
    if (!trimPreviewRef.current) return;
    trimPreviewRef.current.pause();
    trimPreviewRef.current.currentTime = nextStart;
  };

  const togglePlayback = async () => {
    if (!videoRef.current) return;
    if (videoRef.current.paused) {
      await videoRef.current.play();
      setIsVideoPaused(false);
      return;
    }
    videoRef.current.pause();
    setIsVideoPaused(true);
  };

  const seekBySeconds = (deltaSeconds: number) => {
    seekPreview(currentTime + deltaSeconds);
  };

  const handleTimelineClick = (event: React.MouseEvent<HTMLDivElement>) => {
    if (timelineDuration <= 0 || !timelineScrollRef.current) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const localX = event.clientX - rect.left + timelineScrollRef.current.scrollLeft;
    const ratio = localX / timelineScrollRef.current.scrollWidth;
    seekPreview(ratio * timelineDuration);
  };

  const handleSelectClip = (clip: TimelineClip) => {
    setSelectedClipId(clip.clip_id);
    seekPreview(clip.timeline_start_sec);
  };

  const openAssetSheet = () => {
    if (!selectedClip) return;
    setAssetSheetMode('root');
    setTrimAsset(null);
    setTrimStartSec(0);
    setIsAssetSheetOpen(true);
  };

  const openTrimSheet = (asset: ProjectVideoAsset) => {
    if (!selectedClip) return;
    const assetDuration = asset.duration_sec ?? 0;
    const maxStart = Math.max(0, assetDuration - selectedClip.duration_sec);
    const initialStart = Math.min(Math.max(0, selectedClip.source_start_sec), maxStart);
    setTrimAsset(asset);
    setTrimStartSec(initialStart);
    setAssetSheetMode('trim');
  };

  const updateTrimFromPointer = (clientX: number) => {
    if (!trimTimelineRef.current || !selectedClip || trimAssetDurationSec <= 0) return;
    const rect = trimTimelineRef.current.getBoundingClientRect();
    const pointerRatio = clamp((clientX - rect.left) / rect.width, 0, 1);
    const desiredCenterSec = pointerRatio * trimAssetDurationSec;
    const nextStart = clamp(desiredCenterSec - (selectedClip.duration_sec / 2), 0, trimMaxStartSec);
    setTrimStartSec(nextStart);
    syncTrimPreviewFrame(nextStart);
  };

  useEffect(() => {
    if (!isDraggingTrimRange) return;

    const handlePointerMove = (event: PointerEvent) => {
      updateTrimFromPointer(event.clientX);
    };
    const handlePointerUp = () => {
      setIsDraggingTrimRange(false);
    };

    document.addEventListener('pointermove', handlePointerMove);
    document.addEventListener('pointerup', handlePointerUp);

    return () => {
      document.removeEventListener('pointermove', handlePointerMove);
      document.removeEventListener('pointerup', handlePointerUp);
    };
  }, [isDraggingTrimRange, trimAssetDurationSec, trimMaxStartSec, selectedClip]);

  useEffect(() => {
    syncTrimPreviewFrame(trimStartSec);
  }, [trimStartSec]);

  useEffect(() => {
    const video = trimPreviewRef.current;
    if (!video || !selectedClip) return;

    const handleTimeUpdate = () => {
      if (video.currentTime >= trimPreviewEndSec) {
        video.pause();
        video.currentTime = trimStartSec;
      }
    };

    const handlePlay = () => {
      if (video.currentTime < trimStartSec || video.currentTime >= trimPreviewEndSec) {
        video.currentTime = trimStartSec;
      }
    };

    video.addEventListener('timeupdate', handleTimeUpdate);
    video.addEventListener('play', handlePlay);

    return () => {
      video.removeEventListener('timeupdate', handleTimeUpdate);
      video.removeEventListener('play', handlePlay);
    };
  }, [selectedClip, trimStartSec, trimPreviewEndSec]);

  const applyPendingReplacement = (asset: ProjectVideoAsset, sourceStartSec?: number) => {
    if (!selectedClip || !pendingTimeline) return;

    const nextTimeline: TimelineSchema = {
      ...pendingTimeline,
      clips: pendingTimeline.clips.map((clip) => (
        clip.clip_id === selectedClip.clip_id ? buildReplacementClip(clip, asset, sourceStartSec) : clip
      )),
    };

    setPendingTimeline(nextTimeline);
    setPendingAssetByClipId((prev) => ({
      ...prev,
      [selectedClip.clip_id]: asset,
    }));
    setIsAssetSheetOpen(false);
    setAssetSheetMode('root');
    setTrimAsset(null);
    setTrimStartSec(0);
  };

  const handleApplyChanges = async () => {
    if (!projectId || !pendingTimeline || !hasPendingChanges) return;

    setIsApplyingChanges(true);
    setApplyProgress(6);
    setApplyMessage('変更内容を保存しています');
    setApplyStepIndex(0);
    setError('');

    const syncApplyStatus = async () => {
      const projectResponse = await apiClient.getProject(projectId);
      setProject(projectResponse.project);
      setApplyProgress(projectResponse.project.export_progress ?? 0);
      setApplyStepIndex(exportStepToIndex(projectResponse.project.export_step));
      setApplyMessage(
        projectResponse.project.export_message || EXPORT_STEPS[exportStepToIndex(projectResponse.project.export_step)]
      );
    };

    try {
      await apiClient.saveTimeline(projectId, { timeline: pendingTimeline });
      await apiClient.startRenderFromTimeline(projectId, {});
      exportPollRef.current = window.setInterval(() => {
        syncApplyStatus().catch(() => {
          // keep local state until render request resolves
        });
      }, 1000);

      while (true) {
        const latestProject = await apiClient.getProject(projectId);
        setProject(latestProject.project);
        setApplyProgress(latestProject.project.export_progress ?? 0);
        setApplyStepIndex(exportStepToIndex(latestProject.project.export_step));
        setApplyMessage(
          latestProject.project.export_message || EXPORT_STEPS[exportStepToIndex(latestProject.project.export_step)]
        );

        if (latestProject.project.export_status === 'completed') {
          const timelineResponse = await apiClient.getTimeline(projectId);
          setProject(timelineResponse.project);
          setTimeline(timelineResponse.timeline);
          setPendingTimeline(timelineResponse.timeline);
          setPendingAssetByClipId({});
          setPreviewReloadKey((prev) => prev + 1);
          break;
        }

        if (latestProject.project.export_status === 'failed') {
          throw new Error(latestProject.project.export_message || '変更の反映に失敗しました');
        }

        await new Promise((resolve) => window.setTimeout(resolve, 1000));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '変更の反映に失敗しました');
    } finally {
      if (exportPollRef.current !== null) {
        window.clearInterval(exportPollRef.current);
        exportPollRef.current = null;
      }
      setIsApplyingChanges(false);
    }
  };

  const handleExport = async () => {
    if (!projectId || !activeTimeline) return;

    setIsExporting(true);
    setHasExportedPreview(false);
    setExportProgress(0);
    setExportStepIndex(0);
    setExportMessage(EXPORT_STEPS[0]);
    setError('');
    setPreviewError('');
    let latestOutputPath = project?.latest_output_path ?? '';

    const syncExportStatus = async () => {
      const projectResponse = await apiClient.getProject(projectId);
      setProject(projectResponse.project);
      setExportProgress(projectResponse.project.export_progress ?? 0);
      setExportStepIndex(exportStepToIndex(projectResponse.project.export_step));
      setExportMessage(projectResponse.project.export_message || EXPORT_STEPS[exportStepToIndex(projectResponse.project.export_step)]);
      return projectResponse.project;
    };

    try {
      await syncExportStatus();
      exportPollRef.current = window.setInterval(() => {
        syncExportStatus().catch(() => {
          // keep current progress UI; final request will surface the real error
        });
      }, 1000);

      if (hasPendingChanges) {
        await apiClient.saveTimeline(projectId, { timeline: activeTimeline });
      }

      if (project && Math.abs((project.music_volume ?? 1) - exportMusicVolume) > 1e-6) {
        const updatedProjectResponse = await apiClient.updateMusicRange(projectId, {
          music_volume: exportMusicVolume,
        });
        setProject(updatedProjectResponse.project);
      }

      await apiClient.startRenderFromTimeline(projectId, {
        aspect_mode: exportAspectMode,
      });

      while (true) {
        const latestProject = await syncExportStatus();

        if (latestProject.export_status === 'completed') {
          const timelineResponse = await apiClient.getTimeline(projectId);
          setProject(timelineResponse.project);
          latestOutputPath = timelineResponse.project.latest_output_path ?? latestOutputPath;
          setExportMusicVolume(timelineResponse.project.music_volume ?? exportMusicVolume);
          setTimeline(timelineResponse.timeline);
          setPendingTimeline(timelineResponse.timeline);
          setPendingAssetByClipId({});
          setPreviewReloadKey((prev) => prev + 1);
          setHasExportedPreview(true);
          setExportProgress(96);
          setExportStepIndex(2);
          setExportMessage(EXPORT_STEPS[2]);
          break;
        }

        if (latestProject.export_status === 'failed') {
          throw new Error(latestProject.export_message || '書き出しに失敗しました');
        }

        await new Promise((resolve) => window.setTimeout(resolve, 1000));
      }

      if (typeof window !== 'undefined') {
        const outputBaseUrl = apiClient.getOutputFileUrl(projectId);
        const separator = outputBaseUrl.includes('?') ? '&' : '?';
        const outputUrl = `${outputBaseUrl}${separator}download=1&t=${Date.now()}`;
        const fileName = latestOutputPath.split('/').pop() || 'edited.mp4';
        const response = await fetch(outputUrl);

        if (!response.ok) {
          throw new Error('書き出しファイルの取得に失敗しました');
        }

        const blob = await response.blob();
        const shareFile = new File([blob], fileName, { type: blob.type || 'video/mp4' });

        if (
          navigator.canShare
          && navigator.share
          && navigator.canShare({ files: [shareFile] })
        ) {
          await navigator.share({
            files: [shareFile],
            title: fileName,
            text: '書き出した動画です',
          });
        } else {
          const blobUrl = window.URL.createObjectURL(blob);
          const link = document.createElement('a');
          link.href = blobUrl;
          link.download = fileName;
          document.body.appendChild(link);
          link.click();
          document.body.removeChild(link);
          window.URL.revokeObjectURL(blobUrl);
        }
      }
      setExportProgress(100);
      setExportStepIndex(3);
      setExportMessage(EXPORT_STEPS[3]);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      setError(err instanceof Error ? err.message : '書き出しに失敗しました');
    } finally {
      if (exportPollRef.current !== null) {
        window.clearInterval(exportPollRef.current);
        exportPollRef.current = null;
      }
      if (projectId) {
        try {
          const latestProject = await apiClient.getProject(projectId);
          setProject(latestProject.project);
          setExportProgress(latestProject.project.export_progress ?? 0);
          setExportStepIndex(exportStepToIndex(latestProject.project.export_step));
          setExportMessage(latestProject.project.export_message || EXPORT_STEPS[exportStepToIndex(latestProject.project.export_step)]);
        } catch {
          // ignore final polling errors here
        }
      }
      setIsExporting(false);
    }
  };

  const handleAssetUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    if (!projectId) return;
    const files = Array.from(event.target.files || []);
    if (files.length === 0) return;

    setIsUploadingAssets(true);
    setError('');
    try {
      const uploadResponse = await apiClient.uploadVideos(projectId, files);
      await refreshVideoAssets(projectId);
      setIsAssetSheetOpen(true);
      setAssetSheetMode('existing');
      setTrimAsset(null);

      const latestUploadedFileName = uploadResponse.files[uploadResponse.files.length - 1]?.file_name;
      if (!latestUploadedFileName) {
        setError('素材は追加されました。一覧から選択してください。');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '素材の追加に失敗しました');
    } finally {
      setIsUploadingAssets(false);
      if (assetInputRef.current) {
        assetInputRef.current.value = '';
      }
    }
  };

  if (!projectId) {
    return (
      <div className="min-h-screen bg-[#121212] px-4 py-10 text-white">
        <div className="mx-auto max-w-md rounded-[2rem] bg-[#1b1b1d] p-6 text-center">
          <h1 className="mb-3 text-xl font-semibold text-red-400">エラー</h1>
          <p className="text-sm text-white/70">プロジェクトIDが見つかりません</p>
        </div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#121212] text-white">
        <div className="text-center">
          <div className="mx-auto mb-4 h-12 w-12 animate-spin rounded-full border-b-2 border-white"></div>
          <p className="text-sm text-white/70">読み込み中...</p>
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
              onClick={() => router.push(`/upload?projectId=${projectId}`)}
              className="text-base font-medium text-white/90"
            >
              戻る
            </button>
            <div className="flex items-center gap-5 text-sm text-white/90">
              <button
                type="button"
                onClick={() => setIsExportSheetOpen(true)}
                disabled={isExporting}
                className="rounded-full bg-white px-4 py-2 text-sm font-semibold text-slate-950 disabled:opacity-40"
              >
                {isExporting ? '書き出し中...' : '書き出し'}
              </button>
            </div>
          </header>

          {(error || previewError) && (
            <div className="px-5 pt-3">
              <div className="rounded-2xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
                {error || previewError}
              </div>
            </div>
          )}

          <main className="flex flex-1 flex-col px-3 pb-4 pt-3">
            <section className="flex min-h-0 flex-1 flex-col rounded-[1.75rem] bg-[#101011] p-1">
              <div className="relative flex flex-1 items-center justify-center overflow-hidden bg-[#0a0a0a]">
                {canAttemptPreview ? (
                  <>
                    <video
                      key={previewUrl}
                      ref={videoRef}
                      src={previewSourceUrl}
                      preload="auto"
                      playsInline
                      className="h-full w-full object-contain object-center"
                      onClick={togglePlayback}
                      onError={() => setPreviewError('生成済み動画の読み込みに失敗しました。output API を確認してください。')}
                      onLoadedData={() => setPreviewError('')}
                      onLoadedMetadata={(event) => {
                        setVideoDuration(event.currentTarget.duration || 0);
                        setCurrentTime(event.currentTarget.currentTime || 0);
                        setIsVideoPaused(event.currentTarget.paused);
                      }}
                      onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
                      onPlay={() => setIsVideoPaused(false)}
                      onPause={() => setIsVideoPaused(true)}
                      onEnded={() => {
                        setCurrentTime(videoRef.current?.duration || currentTime);
                        setIsVideoPaused(true);
                      }}
                    />
                    <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-transparent via-transparent to-black/25" />
                    {selectedClipHasPendingChange && (
                      <div className="absolute left-3 top-3 rounded-full bg-[#f5ef63] px-3 py-1 text-xs font-semibold text-slate-950">
                        変更予定
                      </div>
                    )}
                  </>
                ) : (
                  <div className="flex h-full items-center justify-center text-sm text-white/60">
                    生成済み動画がまだありません
                  </div>
                )}
              </div>

              <div className="mt-1.5 flex items-center justify-between px-1 text-xs text-white/55">
                <span>{formatTime(currentTime)}</span>
                <span>{formatTime(timelineDuration)}</span>
              </div>
            </section>
          </main>

          <footer className="border-t border-white/6 px-4 py-3">
            {activeTimeline ? (
              <div className="mb-3">
                <div className="mb-3 flex items-center justify-center gap-4">
                  <button
                    type="button"
                    onClick={() => seekBySeconds(-5)}
                    aria-label="5秒戻す"
                    className="flex h-10 w-10 items-center justify-center rounded-full border border-white/10 text-white/75"
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true" className="h-4 w-4 fill-current">
                      <path d="M11.8 6.2V3L5 8l6.8 5V9.7c3.1 0 5.3 1 6.2 3.3-.2-3.9-2.8-6.8-6.2-6.8Z" />
                      <path d="M11.8 14.3v2.9c0 2.8 2.3 5 5.2 5 2.9 0 5.2-2.2 5.2-5s-2.3-5-5.2-5v1.8c1.9 0 3.4 1.4 3.4 3.2s-1.5 3.2-3.4 3.2-3.4-1.4-3.4-3.2v-2.9h-1.8Z" />
                    </svg>
                  </button>
                  <button
                    type="button"
                    onClick={togglePlayback}
                    aria-label={isVideoPaused ? '再生' : '一時停止'}
                    className="flex h-11 w-11 items-center justify-center rounded-full bg-white text-slate-950"
                  >
                    {isVideoPaused ? (
                      <svg viewBox="0 0 24 24" aria-hidden="true" className="ml-0.5 h-5 w-5 fill-current">
                        <path d="M8 5v14l11-7z" />
                      </svg>
                    ) : (
                      <svg viewBox="0 0 24 24" aria-hidden="true" className="h-5 w-5 fill-current">
                        <path d="M7 5h4v14H7zM13 5h4v14h-4z" />
                      </svg>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => seekBySeconds(5)}
                    aria-label="5秒進める"
                    className="flex h-10 w-10 items-center justify-center rounded-full border border-white/10 text-white/75"
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true" className="h-4 w-4 fill-current">
                      <path d="M12.2 6.2c-3.4 0-6 2.9-6.2 6.8.9-2.3 3.1-3.3 6.2-3.3V13L19 8l-6.8-5v3.2Z" />
                      <path d="M12.2 14.3v2.9c0 1.8-1.5 3.2-3.4 3.2s-3.4-1.4-3.4-3.2S6.9 14 8.8 14v-1.8c-2.9 0-5.2 2.2-5.2 5s2.3 5 5.2 5c2.9 0 5.2-2.2 5.2-5v-2.9h-1.8Z" />
                    </svg>
                  </button>
                </div>
                <div className="mb-2 flex items-center justify-between text-[11px] text-white/35">
                  <span>0s</span>
                  <span>{formatTime(activeTimeline.actual_duration_sec)}</span>
                </div>
                <div
                  ref={timelineScrollRef}
                  className="relative overflow-x-auto rounded-[1.5rem] bg-[#101011] px-3 py-3"
                  onClick={handleTimelineClick}
                >
                  <div
                    className="relative h-24"
                    style={{ width: `${Math.max(activeTimeline.clips.length * 74, 300)}px` }}
                  >
                    <div className="absolute inset-x-0 top-12 h-px bg-white/10" />
                    <div
                      className="pointer-events-none absolute top-0 z-20 h-24 w-0.5 bg-[#f5ef63]"
                      style={{ left: `${playheadPercent}%` }}
                    />

                    <div className="flex h-24 items-center gap-2">
                      {pendingTimelineWithAssets.map(({ clip, pendingAsset }, index) => {
                        const isSelected = clip.clip_id === selectedClipId;
                        const baseAsset = videoAssetByPath.get(clip.source_path) ?? null;
                        const effectiveAsset = pendingAsset ?? baseAsset;
                        const previewAssetUrl = effectiveAsset ? apiClient.resolveUrl(effectiveAsset.file_url) : '';
                        return (
                          <button
                            type="button"
                            key={clip.clip_id}
                            onClick={(event) => {
                              event.stopPropagation();
                              handleSelectClip(clip);
                            }}
                            className={`relative flex h-16 w-[4.25rem] shrink-0 items-end overflow-hidden rounded-xl px-2 py-1.5 text-left text-white transition ${
                              clip.auto_selected ? 'bg-[#5e88ff]' : 'bg-[#27b36a]'
                            } ${isSelected ? 'ring-2 ring-[#f5ef63]' : ''}`}
                            title={`${clip.source_path}\n${formatTime(clip.timeline_start_sec)} - ${formatTime(clip.timeline_end_sec)}`}
                          >
                            {effectiveAsset ? (
                              <>
                                <video
                                  src={previewAssetUrl}
                                  muted
                                  playsInline
                                  preload="metadata"
                                  className="absolute inset-0 h-full w-full object-cover"
                                  onLoadedMetadata={(event) => {
                                    event.currentTarget.currentTime = Math.min(
                                      0.1,
                                      Math.max(0, (event.currentTarget.duration || 0) / 10),
                                    );
                                  }}
                                />
                                <div className="absolute inset-0 bg-black/20" />
                              </>
                            ) : (
                              <div className="absolute inset-0 bg-gradient-to-b from-white/10 to-black/25" />
                            )}
                            <div className="relative min-w-0">
                              <p className="truncate text-[10px] font-semibold">{index + 1}</p>
                              <p className="text-[9px] text-white/80">{formatTime(clip.duration_sec)}</p>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="mb-3 rounded-[1.5rem] bg-[#101011] px-4 py-8 text-center text-sm text-white/55">
                タイムラインがありません
              </div>
            )}
            <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3">
              <div className="flex justify-start">
                {selectedClip && (
                  <button
                    type="button"
                    onClick={openAssetSheet}
                    className="w-full min-w-[7.5rem] rounded-2xl bg-[#2a2a2d] px-4 py-2.5 text-sm font-semibold text-white"
                  >
                    差し替え
                  </button>
                )}
              </div>
              <button
                type="button"
                onClick={() => assetInputRef.current?.click()}
                disabled={isUploadingAssets}
                aria-label="素材を追加"
                className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full border-2 border-cyan-400/90 bg-transparent text-2xl font-medium text-cyan-300 shadow-[0_0_18px_rgba(34,211,238,0.22)] disabled:opacity-40"
              >
                +
              </button>
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={handleApplyChanges}
                  disabled={!hasPendingChanges || isApplyingChanges}
                  className="w-full min-w-[7.5rem] rounded-2xl bg-[#ff5f7c] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40"
                >
                  {isApplyingChanges ? '反映中...' : '変更を反映'}
                </button>
              </div>
            </div>
          </footer>
        </div>

        <input
          ref={assetInputRef}
          type="file"
          accept="video/*"
          multiple
          className="hidden"
          onChange={handleAssetUpload}
        />

        {isAssetSheetOpen && (
          <div className="fixed inset-0 z-50 flex items-end bg-black/45">
            <button
              type="button"
              aria-label="close"
              className="absolute inset-0"
              onClick={() => {
                setIsAssetSheetOpen(false);
                setAssetSheetMode('root');
                setTrimAsset(null);
                setTrimStartSec(0);
              }}
            />
            <div className="relative z-10 w-full rounded-t-[2rem] bg-[#1a1a1c] px-4 pb-[calc(env(safe-area-inset-bottom)+20px)] pt-4 text-white shadow-[0_-20px_60px_rgba(0,0,0,0.35)]">
              <div className="mx-auto mb-4 h-1.5 w-14 rounded-full bg-white/15" />
              <div className="mb-4">
                  <p className="text-base font-semibold">クリップを変更</p>
                  <p className="mt-1 text-xs text-white/45">
                    {selectedClip ? '変更する素材を選択' : 'クリップ未選択'}
                  </p>
                </div>

              {assetSheetMode === 'root' ? (
                <div className="space-y-3">
                  <button
                    type="button"
                    onClick={() => setAssetSheetMode('existing')}
                    className="w-full rounded-2xl border border-white/10 bg-white/5 px-4 py-4 text-left text-sm font-medium"
                  >
                    アップロード済みから選ぶ
                  </button>
                  <button
                    type="button"
                    onClick={() => assetInputRef.current?.click()}
                    disabled={isUploadingAssets}
                    className="w-full rounded-2xl border border-white/10 bg-white/5 px-4 py-4 text-left text-sm font-medium disabled:opacity-50"
                  >
                    {isUploadingAssets ? 'アップロード中...' : '新しくアップロードする'}
                  </button>
                </div>
              ) : assetSheetMode === 'existing' ? (
                <>
                  <div className="mb-3 flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() => setAssetSheetMode('root')}
                      className="text-sm text-white/65"
                    >
                      戻る
                    </button>
                    <button
                      type="button"
                      onClick={() => assetInputRef.current?.click()}
                      disabled={isUploadingAssets}
                      className="rounded-2xl border border-white/10 bg-white/5 px-4 py-2 text-sm text-white/90 disabled:opacity-50"
                    >
                      {isUploadingAssets ? '追加中...' : '追加'}
                    </button>
                  </div>

                  <div className="flex max-h-[52vh] gap-3 overflow-x-auto pb-3">
                    {videoAssets.map((asset) => {
                      const previewAssetUrl = apiClient.resolveUrl(asset.file_url);
                      const isTooShort = selectedClip ? (asset.duration_sec ?? 0) < selectedClip.duration_sec : false;
                      return (
                        <button
                          type="button"
                          key={asset.path}
                          onClick={() => openTrimSheet(asset)}
                          disabled={isTooShort}
                          className="w-36 shrink-0 overflow-hidden rounded-2xl border border-white/10 bg-white/5 text-left transition hover:bg-white/8 disabled:opacity-40"
                        >
                          <div className="aspect-[3/4] bg-black">
                            <video
                              src={previewAssetUrl}
                              muted
                              playsInline
                              preload="metadata"
                              className="h-full w-full object-cover"
                              onLoadedMetadata={(event) => {
                                event.currentTarget.currentTime = Math.min(
                                  0.1,
                                  Math.max(0, (event.currentTarget.duration || 0) / 10),
                                );
                              }}
                            />
                          </div>
                          <div className="space-y-1 p-3">
                            <p className="truncate text-sm font-medium text-white">{asset.file_name}</p>
                            <p className="text-xs text-white/45">{formatTime(asset.duration_sec ?? 0)}</p>
                            {isTooShort && (
                              <p className="text-xs text-red-300">短すぎるため使用できません</p>
                            )}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </>
              ) : (
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() => setAssetSheetMode('existing')}
                      className="text-sm text-white/65"
                    >
                      戻る
                    </button>
                    <div className="text-xs text-white/45">
                      {selectedClip ? `固定尺 ${formatTime(selectedClip.duration_sec)}` : ''}
                    </div>
                  </div>

                  {trimAsset && selectedClip && (
                    <>
                      <div className="overflow-hidden rounded-2xl border border-white/10 bg-black">
                        <video
                          ref={trimPreviewRef}
                          src={apiClient.resolveUrl(trimAsset.file_url)}
                          controls
                          playsInline
                          preload="auto"
                          className="aspect-video w-full bg-black object-contain"
                          onLoadedMetadata={(event) => {
                            event.currentTarget.pause();
                            event.currentTarget.currentTime = trimStartSec;
                          }}
                        />
                      </div>

                      <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                        <p className="text-sm font-medium text-white">使う範囲</p>
                        <p className="mt-1 text-xs text-white/50">
                          固定尺の帯を左右に動かして開始位置を調整します。
                        </p>
                        <div className="mt-4 space-y-2">
                          <div className="flex items-center justify-between text-xs text-white/55">
                            <span>開始 {formatTime(trimStartSec)}</span>
                            <span>終了 {formatTime(trimPreviewEndSec)}</span>
                          </div>
                          <div
                            ref={trimTimelineRef}
                            className="relative mt-4 h-16 rounded-2xl bg-white/5 touch-none"
                            onPointerDown={(event) => {
                              setIsDraggingTrimRange(true);
                              updateTrimFromPointer(event.clientX);
                            }}
                          >
                            <div className="absolute inset-y-0 left-2 right-2 overflow-hidden rounded-2xl">
                              <div className="absolute inset-0 rounded-2xl bg-white/5" />
                              <div
                                className={`absolute top-0 bottom-0 rounded-2xl border border-cyan-200/80 bg-cyan-400/70 ${
                                  isDraggingTrimRange ? 'cursor-grabbing' : 'cursor-grab'
                                }`}
                                style={{
                                  left: `${trimStartPercent}%`,
                                  width: `${Math.max(0, trimEndPercent - trimStartPercent)}%`,
                                }}
                              >
                                <div className="flex h-full items-center justify-between px-2 text-[10px] font-medium text-slate-950">
                                  <span>開始</span>
                                  <span>終了</span>
                                </div>
                              </div>
                            </div>
                            <div
                              className="absolute -top-5 text-xs font-medium text-cyan-300"
                              style={{ left: `${trimStartPercent}%`, transform: 'translateX(-50%)' }}
                            >
                              {formatTime(trimStartSec)}
                            </div>
                            <div
                              className="absolute -top-5 text-xs font-medium text-cyan-300"
                              style={{ left: `${trimEndPercent}%`, transform: 'translateX(-50%)' }}
                            >
                              {formatTime(trimPreviewEndSec)}
                            </div>
                            <div className="absolute -bottom-5 left-0 text-[11px] text-white/35">0:00</div>
                            <div className="absolute -bottom-5 right-0 text-[11px] text-white/35">
                              {formatTime(trimAssetDurationSec)}
                            </div>
                          </div>
                          <div className="flex items-center justify-between text-[11px] text-white/35">
                            <span>帯をドラッグして移動</span>
                            <span>最大開始位置 {formatTime(trimMaxStartSec)}</span>
                          </div>
                          <p className="text-[11px] text-white/40">
                            上のプレビューは開始位置のフレームへリアルタイムで追従します。
                          </p>
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => applyPendingReplacement(trimAsset, trimStartSec)}
                        className="w-full rounded-2xl bg-white px-4 py-3 text-sm font-semibold text-slate-950"
                      >
                        この範囲で差し替える
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {isApplyingChanges && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 px-4">
            <div className="w-full max-w-sm rounded-[2rem] border border-white/10 bg-[#1a1a1c] p-5 text-white shadow-[0_24px_70px_rgba(0,0,0,0.45)]">
              <p className="text-base font-semibold">変更を反映中</p>
              <p className="mt-1 text-xs text-white/45">
                差し替え内容を保存して、動画を再書き出ししています。
              </p>

              <div className="mt-4 flex items-center justify-between gap-3">
                <p className="text-sm font-medium text-white/80">{applyMessage}</p>
                  <span className="text-sm text-white/55">{Math.floor(applyProgress)}%</span>
              </div>

              <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-white/10">
                <div
                  className="h-full rounded-full bg-[#f5ef63] transition-all duration-300"
                  style={{ width: `${applyProgress}%` }}
                />
              </div>

              <div className="mt-4 space-y-2">
                {EXPORT_STEPS.map((step, index) => (
                  <div
                    key={step}
                    className={`flex items-center gap-2 text-xs ${
                      index < applyStepIndex
                        ? 'text-emerald-300'
                        : index === applyStepIndex
                          ? 'text-white'
                          : 'text-white/35'
                    }`}
                  >
                    <div
                      className={`h-2 w-2 rounded-full ${
                        index < applyStepIndex
                          ? 'bg-emerald-300'
                          : index === applyStepIndex
                            ? 'bg-[#f5ef63]'
                            : 'bg-white/20'
                      }`}
                    />
                    <span>{step}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {isExportSheetOpen && (
          <div className="fixed inset-0 z-50 flex items-end bg-black/45">
            <button
              type="button"
              aria-label="close"
              className="absolute inset-0"
              onClick={() => {
                if (isExporting) return;
                setIsExportSheetOpen(false);
                setHasExportedPreview(false);
              }}
            />
            <div className="relative z-10 w-full rounded-t-[2rem] bg-[#1a1a1c] px-4 pb-[calc(env(safe-area-inset-bottom)+20px)] pt-4 text-white shadow-[0_-20px_60px_rgba(0,0,0,0.35)]">
              <div className="mx-auto mb-4 h-1.5 w-14 rounded-full bg-white/15" />
              <div className="mb-4">
                <p className="text-base font-semibold">書き出し設定</p>
                <p className="mt-1 text-xs text-white/45">
                  縦か横を選んで書き出します
                </p>
              </div>

              <div className="mb-4 grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => setExportAspectMode('vertical')}
                  className={`rounded-2xl border px-4 py-4 text-left ${
                    exportAspectMode === 'vertical'
                      ? 'border-[#f5ef63] bg-[#f5ef63]/10 text-white'
                      : 'border-white/10 bg-white/5 text-white/75'
                  }`}
                >
                  <div className="mb-3 flex h-20 items-center justify-center rounded-2xl bg-black/25">
                    <div className="h-14 w-8 rounded-lg border-2 border-current/80 bg-white/5" />
                  </div>
                  <p className="text-sm font-semibold">縦</p>
                  <p className="mt-1 text-xs text-white/45">9:16</p>
                </button>
                <button
                  type="button"
                  onClick={() => setExportAspectMode('horizontal')}
                  className={`rounded-2xl border px-4 py-4 text-left ${
                    exportAspectMode === 'horizontal'
                      ? 'border-[#f5ef63] bg-[#f5ef63]/10 text-white'
                      : 'border-white/10 bg-white/5 text-white/75'
                  }`}
                >
                  <div className="mb-3 flex h-20 items-center justify-center rounded-2xl bg-black/25">
                    <div className="h-8 w-14 rounded-lg border-2 border-current/80 bg-white/5" />
                  </div>
                  <p className="text-sm font-semibold">横</p>
                  <p className="mt-1 text-xs text-white/45">16:9</p>
                </button>
              </div>

              <div className="mb-4 rounded-2xl border border-white/10 bg-white/5 p-4">
                <div className="flex items-center justify-between text-sm text-white/85">
                  <span>音量</span>
                  <span>{Math.round(exportMusicVolume * 100)}%</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={2}
                  step={0.05}
                  value={exportMusicVolume}
                  onChange={(event) => setExportMusicVolume(Number(event.target.value))}
                  disabled={isExporting}
                  className="mt-3 w-full"
                />
                <p className="mt-2 text-xs text-white/45">
                  ここで設定した値を最終書き出しに反映します。
                </p>
              </div>

              {hasExportedPreview && project?.latest_output_path && (
                <div className="mb-4 rounded-2xl border border-emerald-400/20 bg-emerald-400/10 p-4">
                  <p className="text-sm font-semibold text-emerald-200">書き出しが完了しました</p>
                  <p className="mt-1 text-xs text-emerald-100/70">動画の保存を開始しました</p>
                </div>
              )}

              {isExporting && (
                <div className="mb-4 rounded-2xl border border-white/10 bg-white/5 p-4">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-medium text-white/80">
                      {exportMessage}
                    </p>
                    <span className="text-sm text-white/55">{Math.floor(exportProgress)}%</span>
                  </div>

                  <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-white/10">
                    <div
                      className="h-full rounded-full bg-[#f5ef63] transition-all duration-300"
                      style={{ width: `${exportProgress}%` }}
                    />
                  </div>

                  <div className="mt-4 space-y-2">
                    {EXPORT_STEPS.map((step, index) => (
                      <div
                        key={step}
                        className={`flex items-center gap-2 text-xs ${
                          index < exportStepIndex
                            ? 'text-emerald-300'
                            : index === exportStepIndex
                              ? 'text-white'
                              : 'text-white/35'
                        }`}
                      >
                        <div
                          className={`h-2 w-2 rounded-full ${
                            index < exportStepIndex
                              ? 'bg-emerald-300'
                              : index === exportStepIndex
                                ? 'bg-[#f5ef63]'
                                : 'bg-white/20'
                          }`}
                        />
                        <span>{step}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => {
                    if (isExporting) return;
                    setIsExportSheetOpen(false);
                    setHasExportedPreview(false);
                  }}
                  disabled={isExporting}
                  className="rounded-2xl bg-[#2a2a2d] px-4 py-3 text-sm font-semibold text-white disabled:opacity-40"
                >
                  戻る
                </button>
                <button
                  type="button"
                  onClick={handleExport}
                  disabled={isExporting}
                  className="rounded-2xl bg-[#ff5f7c] px-4 py-3 text-sm font-semibold text-white disabled:opacity-40"
                >
                  {isExporting ? '書き出し中...' : '書き出し'}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
