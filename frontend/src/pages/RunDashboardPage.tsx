/**
 * Главный рабочий экран: сводка метрик, фильтрация находок, просмотр кода и diff,
 * подтверждение (с верификацией в песочнице) или отклонение патчей.
 */

import React, { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { DiffViewer } from "../components/DiffViewer";
import { Layout } from "../components/Layout";
import type { AnalysisRunDTO, FindingDTO, VerificationLogDTO } from "../types/api";

const SMELL_LABELS: Record<string, string> = {
  long_method: "Длинный метод",
  god_class: "Большой класс (God Class)",
  long_parameter_list: "Длинный список параметров",
  deep_nesting: "Глубокая вложенность",
  dead_code: "Мёртвый код / импорты",
  duplicate_code: "Дублирование кода",
};

export const RunDashboardPage: React.FC = () => {
  const { projectId = "", runId = "" } = useParams();
  const navigate = useNavigate();

  const [run, setRun] = useState<AnalysisRunDTO | null>(null);
  const [findings, setFindings] = useState<FindingDTO[]>([]);
  const [selected, setSelected] = useState<FindingDTO | null>(null);
  const [fileCode, setFileCode] = useState<string>("");
  const [lastLog, setLastLog] = useState<VerificationLogDTO | null>(null);

  const [smellFilter, setSmellFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [sortOrder, setSortOrder] = useState("score_desc");

  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [reanalyzing, setReanalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [runs, items] = await Promise.all([
        api.listProjectRuns(projectId),
        api.listRunFindings(runId, {
          smell_type: smellFilter || undefined,
          priority: priorityFilter || undefined,
          sort: sortOrder,
        }),
      ]);
      const currentRun = runs.find((r) => r.id === runId) || null;
      setRun(currentRun);
      setFindings(items);
      if (items.length > 0) {
        setSelected((prev) => items.find((i) => i.id === prev?.id) || items[0]);
      } else {
        setSelected(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось загрузить результаты анализа.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, runId, smellFilter, priorityFilter, sortOrder]);

  useEffect(() => {
    if (!selected || !projectId) {
      setFileCode("");
      return;
    }
    api
      .getFileContent(projectId, selected.file_path)
      .then((res) => setFileCode(res.content))
      .catch(() => setFileCode("Не удалось загрузить исходный код файла."));
  }, [selected, projectId]);

  const handleApplyPatch = async (patchId: string) => {
    setActionLoading(true);
    setError(null);
    setNotice(null);
    setLastLog(null);
    try {
      const res = await api.applyPatch(patchId);
      setLastLog(res.verification);
      if (res.patch.status === "applied") {
        setNotice("Патч успешно применён и верифицирован.");
      } else {
        setError(
          `Верификация не пройдена (${res.verification.sandbox_status}). Выполнен автоматический откат.`
        );
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка применения патча.");
    } finally {
      setActionLoading(false);
    }
  };

  const handleRejectPatch = async (patchId: string) => {
    setActionLoading(true);
    setError(null);
    setNotice(null);
    try {
      await api.rejectPatch(patchId);
      setNotice("Предложение по рефакторингу отклонено.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка отклонения патча.");
    } finally {
      setActionLoading(false);
    }
  };

  const handleReanalyze = async () => {
    setReanalyzing(true);
    setError(null);
    setNotice(null);
    try {
      const newRun = await api.analyzeProject(projectId);
      navigate(`/projects/${projectId}/runs/${newRun.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка повторного анализа.");
    } finally {
      setReanalyzing(false);
    }
  };

  const handleDownloadCode = async () => {
    setError(null);
    try {
      await api.downloadProjectZip(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка скачивания архива.");
    }
  };

  const metrics = run?.metrics_after || run?.metrics_before;

  return (
    <Layout>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 12,
          marginBottom: 16,
        }}
      >
        <div>
          <h1 style={{ margin: 0 }}>Результаты анализа и рефакторинга</h1>
          <span style={{ color: "var(--muted)", fontSize: 13 }}>
            Модель ML: {run?.model_version || "—"}
          </span>
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Link to="/projects" className="btn btn-secondary">
            К проектам
          </Link>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={reanalyzing}
            onClick={handleReanalyze}
          >
            {reanalyzing ? "Анализ..." : "Повторить анализ"}
          </button>
          <button type="button" className="btn btn-success" onClick={handleDownloadCode}>
            Скачать код (ZIP)
          </button>
          <Link to={`/projects/${projectId}/runs/${runId}/report`} className="btn">
            Отчёт и графики до/после
          </Link>
        </div>
      </div>

      {error && <div className="alert-error">{error}</div>}
      {notice && <div className="alert-success">{notice}</div>}

      {metrics && (
        <div className="grid-4">
          <div className="stat-card">
            <div className="stat-label">Проанализировано файлов</div>
            <div className="stat-value">{metrics.analyzed_files}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Найдено запахов</div>
            <div className="stat-value">{metrics.total_findings}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Средняя сложность (CC)</div>
            <div className="stat-value">{metrics.avg_cyclomatic_complexity}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Индекс сопровождаемости (MI)</div>
            <div className="stat-value">{metrics.avg_maintainability_index}</div>
          </div>
        </div>
      )}

      <div className="card">
        <div className="filters-row">
          <div>
            <label htmlFor="f-smell">Тип запаха кода</label>
            <select
              id="f-smell"
              value={smellFilter}
              onChange={(e) => setSmellFilter(e.target.value)}
            >
              <option value="">Все типы</option>
              {Object.entries(SMELL_LABELS).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="f-prio">Приоритет ML</label>
            <select
              id="f-prio"
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value)}
            >
              <option value="">Любой</option>
              <option value="high">Высокий (High)</option>
              <option value="medium">Средний (Medium)</option>
              <option value="low">Низкий (Low)</option>
            </select>
          </div>
          <div>
            <label htmlFor="f-sort">Сортировка</label>
            <select
              id="f-sort"
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value)}
            >
              <option value="score_desc">Сначала высокий ML-приоритет</option>
              <option value="score_asc">Сначала низкий ML-приоритет</option>
              <option value="line_asc">По файлу и строке</option>
            </select>
          </div>
        </div>

        {loading ? (
          <p>Загрузка находок...</p>
        ) : findings.length === 0 ? (
          <p style={{ color: "var(--muted)" }}>Находок по заданным фильтрам не обнаружено.</p>
        ) : (
          <div className="dashboard-split">
            <div>
              {findings.map((item) => (
                <div
                  key={item.id}
                  className={`finding-item ${selected?.id === item.id ? "active" : ""}`}
                  onClick={() => setSelected(item)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") setSelected(item);
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                    <strong>{SMELL_LABELS[item.smell_type] || item.smell_type}</strong>
                    <span className={`badge badge-${item.priority}`}>
                      {item.priority.toUpperCase()} ({item.ml_score.toFixed(2)})
                    </span>
                  </div>
                  <div style={{ fontSize: 13, color: "var(--muted)", marginTop: 4 }}>
                    {item.file_path}:{item.start_line} — <code>{item.symbol_name}</code>
                  </div>
                  {item.patch && (
                    <div style={{ marginTop: 6 }}>
                      <span className="badge badge-status">
                        Патч: {item.patch.refactoring_type} ({item.patch.status})
                      </span>
                    </div>
                  )}
                </div>
              ))}
            </div>

            <div>
              {selected && (
                <div>
                  <h3 style={{ marginTop: 0 }}>
                    {selected.file_path}:{selected.start_line}–{selected.end_line} (
                    {selected.symbol_name})
                  </h3>

                  {selected.patch ? (
                    <div style={{ marginBottom: 18 }}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          marginBottom: 8,
                          flexWrap: "wrap",
                          gap: 8,
                        }}
                      >
                        <strong>
                          Предложенный рефакторинг: {selected.patch.refactoring_type} (
                          {selected.patch.status})
                        </strong>
                        <div style={{ display: "flex", gap: 8 }}>
                          <button
                            type="button"
                            className="btn btn-success"
                            disabled={actionLoading || selected.patch.status === "applied"}
                            onClick={() => handleApplyPatch(selected.patch!.id)}
                          >
                            {actionLoading ? "Верификация..." : "Применить (с проверкой)"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary"
                            disabled={actionLoading || selected.patch.status === "applied"}
                            onClick={() => handleRejectPatch(selected.patch!.id)}
                          >
                            Отклонить
                          </button>
                        </div>
                      </div>
                      <DiffViewer diffText={selected.patch.unified_diff} />
                    </div>
                  ) : (
                    <p style={{ color: "var(--muted)" }}>
                      Для данного запаха кода автоматический diff-патч не сформирован (требуется
                      ручной рефакторинг).
                    </p>
                  )}

                  {lastLog && (
                    <div style={{ marginBottom: 18 }}>
                      <h4>Журнал Docker-песочницы ({lastLog.sandbox_status})</h4>
                      <pre className="code-box" style={{ margin: 0 }}>
                        {lastLog.output_log || "(пустой вывод)"}
                      </pre>
                    </div>
                  )}

                  <h4>Исходный код файла ({selected.file_path})</h4>
                  <div className="code-box" role="region" aria-label="Исходный код файла">
                    {fileCode.split("\n").map((lineText, idx) => {
                      const lineNo = idx + 1;
                      const isHighlighted =
                        lineNo >= selected.start_line && lineNo <= selected.end_line;
                      return (
                        <div
                          key={lineNo}
                          className={`code-line ${isHighlighted ? "code-line-highlight" : ""}`}
                        >
                          <span className="code-line-num">{lineNo}</span>
                          <span>{lineText || " "}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </Layout>
  );
};
