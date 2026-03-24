import {
  ProjectResponse,
  CreateProjectRequest,
  MusicFetchRequest,
  MusicRangeRequest,
  UploadVideosResponse,
  AutoEditResponse,
  AutoEditRequest,
  TimelineResponse,
  SaveTimelineRequest,
  TimelineRenderRequest,
  MusicInfoResponse,
  ProjectVideosResponse,
} from '@/types';

function getDefaultApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_BASE_URL) {
    return process.env.NEXT_PUBLIC_API_BASE_URL;
  }

  if (typeof window !== 'undefined') {
    const { protocol, hostname } = window.location;
    return `${protocol}//${hostname}:8000`;
  }

  return 'http://localhost:8000';
}

function getProjectTokenStorageKey(projectId: string): string {
  return `video_autocut_project_token:${projectId}`;
}

class ApiClient {
  private baseUrl: string;

  constructor(baseUrl: string = getDefaultApiBaseUrl()) {
    this.baseUrl = baseUrl;
  }

  private readProjectToken(projectId: string): string | null {
    if (typeof window === 'undefined') {
      return null;
    }
    return window.localStorage.getItem(getProjectTokenStorageKey(projectId));
  }

  private saveProjectToken(projectId: string, token?: string | null): void {
    if (typeof window === 'undefined' || !token) {
      return;
    }
    window.localStorage.setItem(getProjectTokenStorageKey(projectId), token);
  }

  private extractProjectId(endpoint: string): string | null {
    const match = endpoint.match(/^\/api\/projects\/([^/]+)/);
    return match ? match[1] : null;
  }

  private appendProjectToken(path: string): string {
    const projectId = this.extractProjectId(path);
    if (!projectId) {
      return path;
    }
    const token = this.readProjectToken(projectId);
    if (!token) {
      return path;
    }
    const separator = path.includes('?') ? '&' : '?';
    return `${path}${separator}project_token=${encodeURIComponent(token)}`;
  }

  private buildHeaders(endpoint: string, headers?: HeadersInit): HeadersInit {
    const merged = new Headers(headers ?? {});
    const projectId = this.extractProjectId(endpoint);
    if (projectId) {
      const token = this.readProjectToken(projectId);
      if (token) {
        merged.set('X-Project-Token', token);
      }
    }
    return merged;
  }

  private cacheProjectToken(payload: unknown): void {
    if (
      payload
      && typeof payload === 'object'
      && 'project' in payload
      && payload.project
      && typeof payload.project === 'object'
      && 'project_id' in payload.project
    ) {
      const project = payload.project as { project_id?: string; access_token?: string | null };
      if (project.project_id) {
        this.saveProjectToken(project.project_id, project.access_token);
      }
    }
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const url = `${this.baseUrl}${endpoint}`;
    console.log('API Request:', { method: options.method || 'GET', url, endpoint });
    
    const response = await fetch(url, {
      headers: {
        'Content-Type': 'application/json',
        ...Object.fromEntries(new Headers(this.buildHeaders(endpoint, options.headers)).entries()),
      },
      ...options,
    });

    console.log('API Response:', { status: response.status, ok: response.ok });

    if (!response.ok) {
      const errorText = await response.text();
      console.error('API Error:', { status: response.status, errorText });
      throw new Error(this.buildErrorMessage(response.status, errorText));
    }

    const payload = await response.json();
    this.cacheProjectToken(payload);
    return payload;
  }

