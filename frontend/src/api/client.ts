/**
 * Централизованный HTTP-клиент для взаимодействия с REST API FastAPI (/api/v1).
 * Автоматически подставляет заголовок Authorization: Bearer <JWT> и обрабатывает ошибки.
 */

import type {
  AnalysisRunDTO,
  FindingDTO,
  JsonReportDTO,
  PatchApplyResponse,
  PatchDTO,
  ProjectDTO,
  TokenResponse,
  UserDTO,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";
const TOKEN_KEY = "kr_access_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let message = `Ошибка сервера (${response.status})`;
    try {
      const errBody = await response.json();
      if (typeof errBody?.detail === "string") {
        message = errBody.detail;
      } else if (Array.isArray(errBody?.detail) && errBody.detail[0]?.msg) {
        message = errBody.detail[0].msg;
      }
    } catch {
      // Оставляем базовое сообщение, если тело ответа не JSON
    }
    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  register(email: string, password: string): Promise<UserDTO> {
    return request<UserDTO>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  },

  login(email: string, password: string): Promise<TokenResponse> {
    return request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  },

  me(): Promise<UserDTO> {
    return request<UserDTO>("/auth/me");
  },

  listProjects(): Promise<ProjectDTO[]> {
    return request<ProjectDTO[]>("/projects");
  },

  uploadProjectZip(name: string, file: File): Promise<ProjectDTO> {
    const form = new FormData();
    form.append("name", name);
    form.append("file", file);
    return request<ProjectDTO>("/projects/upload", {
      method: "POST",
      body: form,
    });
  },

  importProjectGit(name: string, repoUrl: string): Promise<ProjectDTO> {
    return request<ProjectDTO>("/projects/git", {
      method: "POST",
      body: JSON.stringify({ name, repo_url: repoUrl }),
    });
  },

  deleteProject(projectId: string): Promise<void> {
    return request<void>(`/projects/${projectId}`, { method: "DELETE" });
  },

  analyzeProject(projectId: string): Promise<AnalysisRunDTO> {
    return request<AnalysisRunDTO>(`/projects/${projectId}/analyze`, {
      method: "POST",
    });
  },

  listProjectRuns(projectId: string): Promise<AnalysisRunDTO[]> {
    return request<AnalysisRunDTO[]>(`/projects/${projectId}/runs`);
  },

  listRunFindings(
    runId: string,
    params: { smell_type?: string; priority?: string; sort?: string } = {}
  ): Promise<FindingDTO[]> {
    const query = new URLSearchParams();
    if (params.smell_type) query.set("smell_type", params.smell_type);
    if (params.priority) query.set("priority", params.priority);
    if (params.sort) query.set("sort", params.sort);
    const qs = query.toString() ? `?${query.toString()}` : "";
    return request<FindingDTO[]>(`/runs/${runId}/findings${qs}`);
  },

  getFileContent(projectId: string, filePath: string): Promise<{ file_path: string; content: string }> {
    const qs = new URLSearchParams({ path: filePath }).toString();
    return request<{ file_path: string; content: string }>(
      `/projects/${projectId}/files/content?${qs}`
    );
  },

  applyPatch(patchId: string): Promise<PatchApplyResponse> {
    return request<PatchApplyResponse>(`/patches/${patchId}/apply`, {
      method: "POST",
    });
  },

  rejectPatch(patchId: string): Promise<PatchDTO> {
    return request<PatchDTO>(`/patches/${patchId}/reject`, {
      method: "POST",
    });
  },

  getJsonReport(runId: string): Promise<JsonReportDTO> {
    return request<JsonReportDTO>(`/runs/${runId}/report?format=json`);
  },

  async downloadReport(runId: string, format: "json" | "pdf"): Promise<void> {
    const token = getStoredToken();
    const response = await fetch(`${API_BASE}/runs/${runId}/report?format=${format}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) {
      throw new Error(`Не удалось скачать отчёт (${response.status})`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `report_${runId.slice(0, 8)}.${format}`;
    anchor.click();
    URL.revokeObjectURL(url);
  },

  async downloadProjectZip(projectId: string): Promise<void> {
    const token = getStoredToken();
    const response = await fetch(`${API_BASE}/projects/${projectId}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) {
      throw new Error(`Не удалось скачать архив проекта (${response.status})`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `project_${projectId.slice(0, 8)}_refactored.zip`;
    anchor.click();
    URL.revokeObjectURL(url);
  },
};
