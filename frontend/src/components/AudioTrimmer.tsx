'use client';

import { useState, useEffect, useRef, useCallback } from 'react';
import { useRouter } from 'next/navigation';
import apiClient from '@/lib/api';
import { MusicInfoResponse } from '@/types';
import { formatTime, clamp } from '@/lib/timeUtils';

interface AudioTrimmerProps {
  projectId: string;
}

export default function AudioTrimmer({ projectId }: AudioTrimmerProps) {
  const [musicInfo, setMusicInfo] = useState<MusicInfoResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [startTime, setStartTime] = useState(0);
  const [endTime, setEndTime] = useState(0);
  const [currentTime, setCurrentTime] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [volume, setVolume] = useState(1);
  const [isDragging, setIsDragging] = useState<'start' | 'end' | null>(null);
  const [isAudioReady, setIsAudioReady] = useState(false);
  
  const audioRef = useRef<HTMLAudioElement>(null);
  const timelineRef = useRef<HTMLDivElement>(null);
  const timelineTrackRef = useRef<HTMLDivElement>(null);
  const pendingSeekRef = useRef<number | null>(null);
  const router = useRouter();

  const commitSeek = useCallback((audio: HTMLAudioElement, targetTime: number): boolean => {
    if (!Number.isFinite(targetTime)) {
      return false;
    }

    try {
      audio.currentTime = targetTime;
      pendingSeekRef.current = null;
      return true;
    } catch {
      return false;
    }
  }, []);

  // Load music info on mount
  useEffect(() => {
    loadMusicInfo();
  }, [projectId]);

  useEffect(() => {
    if (!audioRef.current) return;
    audioRef.current.volume = Math.min(1, Math.max(0, volume));
  }, [volume]);

  // Update audio time
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;

    const updateTime = () => {
      const newCurrentTime = audio.currentTime;
      setCurrentTime(newCurrentTime);
      
      // Stop playback at trim end
      if (newCurrentTime >= endTime && isPlaying) {
        audio.pause();
        setIsPlaying(false);
        // Seek back to start for next play
        audio.currentTime = startTime;
        setCurrentTime(startTime);
      }
    };
    
    audio.addEventListener('timeupdate', updateTime);
    
    return () => audio.removeEventListener('timeupdate', updateTime);
  }, [musicInfo, isPlaying, startTime, endTime]);

  // Adjust current time when trim range changes
  useEffect(() => {
    if (!musicInfo) return;
    
    // If current time is outside new trim range, adjust it
    if (currentTime < startTime) {
      const audio = audioRef.current;
      if (audio) {
        audio.currentTime = startTime;
        setCurrentTime(startTime);
      }
    } else if (currentTime > endTime) {
      const audio = audioRef.current;
      if (audio) {
        audio.currentTime = endTime;
        setCurrentTime(endTime);
        // Stop playback if we're past the end
        if (isPlaying) {
          audio.pause();
          setIsPlaying(false);
        }
      }
    }
  }, [startTime, endTime, currentTime, isPlaying, musicInfo]);

  const loadMusicInfo = async () => {
    setLoading(true);
    setError('');
    setIsAudioReady(false);
    
    try {
      const info = await apiClient.getMusicInfo(projectId);
      setMusicInfo(info);
      setStartTime(info.trim_start_sec);
      setEndTime(info.trim_end_sec || info.duration_sec);
      setVolume(info.music_volume ?? 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : '音源情報の読み込みに失敗しました');
    } finally {
      setLoading(false);
    }
  };

  const handleStartTimeChange = (value: number) => {
    const maxDuration = musicInfo?.duration_sec || 100;
    const newStart = clamp(value, 0, maxDuration - 1);
    setStartTime(newStart);
    
    // Ensure end > start
    if (endTime <= newStart) {
      setEndTime(Math.min(newStart + 1, maxDuration));
    }
  };

  const handleEndTimeChange = (value: number) => {
    const maxDuration = musicInfo?.duration_sec || 100;
    const newEnd = clamp(value, 1, maxDuration);
    setEndTime(newEnd);
    
    // Ensure start < end
    if (startTime >= newEnd) {
      setStartTime(Math.max(newEnd - 1, 0));
    }
  };

  const handleNext = async () => {
    if (!musicInfo) return;
    
    setSaving(true);
    setError('');
    
    try {
      await apiClient.updateMusicRange(projectId, {
        trim_start_sec: startTime,
        trim_end_sec: endTime === maxDuration ? undefined : endTime,
        music_volume: volume,
      });
      
      // Navigate to upload page on success
      router.push(`/upload?projectId=${projectId}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存に失敗しました');
    } finally {
      setSaving(false);
    }
  };

  const handlePlayPause = () => {
    const audio = audioRef.current;
    if (!audio) return;

    if (isPlaying) {
      audio.pause();
      setIsPlaying(false);
    } else {
      const nextStartTime = currentTime < startTime || currentTime > endTime ? startTime : currentTime;
      const clampedTime = clamp(nextStartTime, startTime, endTime);
      pendingSeekRef.current = clampedTime;
      setCurrentTime(clampedTime);

      if (isAudioReady) {
        commitSeek(audio, clampedTime);
      } else {
        audio.load();
      }

      void audio.play().then(() => {
        setIsPlaying(true);
      }).catch(() => {
        setError('音源を再生できませんでした。もう一度タップしてください。');
        setIsPlaying(false);
      });
    }
  };

  const applySeek = (time: number) => {
    const audio = audioRef.current;
    if (!audio) return;
    
    const clampedTime = clamp(time, startTime, endTime);
    pendingSeekRef.current = clampedTime;

    if (isAudioReady) {
      commitSeek(audio, clampedTime);
    }

    setCurrentTime(clampedTime);
  };

  // Timeline interaction handlers
  const handleTimelineClick = useCallback((clientX: number) => {
    if (!timelineTrackRef.current || !musicInfo || isDragging) return;
    
    const rect = timelineTrackRef.current.getBoundingClientRect();
    const x = clientX - rect.left;
    const percentage = clamp(x / rect.width, 0, 1);
    const time = percentage * musicInfo.duration_sec;
    
    applySeek(time);
  }, [musicInfo, isDragging, startTime, endTime, isAudioReady, applySeek]);

  const handleMouseDown = useCallback((handle: 'start' | 'end') => {
    setIsDragging(handle);
  }, []);

  const updateDragPosition = useCallback((clientX: number) => {
    if (!isDragging || !timelineTrackRef.current || !musicInfo) return;

    const rect = timelineTrackRef.current.getBoundingClientRect();
    const x = clientX - rect.left;
    const percentage = clamp(x / rect.width, 0, 1);
    const time = percentage * musicInfo.duration_sec;
    
    if (isDragging === 'start') {
      handleStartTimeChange(time);
    } else {
      handleEndTimeChange(time);
    }
  }, [isDragging, musicInfo]);

  const handlePointerMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    updateDragPosition(e.clientX);
  }, [updateDragPosition]);

  const handlePointerUp = useCallback(() => {
    setIsDragging(null);
  }, []);

  useEffect(() => {
    if (isDragging) {
      const handleGlobalPointerUp = () => setIsDragging(null);
      const handleGlobalPointerMove = (e: PointerEvent) => {
        updateDragPosition(e.clientX);
      };

      document.addEventListener('pointerup', handleGlobalPointerUp);
      document.addEventListener('pointermove', handleGlobalPointerMove);
      
      return () => {
        document.removeEventListener('pointerup', handleGlobalPointerUp);
        document.removeEventListener('pointermove', handleGlobalPointerMove);
      };
    }
  }, [isDragging, musicInfo, updateDragPosition]);

  if (loading) {
    return (
      <div className="p-6 text-center text-white">
        <div className="mx-auto mb-4 h-8 w-8 animate-spin rounded-full border-b-2 border-white"></div>
        <p className="text-white/60">読み込み中...</p>
      </div>
    );
  }

  if (error || !musicInfo) {
    return (
      <div className="p-6">
        <div className="mb-4 rounded-2xl border border-red-500/30 bg-red-500/10 p-4">
          <p className="text-red-200">{error || '音源情報が見つかりません'}</p>
        </div>
        <button
          onClick={loadMusicInfo}
          className="rounded-2xl bg-white px-4 py-2 text-slate-950"
        >
          再読み込み
        </button>
      </div>
    );
  }

  const maxDuration = musicInfo.duration_sec;
  const audioUrl = apiClient.resolveUrl(musicInfo.audio_url);
  
  // Calculate positions for timeline
  const startPercent = (startTime / maxDuration) * 100;
  const endPercent = (endTime / maxDuration) * 100;
  const currentPercent = (currentTime / maxDuration) * 100;

  return (
    <div className="flex h-full flex-col p-6 text-white">
      {/* Audio Player Controls */}
      <div className="space-y-4">
        <h3 className="text-lg font-semibold">音源プレビュー</h3>
        
        <audio
          ref={audioRef}
          src={audioUrl}
          preload="metadata"
          onPlay={() => setIsPlaying(true)}
          onPause={() => setIsPlaying(false)}
          onEnded={() => setIsPlaying(false)}
          onError={() => {
            setIsAudioReady(false);
            setIsPlaying(false);
            setError('音源を読み込めませんでした。再読み込みしてください。');
          }}
          onLoadedMetadata={(event) => {
            setIsAudioReady(true);
            const nextStart = pendingSeekRef.current ?? startTime;
            commitSeek(event.currentTarget, nextStart);
            setCurrentTime(nextStart);
          }}
        />

        <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-4">
          <div className="flex items-center justify-between text-sm text-white/80">
            <span>再生音量 / 書き出し音量</span>
            <span>{Math.round(volume * 100)}%</span>
          </div>
          <input
            type="range"
            min={0}
            max={2}
            step={0.05}
            value={volume}
            onChange={(event) => {
              const nextVolume = Number(event.target.value);
              setVolume(nextVolume);
              if (audioRef.current) {
                audioRef.current.volume = Math.min(1, nextVolume);
              }
            }}
            className="mt-3 w-full"
          />
          <p className="mt-2 text-xs text-white/45">
            ここで決めた音量が、プレビューと最終書き出しの両方に使われます。
          </p>
        </div>
        
        <div className="space-y-3">
          <div className="flex items-center justify-center gap-4">
            <button
              onClick={() => applySeek(startTime)}
              aria-label="先頭へ移動"
              className="flex h-10 w-10 items-center justify-center rounded-full border border-white/10 text-white/75"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true" className="h-4 w-4 fill-current">
                <path d="M7 6h2v12H7zM18 6v12l-8-6 8-6z" />
              </svg>
            </button>
            <button
              onClick={handlePlayPause}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-white text-lg text-slate-950"
              aria-label={isPlaying ? '一時停止' : '再生'}
            >
              {isPlaying ? (
                <svg viewBox="0 0 24 24" aria-hidden="true" className="h-5 w-5 fill-current">
                  <path d="M7 5h4v14H7zM13 5h4v14h-4z" />
                </svg>
              ) : (
                <svg viewBox="0 0 24 24" aria-hidden="true" className="ml-0.5 h-5 w-5 fill-current">
                  <path d="M8 5v14l11-7z" />
                </svg>
              )}
            </button>
            <button
              onClick={() => applySeek(endTime)}
              aria-label="末尾へ移動"
              className="flex h-10 w-10 items-center justify-center rounded-full border border-white/10 text-white/75"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true" className="h-4 w-4 fill-current">
                <path d="M15 6h2v12h-2zM6 6l8 6-8 6z" />
              </svg>
            </button>
          </div>

          <div className="text-center">
            <span className="text-sm text-white/60">
              {formatTime(currentTime)} / {formatTime(maxDuration)}
            </span>
          </div>
        </div>
      </div>

      {/* Combined Timeline */}
      <div className="mt-6 flex-1 space-y-4">
        <h3 className="text-lg font-semibold">トリム範囲設定</h3>
        <div className="rounded-2xl border border-amber-300/15 bg-amber-300/10 px-4 py-3">
          <p className="text-sm leading-6 text-amber-100/80">
            音源の始まりにトリミングの先頭を合わせると、編集の精度が上がります。
          </p>
        </div>
        
        <div className="space-y-2">
          {/* Timeline Track */}
          <div
            ref={timelineRef}
            className="relative h-16 cursor-pointer select-none rounded-2xl bg-white/5 touch-none"
            onClick={(e) => handleTimelineClick(e.clientX)}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
          >
            <div
              ref={timelineTrackRef}
              className="absolute inset-y-0 left-1.5 right-1.5"
            >
              {/* Full duration track */}
              <div className="absolute inset-0 rounded-2xl bg-white/5" />
              
              {/* Selected range overlay */}
              <div
                className="pointer-events-none absolute top-0 bottom-0 rounded-2xl bg-cyan-400/70"
                style={{
                  left: `${startPercent}%`,
                  width: `${endPercent - startPercent}%`
                }}
              />
              
              {/* Playback position indicator */}
              <div
                className="absolute top-0 bottom-0 w-0.5 bg-[#f5ef63]"
                style={{ left: `${currentPercent}%` }}
              />
              
              {/* Start handle */}
              <div
                className={`absolute top-0 bottom-0 z-10 w-3 cursor-ew-resize bg-cyan-300 ${isDragging === 'start' ? 'opacity-75' : ''}`}
                style={{ left: `${startPercent}%`, transform: 'translateX(-50%)' }}
                onPointerDown={(e) => {
                  e.stopPropagation();
                  e.preventDefault();
                  handleMouseDown('start');
                }}
              />
              
              {/* End handle */}
              <div
                className={`absolute top-0 bottom-0 z-10 w-3 cursor-ew-resize bg-cyan-300 ${isDragging === 'end' ? 'opacity-75' : ''}`}
                style={{ left: `${endPercent}%`, transform: 'translateX(-50%)' }}
                onPointerDown={(e) => {
                  e.stopPropagation();
                  e.preventDefault();
                  handleMouseDown('end');
                }}
              />
            </div>
            
            {/* Time labels */}
            <div className="absolute -bottom-6 left-0 text-xs text-white/45">0:00</div>
            <div className="absolute -bottom-6 right-0 text-xs text-white/45">{formatTime(maxDuration)}</div>
            <div
              className="absolute -top-6 text-xs font-medium text-cyan-300"
              style={{ left: `${startPercent}%`, transform: 'translateX(-50%)' }}
            >
              {formatTime(startTime)}
            </div>
            <div
              className="absolute -top-6 text-xs font-medium text-cyan-300"
              style={{ left: `${endPercent}%`, transform: 'translateX(-50%)' }}
            >
              {formatTime(endTime)}
            </div>
          </div>
          
          <div className="h-6" /> {/* Space for time labels */}
        </div>
        
      </div>

      {/* Single Action Button */}
      <div className="mt-6 flex justify-center">
        <button
          onClick={handleNext}
          disabled={saving}
          className="rounded-2xl bg-white px-8 py-3 text-lg font-medium text-slate-950 disabled:opacity-40"
        >
          {saving ? '保存中...' : '次へ（動画アップロード）'}
        </button>
      </div>

      {/* Error Message */}
      {error && (
        <div className="rounded-2xl border border-red-500/30 bg-red-500/10 p-3">
          <p className="text-sm text-red-200">{error}</p>
        </div>
      )}
    </div>
  );
}
