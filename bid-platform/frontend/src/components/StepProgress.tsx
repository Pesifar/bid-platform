import type { WorkflowStep } from "../types";

const STEPS: { key: WorkflowStep; label: string }[] = [
  { key: "upload", label: "上传" },
  { key: "parse", label: "读标解析" },
  { key: "outline", label: "投标大纲" },
  { key: "score", label: "评分评估" },
  { key: "checklist", label: "商务清单" },
  { key: "risk", label: "风险审查" },
  { key: "confirm", label: "确认投标" },
  { key: "generate", label: "生成标书" },
  { key: "download", label: "下载定稿" },
];

const ORDER = STEPS.map((s) => s.key);

interface StepProgressProps {
  current: WorkflowStep;
  completed: WorkflowStep[];
}

export function StepProgress({ current, completed }: StepProgressProps) {
  const currentIdx = ORDER.indexOf(current);

  return (
    <div className="stepper">
      {STEPS.map((step, i) => {
        const idx = ORDER.indexOf(step.key);
        const isDone = completed.includes(step.key) || idx < currentIdx;
        const isActive = step.key === current;
        return (
          <div
            key={step.key}
            className={`step-item${isDone ? " done" : ""}${isActive ? " active" : ""}`}
          >
            {i > 0 && <div className="step-line" />}
            <div className="step-dot">{isDone && !isActive ? "✓" : i + 1}</div>
            <span className="step-label">{step.label}</span>
          </div>
        );
      })}
    </div>
  );
}
