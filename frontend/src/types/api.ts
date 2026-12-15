/**
 * TypeScript-интерфейсы DTO, соответствующие схемам Pydantic серверной части.
 */

export interface UserDTO {
  id: string;
  email: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface ProjectDTO {
  id: string;
  owner_id: string;
  name: string;
  source_type: "zip" | "git";
  source_url: string | null;
  created_at: string;
}

export interface MetricsSummary {
  total_files: number;
  analyzed_files: number;
  skipped_files: number;
  total_functions: number;
  total_classes: number;
  total_loc: number;
  avg_cyclomatic_complexity: number;
  avg_maintainability_index: number;
  total_findings: number;
  findings_by_smell: Record<string, number>;
}

export interface AnalysisRunDTO {
  id: string;
  project_id: string;
  status: string;
  metrics_before: MetricsSummary | null;
  metrics_after: MetricsSummary | null;
  model_version: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface PatchDTO {
  id: string;
  finding_id: string;
  refactoring_type: string;
  unified_diff: string;
  status: "pending" | "applied" | "rejected" | "rolled_back";
  updated_at: string;
}

export interface FindingDTO {
  id: string;
  run_id: string;
  file_path: string;
  symbol_name: string;
  start_line: number;
  end_line: number;
  smell_type: string;
  feature_vector: Record<string, number>;
  ml_score: number;
  priority: "high" | "medium" | "low";
  patch: PatchDTO | null;
}

export interface VerificationLogDTO {
  id: string;
  patch_id: string;
  sandbox_status: string;
  exit_code: number;
  duration_ms: number;
  output_log: string;
  created_at: string;
}

export interface PatchApplyResponse {
  patch: PatchDTO;
  verification: VerificationLogDTO;
  metrics_after: MetricsSummary | null;
}

export interface JsonReportDTO {
  run_id: string;
  project: { id: string; name: string; source_type: string };
  status: string;
  model_version: string | null;
  started_at: string | null;
  finished_at: string | null;
  metrics_before: MetricsSummary;
  metrics_after: MetricsSummary | null;
  patch_summary: {
    applied: number;
    rejected: number;
    rolled_back: number;
    pending: number;
  };
  findings: Array<{
    id: string;
    file_path: string;
    symbol_name: string;
    start_line: number;
    end_line: number;
    smell_type: string;
    ml_score: number;
    priority: string;
    patch: { id: string; refactoring_type: string; status: string } | null;
  }>;
}
