// Mirrors src/schemas.py. Keep in sync; the Python models are authoritative.

export interface ResumeLine {
  id: string;
  text: string;
  section: string;
}

export interface Resume {
  text: string;
  sections: Record<string, string>;
  skills_all: string[];
  skills_section: string[];
  lines: ResumeLine[];
}

export type JobSource = "greenhouse" | "lever" | "ashby" | "url" | "text" | "file";

export interface Job {
  id: string;
  title: string;
  company: string;
  text: string;
  skills: string[];
  url?: string | null;
  location?: string | null;
  source: JobSource;
}

export type RequirementKind = "must" | "nice";
export type RequirementCategory = "skill" | "years" | "degree" | "cert" | "location" | "other";
export type JudgmentStatus = "met" | "partial" | "gap";

export interface Requirement {
  id: string;
  text: string;
  kind: RequirementKind;
  category: RequirementCategory;
  skills: string[];
}

export interface RequirementJudgment {
  requirement_id: string;
  status: JudgmentStatus;
  resume_line_ids: string[];
  reason: string;
}

export interface FitReport {
  job_id: string;
  requirements: Requirement[];
  judgments: RequirementJudgment[];
  fit_score: number;
  must_have_gaps: number;
  method: "requirements" | "fallback_hybrid";
}

export interface RankedJob {
  job_id: string;
  title: string;
  company: string;
  final_score: number;
  score: number;
  semantic_score: number;
  matched_skills: string[];
  missing_skills: string[];
}

export type FlagKind =
  | "unsupported_number"
  | "unsupported_entity"
  | "unsupported_skill"
  | "invalid_citation";

export interface GroundingFlag {
  kind: FlagKind;
  text: string;
  message: string;
}

export interface TailoredBullet {
  id: string;
  source_line_ids: string[];
  original: string;
  rewritten: string;
  requirement_ids: string[];
  flags: GroundingFlag[];
}

export interface TailorResult {
  job_id: string;
  bullets: TailoredBullet[];
  dropped: number;
}

export interface CoverLetter {
  job_id: string;
  text: string;
  flags: GroundingFlag[];
}

export interface LearningResource {
  skill: string;
  title: string;
  url: string;
  type: string;
}

export interface MarketGap {
  skill: string;
  jobs_missing: number;
  jobs_unlocked: number;
  total_score_gain: number;
  job_ids: string[];
  resources: LearningResource[];
}

export interface MarketGapReport {
  threshold: number;
  gaps: MarketGap[];
  method: "requirements" | "skills_only";
}

export interface HealthResponse {
  status: string;
  llm: boolean;
  version: string;
}

export interface JobsImportResponse {
  jobs: Job[];
  skipped: number;
}
