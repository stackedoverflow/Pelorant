// The shapes of `report` and `report_questions` in contracts/records.schema.json.
export type Decision = "promote" | "roll_back" | "hold" | "inconclusive";
export type RowState = "better" | "no_worse" | "unclear" | "worse" | "too_few" | "not_judged";
export type LostAt =
  "retrieval" | "access" | "reranking" | "packing" | "refusal" | "generation" | "failed" | "cache";
export type Change = "fixed" | "introduced" | "still_failing" | "still_right" | "not_compared";

export interface Row {
  group: string;
  label: string;
  critical: boolean;
  questions: number;
  units: number;
  live: number | null;
  candidate: number | null;
  change: number | null;
  lower: number | null;
  upper: number | null;
  alarm_upper: number | null;
  margin_bp: number | null;
  state: RowState;
}

export interface Reason {
  code: string;
  met: boolean;
  value?: number | string | null;
  line?: number | null;
  group?: string;
}

export interface Interval {
  series: "primary" | "group" | "latency";
  group?: string;
  units: number;
  mean: number | null;
  lower: number;
  upper: number;
  alarm_upper: number;
  line: number;
  crossed: boolean;
}

export interface Look {
  look: number;
  units: number;
  decision: Decision;
  intervals: Interval[];
}

export interface GateDecision {
  decision_id: string;
  run_id: string;
  config_sha256: string;
  stage: "offline" | "canary";
  decision: Decision;
  look: number;
  units: number;
  decided_at: string;
  reasons: Reason[];
  units_needed?: number;
  looks: Look[];
}

export interface GateConfig {
  schema_version: 1;
  mode: "improve" | "no_worse";
  primary_metric: string;
  margin_bp: number;
  critical_groups: { group: string; margin_bp: number }[];
  max_units: number;
  min_units: number;
  look_every: number;
  seed: number;
  latency_budget_ms: number;
  latency_margin_bp: number;
  cost_budget_nano_per_answer: number;
  label_share_bp: number;
  hard_checks: string[];
}

export interface EvalRun {
  run_id: string;
  org_id: string;
  domain_id: string;
  /** "single" is a run of one release, which has nothing to be compared with. */
  kind?: string;
  state: "queued" | "running" | "complete" | "incomplete" | "failed";
  live_release: string | null;
  candidate_release: string | null;
  test_set: string;
  test_set_version: string;
  generated_share_bp: number;
  accepted_share_bp: number;
  judge_version: string | null;
  metric_version: string;
  code_version: string;
  seed: number;
  hardware: string;
  started_at: string;
  finished_at: string | null;
  cost_nano: number;
  sealed_looks: number;
  /** Missing in older runs, as is `gate_changed`. */
  sealed_readers?: number;
  gate_changed?: string[];
  data: "measured" | "fixture";
  traffic: "test_set" | "real" | "replayed" | "simulated";
  trace_complete_bp: number;
  incomplete_reason?: string;
  amended?: string[];
}

export interface HardCheck {
  check: string;
  state: "pass" | "fail" | "not_run";
  detail?: string;
  attempts?: number;
  run_id?: string;
}

export interface SpeedCost {
  measure: string;
  unit: "ms" | "nano_usd" | "tokens";
  live: number | null;
  candidate: number | null;
  budget: number | null;
}

/** Share of questions answered within the time budget, as the gate judges it. */
export interface OnTime {
  budget_ms: number;
  margin_bp: number;
  units: number;
  live: number | null;
  candidate: number | null;
  change: number | null;
  lower: number | null;
  upper: number | null;
  alarm_upper: number | null;
}

export interface StageMetric {
  stage: string;
  metric: string;
  k: number | null;
  group: string;
  units: number;
  value: number | null;
  lower: number | null;
  upper: number | null;
  method: "bootstrap" | "wilson" | "none";
}

export interface Report {
  stage_metrics: { live: StageMetric[]; candidate: StageMetric[] };
  on_time: OnTime | null;
  run: EvalRun;
  config: GateConfig | null;
  decision: GateDecision | null;
  rows: Row[];
  manifest_changes: { path: string; before: string | null; after: string | null }[];
  hard_checks: HardCheck[];
  questions_changed: { fixed: number; introduced: number; still_failing: number; still_right: number };
  speed_cost: SpeedCost[];
  judge: {
    name: string;
    calibrated: boolean;
    labels: number;
    sensitivity: number | null;
    specificity: number | null;
  } | null;
  names: { organisation: string; domain: string; live: string | null; candidate: string | null };
  updated_at: string;
}

export interface Side {
  verdict: "right" | "wrong" | "unclear" | "failed" | "not_run";
  read: string;
  trace_id: string | null;
  score: number | null;
  /** Whether the app declined. Missing when nothing recorded it. */
  declined?: boolean;
}

export interface Question {
  question_id: string;
  question: string;
  groups: string[];
  /** The answer key in words. For people only: code reads `should_refuse`. */
  expected: string;
  should_refuse: boolean;
  live: Side;
  candidate: Side;
  change: Change;
  lost_at: LostAt | null;
  not_compared_because: "not_reached" | "result_missing" | null;
}

export interface Questions {
  group: string;
  total: number;
  items: Question[];
  next_cursor?: string;
}
