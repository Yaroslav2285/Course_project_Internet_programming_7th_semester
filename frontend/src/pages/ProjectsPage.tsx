/**
 * Страница управления проектами: загрузка ZIP, импорт Git URL, запуск анализа и удаление.
 */

import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { Layout } from "../components/Layout";
import type { ProjectDTO } from "../types/api";

const MAX_ZIP_BYTES = 20 * 1024 * 1024;

export const ProjectsPage: React.FC = () => {
  const [projects, setProjects] = useState<ProjectDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Поля формы загрузки ZIP
  const [zipName, setZipName] = useState("");
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  // Поля формы импорта Git
  const [gitName, setGitName] = useState("");
  const [gitUrl, setGitUrl] = useState("");
  const [importing, setImporting] = useState(false);

  const [analyzingId, setAnalyzingId] = useState<string | null>(null);
  const navigate = useNavigate();

  const loadProjects = async () => {
    setLoading(true);
    try {
      const list = await api.listProjects();
      setProjects(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось загрузить проекты.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  const handleZipUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    if (!zipFile) {
      setError("Выберите ZIP-архив проекта.");
      return;
    }
    if (!zipFile.name.toLowerCase().endsWith(".zip")) {
      setError("Допускается загрузка только файлов с расширением .zip.");
      return;
    }
    if (zipFile.size > MAX_ZIP_BYTES) {
      setError("Размер архива превышает лимит 20 МБ.");
      return;
    }

    setUploading(true);
    try {
      await api.uploadProjectZip(zipName.trim(), zipFile);
      setZipName("");
      setZipFile(null);
      setNotice("Проект успешно загружен.");
      await loadProjects();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка загрузки архива.");
    } finally {
      setUploading(false);
    }
  };

  const handleGitImport = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    if (!gitUrl.trim().startsWith("https://")) {
      setError("Разрешены только публичные HTTPS-ссылки на Git-репозитории.");
      return;
    }

    setImporting(true);
    try {
      await api.importProjectGit(gitName.trim(), gitUrl.trim());
      setGitName("");
      setGitUrl("");
      setNotice("Репозиторий успешно импортирован.");
      await loadProjects();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка импорта репозитория.");
    } finally {
      setImporting(false);
    }
  };

  const handleAnalyze = async (projectId: string) => {
    setError(null);
    setAnalyzingId(projectId);
    try {
      const run = await api.analyzeProject(projectId);
      navigate(`/projects/${projectId}/runs/${run.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка запуска анализа.");
    } finally {
      setAnalyzingId(null);
    }
  };

  const handleDelete = async (projectId: string) => {
    setError(null);
    try {
      await api.deleteProject(projectId);
      setProjects((prev) => prev.filter((p) => p.id !== projectId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка удаления проекта.");
    }
  };

  return (
    <Layout>
      <h1>Проекты legacy-кода</h1>
      {error && <div className="alert-error">{error}</div>}
      {notice && <div className="alert-success">{notice}</div>}

      <div className="grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Загрузка ZIP-архива (.py проект)</h3>
          <form onSubmit={handleZipUpload}>
            <div className="form-group">
              <label htmlFor="zip-name">Название проекта</label>
              <input
                id="zip-name"
                type="text"
                required
                value={zipName}
                onChange={(e) => setZipName(e.target.value)}
                placeholder="Например: Sample Legacy Service"
              />
            </div>
            <div className="form-group">
              <label htmlFor="zip-file">ZIP-архив (до 20 МБ)</label>
              <input
                id="zip-file"
                type="file"
                accept=".zip"
                required
                onChange={(e) => setZipFile(e.target.files?.[0] || null)}
              />
            </div>
            <button type="submit" className="btn" disabled={uploading}>
              {uploading ? "Загрузка..." : "Загрузить ZIP"}
            </button>
          </form>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Импорт публичного Git-репозитория</h3>
          <form onSubmit={handleGitImport}>
            <div className="form-group">
              <label htmlFor="git-name">Название проекта</label>
              <input
                id="git-name"
                type="text"
                required
                value={gitName}
                onChange={(e) => setGitName(e.target.value)}
                placeholder="Например: Open Source Python App"
              />
            </div>
            <div className="form-group">
              <label htmlFor="git-url">HTTPS URL репозитория</label>
              <input
                id="git-url"
                type="url"
                required
                value={gitUrl}
                onChange={(e) => setGitUrl(e.target.value)}
                placeholder="https://github.com/org/repo.git"
              />
            </div>
            <button type="submit" className="btn" disabled={importing}>
              {importing ? "Клонирование..." : "Импортировать Git"}
            </button>
          </form>
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Список загруженных проектов</h3>
        {loading ? (
          <p>Загрузка списка проектов...</p>
        ) : projects.length === 0 ? (
          <p style={{ color: "var(--muted)" }}>
            Проекты пока не загружены. Добавьте ZIP-архив или публичный Git-репозиторий выше.
          </p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Название</th>
                <th>Источник</th>
                <th>Дата создания</th>
                <th>Действия</th>
              </tr>
            </thead>
            <tbody>
              {projects.map((proj) => (
                <tr key={proj.id}>
                  <td>
                    <strong>{proj.name}</strong>
                  </td>
                  <td>
                    <span className="badge badge-status">{proj.source_type.toUpperCase()}</span>
                  </td>
                  <td>{new Date(proj.created_at).toLocaleString("ru-RU")}</td>
                  <td style={{ display: "flex", gap: 8 }}>
                    <button
                      type="button"
                      className="btn"
                      disabled={analyzingId === proj.id}
                      onClick={() => handleAnalyze(proj.id)}
                    >
                      {analyzingId === proj.id ? "Анализ..." : "Анализировать"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger"
                      onClick={() => handleDelete(proj.id)}
                    >
                      Удалить
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Layout>
  );
};
