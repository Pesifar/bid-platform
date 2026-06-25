export type BidStatus =
  | "uploaded"
  | "parsed"
  | "scored"
  | "confirmed"
  | "generating"
  | "draft_ready"
  | "reviewed"
  | "finalized"
  | "failed";

export interface BidTask {
  id: string;
  filename: string;
  status: BidStatus;
  total_score?: number;
  domain?: string;
  parse_mode?: string;
  recommend_bid?: boolean;
  has_output: boolean;
  created_at: string;
  updated_at: string;
}

export interface RequirementItem {
  id: string;
  section: string;
  title: string;
  description: string;
  score?: number;
  is_mandatory: boolean;
}

export interface MatchedAsset {
  asset_id: string;
  title: string;
  file_path?: string;
  confidence: number;
  match_type: string;
}

export interface ScoringItem {
  requirement: RequirementItem;
  satisfied: boolean;
  estimated_score: number;
  matched_assets: MatchedAsset[];
  gap_reason?: string;
  match_confidence: number;
}

export interface ScoringResult {
  task_id: string;
  total_score: number;
  max_score: number;
  pass_threshold?: number;
  recommend_bid: boolean;
  recommend_reason: string;
  items: ScoringItem[];
  mandatory_gap_count: number;
  section_scores: Array<{
    section: string;
    estimated_score: number;
    max_score: number;
    satisfaction_rate: number;
  }>;
}

export interface ScoringSummary {
  task_id: string;
  total_score: number;
  max_score: number;
  score_rate: number;
  recommend_bid: boolean;
  recommend_reason: string;
  mandatory_gap_count: number;
  satisfied_count: number;
  total_requirements: number;
}

export interface OutlineChapter {
  chapter: number;
  title: string;
  module: string;
  sections: Array<{
    index: string;
    id: string;
    title: string;
    section: string;
    score?: number;
    is_mandatory: boolean;
    module: string;
    satisfied?: boolean;
    status: string;
    matched_assets: Array<{ title: string; file_path?: string }>;
  }>;
}

export interface OutlineResponse {
  task_id: string;
  chapters: OutlineChapter[];
  total_sections: number;
  ready_sections: number;
  gap_sections: number;
}

export interface RiskFinding {
  rule_id: string;
  name: string;
  level: string;
  message: string;
  items: Array<{ title: string; section: string; gap_reason?: string }>;
}

export interface RiskReviewResponse {
  task_id: string;
  passed: boolean;
  risk_level: string;
  finding_count: number;
  high_risk_count: number;
  findings: RiskFinding[];
  recommendation: string;
}

export interface BusinessChecklistResponse {
  task_id: string;
  categories: Record<
    string,
    Array<{
      id: string;
      title: string;
      description: string;
      is_mandatory: boolean;
      satisfied?: boolean;
      status: string;
      materials: Array<{ title: string; path?: string }>;
    }>
  >;
  summary: {
    total_items: number;
    ready_items: number;
    missing_items: number;
    completion_rate: number;
  };
}

export interface BidOutputResponse {
  task_id: string;
  status: string;
  output_mode: string;
  merged?: string;
  total_gaps: number;
  modules: Array<{
    module: string;
    path: string;
    item_count: number;
    gap_count: number;
  }>;
  evidence_chains: Array<{
    requirement: string;
    case: string;
    complete: boolean;
    completion_rate: number;
  }>;
}

export interface KnowledgeStats {
  assets_by_category: Record<string, number>;
  total_chunks: number;
  pending_review: number;
  historical_packages: number;
  search_backend: string;
}

export interface ComprehensiveReviewResponse {
  task_id: string;
  passed: boolean;
  risk_level: string;
  checklist_completion_rate: number;
  template_coverage_rate: number;
  mandatory_gap_count: number;
  risk: RiskReviewResponse;
  checklist: BusinessChecklistResponse;
  template_slots: Array<{ slot: string; covered: boolean }>;
  recommendation: string;
}

