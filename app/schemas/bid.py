"""Pydantic 数据模型"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class BidStatus(str, Enum):
    UPLOADED = "uploaded"
    PARSED = "parsed"
    SCORED = "scored"
    CONFIRMED = "confirmed"
    GENERATING = "generating"
    DRAFT_READY = "draft_ready"
    REVIEWED = "reviewed"
    FINALIZED = "finalized"
    FAILED = "failed"


class MaterialCategory(str, Enum):
    MATERIAL = "material"
    SOLUTION = "solution"
    CASE = "case"
    IMAGE = "image"


class BidModule(str, Enum):
    BUSINESS = "business"
    TECHNICAL = "technical"


class RequirementItem(BaseModel):
    id: str
    section: str
    title: str
    description: str
    score: Optional[float] = None
    is_mandatory: bool = False
    template_slot: Optional[str] = None


class MatchedAsset(BaseModel):
    asset_id: str
    title: str
    file_path: Optional[str] = None
    chunk_text: Optional[str] = None
    confidence: float
    match_type: str


class ScoringItem(BaseModel):
    requirement: RequirementItem
    satisfied: bool
    estimated_score: float
    matched_assets: List[MatchedAsset] = []
    gap_reason: Optional[str] = None
    match_confidence: float = 0.0


class SectionScore(BaseModel):
    section: str
    estimated_score: float
    max_score: float
    satisfaction_rate: float


class ScoringResult(BaseModel):
    task_id: str
    total_score: float
    max_score: float
    pass_threshold: Optional[float] = None
    recommend_bid: bool
    recommend_reason: str = ""
    items: List[ScoringItem]
    deposit_info: Optional[Dict[str, Any]] = None
    section_scores: List[SectionScore] = []
    mandatory_gap_count: int = 0
    parse_mode: str = "rule"


class ScoringSummary(BaseModel):
    task_id: str
    total_score: float
    max_score: float
    pass_threshold: Optional[float] = None
    score_rate: float
    recommend_bid: bool
    recommend_reason: str
    section_scores: List[SectionScore]
    mandatory_gap_count: int
    satisfied_count: int
    total_requirements: int


class TenderParseResult(BaseModel):
    requirements: List[RequirementItem]
    template_structure: List[str] = []
    deposit_info: Optional[Dict[str, Any]] = None
    max_score: float
    pass_threshold: Optional[float] = None
    source_filename: str
    parse_mode: str
    summary: Optional[Dict[str, Any]] = None


class ScoreRequest(BaseModel):
    domain: str = "general"
    partial_credit: bool = True
    use_history_match: bool = False  # 以标写标：优先从历史中标文件匹配


class ConfirmScoreRequest(BaseModel):
    approved: bool = True
    comment: str = ""


class ParseAndScoreRequest(BaseModel):
    domain: str = "general"
    partial_credit: bool = True
    use_history_match: bool = False


class BidTaskCreate(BaseModel):
    title: Optional[str] = None


class BidTaskResponse(BaseModel):
    id: str
    filename: str
    status: BidStatus
    total_score: Optional[float] = None
    domain: Optional[str] = None
    parse_mode: Optional[str] = None
    recommend_bid: Optional[bool] = None
    has_output: bool = False
    created_at: datetime
    updated_at: datetime


class GenerateBidRequest(BaseModel):
    modules: List[BidModule] = [BidModule.BUSINESS, BidModule.TECHNICAL]
    output_mode: str = "hybrid"
    evidence_mode: str = "reference"  # reference | embed_pages
    include_images: bool = True
    use_tender_template: bool = False
    use_standard_template: bool = False
    domain: Optional[str] = None


class DomainDetectResult(BaseModel):
    domain: str
    confidence: float
    candidates: List[Dict[str, Any]] = []


class ImageUploadResponse(BaseModel):
    id: str
    title: str
    image_type: str
    file_path: str
    domain: str
    requires_fresh: bool = False


class EvidenceChainResponse(BaseModel):
    requirement: str
    case: str
    complete: bool
    completion_rate: float
    steps: List[Dict[str, Any]] = []


class ModuleOutputInfo(BaseModel):
    module: str
    path: str
    item_count: int = 0
    gap_count: int = 0


class BidOutputResponse(BaseModel):
    task_id: str
    status: str
    output_mode: str = "hybrid"
    evidence_mode: str = "reference"
    domain: Optional[str] = None
    project_name: Optional[str] = None
    output_dir: Optional[str] = None
    merged: Optional[str] = None
    modules: List[ModuleOutputInfo] = []
    total_gaps: int = 0
    evidence_chains: List[Dict[str, Any]] = []


class IngestRequest(BaseModel):
    root_path: str
    category: Optional[MaterialCategory] = None
    domain: str = "general"
    auto_classify: bool = False


class HistoricalIngestRequest(BaseModel):
    root_path: str
    domain: str = "general"


class ChunkReviewRequest(BaseModel):
    approved: bool
    comment: str = ""


class KnowledgeStats(BaseModel):
    assets_by_category: Dict[str, int]
    total_chunks: int
    pending_review: int
    historical_packages: int
    search_backend: str


class IngestStatus(BaseModel):
    job_id: str
    status: str
    total_files: int = 0
    processed_files: int = 0
    failed_files: int = 0
    message: Optional[str] = None


class SearchRequest(BaseModel):
    query: str
    category: Optional[MaterialCategory] = None
    domain: Optional[str] = None
    top_k: int = 5


class SearchResult(BaseModel):
    asset_id: str
    title: str
    category: str
    domain: str
    snippet: str
    score: float
    metadata: Dict[str, Any] = Field(default_factory=dict)


class MaterialResponse(BaseModel):
    id: str
    title: str
    category: str
    domain: str
    file_path: str
    created_at: datetime


class OutlineResponse(BaseModel):
    task_id: str
    chapters: List[Dict[str, Any]]
    template_structure: List[str] = []
    total_sections: int = 0
    ready_sections: int = 0
    gap_sections: int = 0


class RiskReviewResponse(BaseModel):
    task_id: str
    passed: bool
    risk_level: str
    finding_count: int
    high_risk_count: int
    findings: List[Dict[str, Any]]
    recommendation: str


class BusinessChecklistResponse(BaseModel):
    task_id: str
    categories: Dict[str, List[Dict[str, Any]]]
    summary: Dict[str, Any]


class ChapterGenerateRequest(BaseModel):
    requirement_id: str
    output_mode: str = "hybrid"
    custom_instruction: str = ""


class ChapterGenerateResponse(BaseModel):
    task_id: str
    requirement_id: str
    title: str
    module: str
    path: str
    satisfied: bool
    custom_instruction: str = ""


class HistoricalPackageInfo(BaseModel):
    id: str
    name: str
    domain: str
    tender_file: Optional[str] = None
    bid_file: Optional[str] = None
    scoring_file: Optional[str] = None


class BidEvaluationResponse(BaseModel):
    task_id: str
    total_score: float
    max_score: float
    score_rate: float
    pass_threshold: Optional[float] = None
    mandatory_gap_count: int
    recommend_bid: bool
    recommend_reason: str
    tier: str
    tier_label: str
    section_scores: List[Dict[str, Any]] = []
    key_gaps: List[Dict[str, Any]] = []
    qualification_gaps: List[Dict[str, Any]] = []
    case_gaps: List[Dict[str, Any]] = []
    deposit_info: Optional[Dict[str, Any]] = None
    template_coverage: List[Dict[str, Any]] = []
    satisfied_count: int = 0
    total_requirements: int = 0


class DuplicateCheckResponse(BaseModel):
    task_id: str
    checked_items: int
    historical_packages: int
    finding_count: int
    high_risk_count: int
    passed: bool
    findings: List[Dict[str, Any]] = []
    recommendation: str


class EvidenceChainStepResponse(BaseModel):
    step_id: str
    name: str
    satisfied: bool
    source_text: str = ""
    image_path: Optional[str] = None
    file_path: Optional[str] = None
    gap_reason: Optional[str] = None


class EvidenceChainItemResponse(BaseModel):
    requirement_title: str
    case_title: str
    case_file: Optional[str] = None
    mode: str = "reference"
    complete: bool = False
    completion_rate: float = 0.0
    steps: List[EvidenceChainStepResponse] = []


class EvidenceChainListResponse(BaseModel):
    task_id: str
    chains: List[EvidenceChainItemResponse] = []
    complete_count: int = 0
    total_count: int = 0


class TenderDiffComparison(BaseModel):
    package_id: str
    package_name: str
    domain: Optional[str] = None
    tender_file: Optional[str] = None
    current_count: int = 0
    historical_count: int = 0
    common_count: int = 0
    added_requirements: List[str] = []
    removed_requirements: List[str] = []
    change_rate: float = 0.0


class TenderDiffResponse(BaseModel):
    task_id: str
    current_requirement_count: int
    comparisons: List[TenderDiffComparison] = []
    summary: str = ""


class ComprehensiveReviewResponse(BaseModel):
    task_id: str
    passed: bool
    risk_level: str
    checklist_completion_rate: float
    template_coverage_rate: float
    mandatory_gap_count: int
    risk: RiskReviewResponse
    checklist: BusinessChecklistResponse
    template_slots: List[Dict[str, Any]] = []
    recommendation: str

