/**
 * Экран аналитического отчёта: графики метрик до/после (Recharts), история запусков
 * и экспорт отчёта в форматах JSON и PDF.
 */

import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";
import { Layout } from "../components/Layout";
import type { AnalysisRunDTO, JsonReportDTO } from "../types/api";

export const ReportPage: React.FC = () => {
  const { projectId = "", runId = "" } = useParams();

  const [report, setReport] = useState<JsonReportDTO | null>(null);
  const [runs, setRuns] = useState<AnalysisRunDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    Promise.all([api.getJsonReport(runId), api.listProjectRuns(projectId)])
      .then(([rep, history]) => {
        setReport(rep);
        setRuns(history);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Ошибка загрузки отчёта."))
      .finally(() => setLoading(false));
  }, [projectId, runId]);

  const handleExport = async (format: "json" | "pdf") => {
    setError(null);
    try {
      await api.downloadReport(runId, format);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка экспорта отчёта.");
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

  const chartData = report
    ? [
        {
          metric: "Средняя CC",
          До: report.metrics_before.avg_cyclomatic_complexity,
          После:
            report.metrics_after?.avg_cyclomatic_complexity ??
            report.metrics_before.avg_cyclomatic_complexity,
        },
        {
          metric: "Индекс MI",
          До: report.metrics_before.avg_maintainability_index,
          После:
            report.metrics_after?.avg_maintainability_index ??
            report.metrics_before.avg_maintainability_index,
        },
        {
          metric: "Число находок",
          До: report.metrics_before.total_findings,
          После:
            report.metrics_after?.total_findings ?? report.metrics_before.total_findings,
        },
      ]
    : [];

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
        <h1 style={{ margin: 0 }}>Отчёт и динамика метрик до / после</h1>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Link to={`/projects/${projectId}/runs/${runId}`} className="btn btn-secondary">
            Назад к находкам
          </Link>
          <button type="button" className="btn btn-secondary" onClick={handleDownloadCode}>
            Скачать код (ZIP)
          </button>
          <button type="button" className="btn" onClick={() => handleExport("json")}>
            Экспорт JSON
          </button>
          <button type="button" className="btn btn-success" onClick={() => handleExport("pdf")}>
            Экспорт PDF
          </button>
        </div>
      </div>

      {error && <div className="alert-error">{error}</div>}

      {loading || !report ? (
        <p>Загрузка отчёта...</p>
      ) : (
        <>
          <div className="grid-4">
            <div className="stat-card">
              <div className="stat-label">Применено патчей</div>
              <div className="stat-value" style={{ color: "var(--success)" }}>
                {report.patch_summary.applied}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Отклонено</div>
              <div className="stat-value">{report.patch_summary.rejected}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Откачено (небезопасно)</div>
              <div className="stat-value" style={{ color: "var(--danger)" }}>
                {report.patch_summary.rolled_back}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Ожидают решения</div>
              <div className="stat-value">{report.patch_summary.pending}</div>
            </div>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>Сравнение метрик качества кода (До / После)</h3>
            <div style={{ width: "100%", height: 320 }}>
              <ResponsiveContainer>
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="metric" />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="До" fill="#94a3b8" />
                  <Bar dataKey="После" fill="#2563eb" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>История запусков анализа проекта</h3>
            <table className="table">
              <thead>
                <tr>
                  <th>ID запуска</th>
                  <th>Дата</th>
                  <th>Модель ML</th>
                  <th>Находок (до)</th>
                  <th>Переход</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <code>{item.id.slice(0, 8)}</code>
                    </td>
                    <td>{new Date(item.started_at).toLocaleString("ru-RU")}</td>
                    <td>{item.model_version || "—"}</td>
                    <td>{item.metrics_before?.total_findings ?? 0}</td>
                    <td>
                      <Link to={`/projects/${projectId}/runs/${item.id}`}>Открыть</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Layout>
  );
};