export interface BidEvaluationResponse {
  task_id: string;
  total_score: number;
  max_score: number;
  score_rate: number;
  pass_threshold?: number;
  mandatory_gap_count: number;
  recommend_bid: boolean;
  recommend_reason: string;
  tier: "bid" | "caution" | "reject";
  tier_label: string;
  section_scores: ScoringResult["section_scores"];
  key_gaps: Array<{
    id: string;
    title: string;
    section: string;
    score?: number;
    estimated_score: number;
    is_mandatory: boolean;
    gap_reason: string;
  }>;
  qualification_gaps: BidEvaluationResponse["key_gaps"];
  case_gaps: BidEvaluationResponse["key_gaps"];
  deposit_info?: Record<string, unknown>;
  template_coverage: Array<{ slot: string; covered: boolean }>;
  satisfied_count: number;
  total_requirements: number;
}

export interface DuplicateCheckResponse {
  task_id: string;
  checked_items: number;
  historical_packages: number;
  finding_count: number;
  high_risk_count: number;
  passed: boolean;
  findings: Array<{
    requirement_id: string;
    requirement_title: string;
    section: string;
    matched_asset: string;
    historical_package: string;
    historical_file: string;
    similarity: number;
    risk_level: string;
    snippet: string;
  }>;
  recommendation: string;
}

export interface EvidenceChainItem {
  requirement_title: string;
  case_title: string;
  case_file?: string;
  mode: string;
  complete: boolean;
  completion_rate: number;
  steps: Array<{
    step_id: string;
    name: string;
    satisfied: boolean;
    source_text?: string;
    image_path?: string;
    file_path?: string;
    gap_reason?: string;
  }>;
}

export interface EvidenceChainListResponse {
  task_id: string;
  chains: EvidenceChainItem[];
  complete_count: number;
  total_count: number;
}

export interface TenderDiffResponse {
  task_id: string;
  current_requirement_count: number;
  comparisons: Array<{
    package_id: string;
    package_name: string;
    domain?: string;
    tender_file?: string;
    current_count: number;
    historical_count: number;
    common_count: number;
    added_requirements: string[];
    removed_requirements: string[];
    change_rate: number;
  }>;
  summary: string;
}

export interface TenderParseResult {
  requirements: RequirementItem[];
  template_structure: string[];
  deposit_info?: Record<string, unknown>;
  max_score: number;
  pass_threshold?: number;
  source_filename: string;
  parse_mode: string;
  summary?: Record<string, unknown>;
}

export type TaskTab =
  | "parse"
  | "outline"
  | "score"
  | "evaluation"
  | "review"
  | "duplicate"
  | "evidence"
  | "diff"
  | "generate";

export interface ParseAndScoreResult {
  parse: TenderParseResult;
  scoring: ScoringResult;
  summary: ScoringSummary;
}

export type WorkflowStep =
  | "upload"
  | "parse"
  | "outline"
  | "score"
  | "checklist"
  | "risk"
  | "confirm"
  | "generate"
  | "download";

export interface ImageAsset {
  id: string;
  title: string;
  image_type: string;
  file_path: string;
  domain: string;
  requires_fresh: boolean;
}

export interface ModelConfig {
  id: string;
  name: string;
  api_base: string;
  api_key_masked: string;
  model: string;
  embedding_model?: string;
  is_active: boolean;
  description?: string;
  created_at: string;
  updated_at: string;
}

export interface ModelConfigForm {
  name: string;
  api_base: string;
  api_key: string;
  model: string;
  embedding_model: string;
  description: string;
}

export interface TokenStats {
  model: string;
  total_calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
}

export interface ModelStatsOut {
  by_model: TokenStats[];
  total_cost_usd: number;
  total_tokens: number;
}

export interface TestResult {
  ok: boolean;
  message: string;
  model_response?: string;
}
