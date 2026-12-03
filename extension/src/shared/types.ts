export interface Verdict {
  status_code: 10;
  status_msg?: string;
  status_runtime?: string;
  status_memory?: string;
  runtime_percentile?: number;
  memory_percentile?: number;
  total_correct?: number;
  total_testcases?: number;
}

export interface AcceptedPayload extends Partial<Omit<Verdict, "status_code">> {
  submission_id: string;
  slug: string;
  status_code: 10;
  status_msg?: string;
  lang?: string;
  pretty_lang?: string;
  question_id?: string | number;
  status_runtime?: string;
  status_memory?: string;
  runtime_percentile?: number;
  memory_percentile?: number;
  total_correct?: number;
  total_testcases?: number;
}

export interface SubmissionDetails {
  code: string;
  statusCode?: number;
  lang: string;
  langVerbose: string;
  title: string;
  titleSlug: string;
  difficulty: string;
  questionId: string;
  tags: string[];
}

export interface ScoreEvidence {
  check: string;
  lines: number[];
  line_hashes: string[];
  quote: string | null;
}

export interface LedgerItem {
  check: string;
  sev: number;
  points: number;
  lines: number[];
  why: string;
  fix: string;
}

export interface ScoreStrength {
  check: string;
  lines: number[];
  quote: string | null;
  why: string;
}

export interface ScoreAdjustment {
  name: string;
  effect: number;
}

export interface DimensionScore {
  value: number;
  base: number;
  ledger: LedgerItem[];
  strengths: ScoreStrength[];
  adjustments: ScoreAdjustment[];
  confidence: "high" | "low" | "provisional" | "disputed";
  reason: string;
  evidence: ScoreEvidence[];
}

export interface Scores {
  quality: DimensionScore;
  readability: DimensionScore;
  concept: DimensionScore;
}

export interface LegacyScores {
  quality: number;
  readability: number;
  concept: number;
}

export interface Complexity {
  time: string;
  space: string;
  label: "agree" | "llm_only" | "disputed";
  rung: string | null;
  confidence: "high" | "low" | "provisional" | "disputed";
}

export interface SuggestedApproach {
  approach: string;
  time: string;
  space: string;
}

export interface Concept {
  name: string;
  why: string;
  patternTag: string;
}

export interface Hints {
  repeatedWork: string | null;
  bottleneck: string | null;
  structure: string | null;
}

export interface AnalyzeHistoryItem {
  submission_id: string;
  scores: LegacyScores;
  time_complexity: string;
  space_complexity: string;
  rubric_version: string;
  prompt_version?: string;
  model?: string;
  ladder_version?: string;
  dimensions?: Scores | LegacyScores;
}

export interface AnalyzeBody {
  submission_id: string;
  slug: string;
  title: string;
  difficulty: string;
  topic_tags: string[];
  lang: string;
  code: string;
  verdict: Omit<Verdict, "status_code" | "status_msg">;
  history: AnalyzeHistoryItem[];
  keep_code: boolean;
}

export interface AnalyzeRequest extends AnalyzeBody {
  install_id: string;
}

export interface AnalyzeResponse {
  rubric_version: string;
  prompt_version: string;
  model: string;
  ladder_version: string;
  analysis: string;
  scores: Scores;
  complexity: Complexity;
  suggested: SuggestedApproach;
  concepts: Concept[];
  recommendations: string[];
  hints: Hints;
  hint: string | null;
  deltas: Record<string, string>;
  validation: {
    dropped_findings: number;
    finding_candidates: number;
    judge_calls: number;
    complexity_escalated: boolean;
  };
}

export interface StoredResult extends Omit<AnalyzeResponse, "scores"> {
  scores: Scores | LegacyScores;
  slug: string;
  title: string;
  lang: string;
  difficulty: string;
  submission_id: string;
  ts: number;
  verdict: Verdict;
}

export interface RuntimeAnalyzeMessage {
  type: "ANALYZE";
  body: AnalyzeBody;
}

export type RuntimeAnalyzeResponse =
  | { ok: true; data: AnalyzeResponse }
  | { ok: false; error: { code: string; message: string } };
