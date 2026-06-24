import type { BidStatus } from "../types";

const LABELS: Record<BidStatus, string> = {
  uploaded: "已上传",
  parsed: "已解析",
  scored: "已评分",
  confirmed: "已确认",
  generating: "生成中",
  draft_ready: "初稿就绪",
  reviewed: "已审校",
  finalized: "已定稿",
  failed: "生成失败",
};

const CLASS: Record<BidStatus, string> = {
  uploaded: "badge-muted",
  parsed: "badge-primary",
  scored: "badge-primary",
  confirmed: "badge-warning",
  generating: "badge-warning",
  draft_ready: "badge-success",
  reviewed: "badge-success",
  finalized: "badge-success",
  failed: "badge-danger",
};

export function StatusBadge({ status }: { status: BidStatus }) {
  return (
    <span className={`badge ${CLASS[status] || "badge-muted"}`}>
      {LABELS[status] || status}
    </span>
  );
}
