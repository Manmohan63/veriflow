export type ActionType = "click" | "type" | "assert_visible" | "done";
export type RunStatus = "idle" | "queued" | "running" | "passed" | "failed";
export type StepStatus = "running" | "passed" | "healed" | "failed";

export interface BoundingBox {
  x: number;
  y: number;
  width: number;
  height: number;
  center_x: number;
  center_y: number;
}

export interface InteractiveElement {
  element_id: number;
  tag: string;
  role: string;
  "aria-label"?: string | null;
  text: string;
  placeholder?: string | null;
  bounding_box: BoundingBox;
  css_selector: string;
}

export interface ConsoleErrorEntry {
  timestamp: string;
  level: "error" | "pageerror" | "warning";
  text: string;
  source_url?: string | null;
  line_number?: number | null;
  step_index: number;
}

export interface NetworkErrorEntry {
  timestamp: string;
  method: string;
  url: string;
  status?: number | null;
  failure_text?: string | null;
  resource_type: string;
  duration_ms?: number | null;
  step_index: number;
}

export interface SelectorHealedDiff {
  event: "SELECTOR_HEALED";
  step_index: number;
  action: ActionType;
  old_selector: string;
  new_selector: string;
  confidence: number;
  score_breakdown: Record<string, number>;
  matched_element: InteractiveElement;
  reason: string;
  timestamp: string;
}

export interface SavedStepSpec {
  action: ActionType;
  css_selector?: string;
  value?: string;
  press_enter?: boolean;
  expected_text?: string;
  target_role?: string;
  target_text?: string;
  target_aria_label?: string;
  expected_bbox?: BoundingBox | null;
  description?: string;
}

export interface ReplayStepItem {
  step_index: number;
  action: ActionType;
  status: StepStatus;
  selector_used?: string | null;
  planned_selector?: string | null;
  value?: string | null;
  expected_text?: string | null;
  confidence: number;
  reasoning: string;
  duration_ms: number;
  screenshot_base64?: string;
  screenshot_url?: string | null;
  bounding_box?: BoundingBox | null;
  viewport_width: number;
  viewport_height: number;
  healed: boolean;
  healed_diff?: SelectorHealedDiff | null;
  console_errors: ConsoleErrorEntry[];
  network_errors: NetworkErrorEntry[];
  error_message?: string | null;
}

export interface GeneratedCode {
  python: string;
  typescript: string;
}

export interface RunDetailResponse {
  id: string;
  url: string;
  flow: string;
  status: "queued" | "running" | "passed" | "failed";
  planner_mode: string;
  created_at: string;
  completed_at?: string | null;
  duration_ms: number;
  total_steps: number;
  steps: Array<{
    step_index: number;
    planned_action: {
      action: ActionType;
      css_selector?: string | null;
      value?: string | null;
      press_enter?: boolean;
      expected_text?: string | null;
      target_role?: string | null;
      target_text?: string | null;
      target_aria_label?: string | null;
      expected_bbox?: BoundingBox | null;
      confidence: number;
      reasoning: string;
    };
    status: "passed" | "healed" | "failed";
    selector_used?: string | null;
    healed_diff?: SelectorHealedDiff | null;
    screenshot_base64: string;
    screenshot_url?: string | null;
    console_errors: ConsoleErrorEntry[];
    network_errors: NetworkErrorEntry[];
    duration_ms: number;
    error_message?: string | null;
  }>;
  healed_selectors: SelectorHealedDiff[];
  console_errors: ConsoleErrorEntry[];
  network_errors: NetworkErrorEntry[];
  generated_code: GeneratedCode;
  summary: string;
  error?: string | null;
}

export interface MetricsSummary {
  total_runs: number;
  passed_runs: number;
  failed_runs: number;
  pass_rate: number;
  total_steps_executed: number;
  total_selectors_healed: number;
  self_healing_success_rate: number;
  avg_run_duration_ms: number;
  avg_step_confidence: number;
}

export interface UIGraphTransition {
  action: string;
  selector: string;
  button_text?: string;
  aria_label?: string | null;
  healed_from?: string[];
  flows?: string[];
  count?: number;
}

export interface UIGraphEdge {
  source: string;
  target: string;
  relation: string;
  transitions: Record<string, UIGraphTransition>;
}

export interface UIGraphPageNode {
  page_id: string;
  url: string;
  title?: string;
  flows?: string[];
  components?: Record<
    string,
    {
      selector: string;
      role: string;
      text: string;
      aria_label?: string | null;
      healed_from?: string[];
    }
  >;
}

export interface UIGraphSnapshot {
  backend: string;
  neo4j_configured: boolean;
  node_count: number;
  edge_count: number;
  pages: UIGraphPageNode[];
  edges: UIGraphEdge[];
  cypher_export: string[];
}

export interface RegressionImpactReport {
  query_selector?: string | null;
  query_component_text?: string | null;
  query_page_url?: string | null;
  backend: string;
  risk_level: "critical" | "high" | "medium" | "low" | "none";
  matched_selectors: string[];
  origin_pages: string[];
  downstream_pages: string[];
  impacted_flows: string[];
  summary: string;
}

export interface BugReportBundle {
  run_id: string;
  title: string;
  severity: string;
  priority: string;
  github_issue: {
    title: string;
    body: string;
    labels: string[];
  };
  jira_issue: {
    fields: Record<string, unknown>;
    markdown_description: string;
  };
}

export interface ChaosState {
  enabled: boolean;
  seed: string;
  simulateTelemetryGlitch: boolean;
  updatedAt: string;
}