  async createProject(request: CreateProjectRequest): Promise<ProjectResponse> {
    return this.request<ProjectResponse>('/api/projects', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async getProject(projectId: string): Promise<ProjectResponse> {
    return this.request<ProjectResponse>(`/api/projects/${projectId}`);
  }

  async fetchMusic(projectId: string, request: MusicFetchRequest): Promise<ProjectResponse> {
    return this.request<ProjectResponse>(`/api/projects/${projectId}/music/fetch`, {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async updateMusicRange(projectId: string, request: MusicRangeRequest): Promise<ProjectResponse> {
    return this.request<ProjectResponse>(`/api/projects/${projectId}/music-range`, {
      method: 'PATCH',
      body: JSON.stringify(request),
    });
  }

  async uploadVideos(projectId: string, files: File[]): Promise<UploadVideosResponse> {
    const formData = new FormData();
    files.forEach((file) => {
      formData.append('files', file);
    });

    const endpoint = `/api/projects/${projectId}/videos`;
    const response = await fetch(`${this.baseUrl}${endpoint}`, {
      method: 'POST',
      headers: this.buildHeaders(endpoint),
      body: formData,
    });

    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(this.buildErrorMessage(response.status, errorText));
    }

    const payload = await response.json();
    this.cacheProjectToken(payload);
    return payload;
  }

  async getProjectVideos(projectId: string): Promise<ProjectVideosResponse> {
    return this.request<ProjectVideosResponse>(`/api/projects/${projectId}/videos`);
  }

  async runAutoEdit(projectId: string, request: AutoEditRequest): Promise<AutoEditResponse> {
    return this.request<AutoEditResponse>(`/api/projects/${projectId}/auto-edit`, {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async getTimeline(projectId: string): Promise<TimelineResponse> {
    return this.request<TimelineResponse>(`/api/projects/${projectId}/timeline`);
  }

  async saveTimeline(projectId: string, request: SaveTimelineRequest): Promise<TimelineResponse> {
    return this.request<TimelineResponse>(`/api/projects/${projectId}/timeline`, {
      method: 'PUT',
      body: JSON.stringify(request),
    });
  }

  async renderFromTimeline(projectId: string, request: TimelineRenderRequest): Promise<AutoEditResponse> {
    return this.request<AutoEditResponse>(`/api/projects/${projectId}/timeline/render`, {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async startRenderFromTimeline(projectId: string, request: TimelineRenderRequest): Promise<ProjectResponse> {
    return this.request<ProjectResponse>(`/api/projects/${projectId}/timeline/render/start`, {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  async healthCheck(): Promise<{ status: string }> {
    return this.request<{ status: string }>('/health');
  }

  async getMusicInfo(projectId: string): Promise<MusicInfoResponse> {
    return this.request<MusicInfoResponse>(`/api/projects/${projectId}/music`);
  }

  getMusicFileUrl(projectId: string): string {
    const token = this.readProjectToken(projectId);
    const suffix = token ? `?project_token=${encodeURIComponent(token)}` : '';
    return `${this.baseUrl}/api/projects/${projectId}/music/file${suffix}`;
  }

  getOutputFileUrl(projectId: string): string {
    const token = this.readProjectToken(projectId);
    const suffix = token ? `?project_token=${encodeURIComponent(token)}` : '';
    return `${this.baseUrl}/api/projects/${projectId}/output/file${suffix}`;
  }

  getPreviewFileUrl(projectId: string): string {
    const token = this.readProjectToken(projectId);
    const suffix = token ? `?project_token=${encodeURIComponent(token)}` : '';
    return `${this.baseUrl}/api/projects/${projectId}/preview/file${suffix}`;
  }

  resolveUrl(path: string): string {
    if (/^https?:\/\//.test(path)) {
      return path;
    }
    return `${this.baseUrl}${this.appendProjectToken(path)}`;
  }

  private buildErrorMessage(status: number, errorText: string): string {
    try {
      const parsed = JSON.parse(errorText) as {
        detail?: string | { message?: string; detail?: string; error?: string };
      };

      if (typeof parsed.detail === 'string') {
        return parsed.detail;
      }

      if (parsed.detail?.message && parsed.detail?.detail) {
        return `${parsed.detail.message} (${parsed.detail.detail})`;
      }

      if (parsed.detail?.message) {
        return parsed.detail.message;
      }
    } catch {
      // fall through to raw message
    }

    return `API Error: ${status} - ${errorText}`;
  }
}

export const apiClient = new ApiClient();
export default apiClient;
