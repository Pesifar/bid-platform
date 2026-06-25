import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { StepProgress } from "../components/StepProgress";
import { StatusBadge } from "../components/StatusBadge";
import { WordPreviewModal } from "../components/WordPreviewModal";
import type {
  BidEvaluationResponse,
  BidOutputResponse,
  BidTask,
  ComprehensiveReviewResponse,
  DuplicateCheckResponse,
  EvidenceChainListResponse,
  OutlineResponse,
  ScoringResult,
  TaskTab,
  TenderDiffResponse,
  TenderParseResult,
  WorkflowStep,
} from "../types";

const TABS: { key: TaskTab; label: string }[] = [
  { key: "parse", label: "招文解读" },
  { key: "outline", label: "投标大纲" },
  { key: "score", label: "模拟打分" },
  { key: "evaluation", label: "投标评估" },
  { key: "review", label: "标书审查" },
  { key: "evidence", label: "证据链" },
  { key: "duplicate", label: "标书查重" },
  { key: "diff", label: "招标演变" },
  { key: "generate", label: "生成下载" },
];

function statusToStep(status: string, hasOutput: boolean): WorkflowStep {
  if (hasOutput) return "download";
  if (status === "confirmed" || status === "generating") return "generate";
  if (status === "scored") return "confirm";
  if (status === "parsed") return "outline";
  return "upload";
}

function tierClass(tier: string) {
  if (tier === "bid") return "tier-bid";
  if (tier === "caution") return "tier-caution";
  return "tier-reject";
}

export function TaskWorkspacePage() {
  const { taskId } = useParams<{ taskId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = (searchParams.get("tab") as TaskTab) || "parse";

  const setTab = (key: TaskTab) => {
    setSearchParams({ tab: key }, { replace: true });
  };

  const [task, setTask] = useState<BidTask | null>(null);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const [parseResult, setParseResult] = useState<TenderParseResult | null>(null);
  const [outline, setOutline] = useState<OutlineResponse | null>(null);
  const [scoring, setScoring] = useState<ScoringResult | null>(null);
  const [evaluation, setEvaluation] = useState<BidEvaluationResponse | null>(null);
  const [review, setReview] = useState<ComprehensiveReviewResponse | null>(null);
  const [duplicate, setDuplicate] = useState<DuplicateCheckResponse | null>(null);
  const [evidence, setEvidence] = useState<EvidenceChainListResponse | null>(null);
  const [tenderDiff, setTenderDiff] = useState<TenderDiffResponse | null>(null);
  const [output, setOutput] = useState<BidOutputResponse | null>(null);
  const [histCount, setHistCount] = useState(0);

  const [chapterId, setChapterId] = useState<string | null>(null);
  const [chapterNote, setChapterNote] = useState("");
  const [chapterLoading, setChapterLoading] = useState(false);
  const [genOpts, setGenOpts] = useState({
    output_mode: "hybrid",
    evidence_mode: "reference",
    include_images: true,
    use_tender_template: false,
  });
  const [wordPreview, setWordPreview] = useState<{ file: string; title: string } | null>(null);

  const refreshTask = useCallback(async () => {
    if (!taskId) return;
    const t = await api.getTask(taskId);
    setTask(t);
    return t;
  }, [taskId]);

  useEffect(() => {
    if (!taskId) return;
    let cancelled = false;

    (async () => {
      setLoading(true);
      setError("");
      try {
        const t = await api.getTask(taskId);
        if (cancelled) return;
        setTask(t);

        if (t.status === "uploaded") {
          const optsRaw = sessionStorage.getItem(`task_opts_${taskId}`);
          const opts = optsRaw
            ? JSON.parse(optsRaw)
            : { domain: "general", useHistory: true };
          setProcessing(true);
          const result = await api.parseAndScore(taskId, {
            domain: opts.domain || "general",
            use_history_match: opts.useHistory ?? true,
          });
          if (cancelled) return;
          setScoring(result.scoring);
          setParseResult(result.parse);
          setMessage("读标解析与评分预评估完成");
        }

        const t2 = await api.getTask(taskId);
        if (cancelled) return;
        setTask(t2);

        const loaders = await Promise.allSettled([
          api.getParse(taskId),
          api.getOutline(taskId),
          api.getScoring(taskId),
          api.getEvaluation(taskId),
          api.getComprehensiveReview(taskId),
          api.getDuplicateCheck(taskId),
          api.getEvidenceChains(taskId),
          api.getTenderDiff(taskId),
          t2.has_output ? api.getOutput(taskId) : Promise.resolve(null),
          api.getHistoricalPackages(taskId),
        ]);

        if (cancelled) return;

        const [p, o, s, ev, rv, dup, evd, diff, out, hist] = loaders;
        if (p.status === "fulfilled") setParseResult(p.value);
        if (o.status === "fulfilled") setOutline(o.value);
        if (s.status === "fulfilled") setScoring(s.value);
        if (ev.status === "fulfilled") setEvaluation(ev.value);
        if (rv.status === "fulfilled") setReview(rv.value);
        if (dup.status === "fulfilled") setDuplicate(dup.value);
        if (evd.status === "fulfilled") setEvidence(evd.value);
        if (diff.status === "fulfilled") setTenderDiff(diff.value);
        if (out.status === "fulfilled" && out.value) setOutput(out.value);
        if (hist.status === "fulfilled") setHistCount(hist.value.packages.length);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "加载失败");
      } finally {
        if (!cancelled) {
          setLoading(false);
          setProcessing(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [taskId]);

  const handleConfirm = async (approved: boolean) => {
    if (!taskId) return;
    setProcessing(true);
    setError("");
    try {
      const res = await api.confirm(taskId, approved);
      setMessage(res.message);
      await refreshTask();
      if (approved) setTab("generate");
    } catch (e) {
      setError(e instanceof Error ? e.message : "确认失败");
    } finally {
      setProcessing(false);
    }
  };

  const handleGenerate = async () => {
    if (!taskId) return;
    setProcessing(true);
    setError("");
    try {
      // 后台异步生成：接口立即返回 generating，前端轮询直到完成
      await api.generate(taskId, genOpts);
      setMessage("正在后台生成投标文件，请稍候…");
      setTab("generate");

      const maxAttempts = 150; // 约 5 分钟上限
      for (let i = 0; i < maxAttempts; i++) {
        const t = await api.getTask(taskId);
        setTask(t);
        if (t.status === "failed") {
          setError("生成失败，请重试");
          return;
        }
        if (t.status !== "generating") {
          if (t.has_output) {
            const out = await api.getOutput(taskId);
            setOutput(out);
            setMessage("投标文件初稿已生成");
          }
          return;
        }
        await new Promise((r) => setTimeout(r, 2000));
      }
      setError("生成超时，请稍后在任务列表查看结果");
    } catch (e) {
      setError(e instanceof Error ? e.message : "生成失败");
    } finally {
      setProcessing(false);
    }
  };

  const handleChapter = async (reqId: string) => {
    if (!taskId) return;
    setChapterLoading(true);
    setChapterId(reqId);
    try {
      await api.generateChapter(taskId, reqId, chapterNote);
      setMessage(`章节已生成，可下载 chapter_${reqId}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "章节生成失败");
    } finally {
      setChapterLoading(false);
    }
  };

  const openPreview = (file: string, title: string) => {
    if (!taskId) return;
    setWordPreview({ file, title });
  };

  const handleDownload = async (file: string, label: string) => {
    if (!taskId) return;
    try {
      const blob = await api.downloadBlob(taskId, file);
      const objectUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = `${label}.docx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (e) {
      alert(e instanceof Error ? e.message : "下载失败");
    }
  };

  const currentStep = useMemo(
    () => (task ? statusToStep(task.status, task.has_output) : "upload"),
    [task]
  );

  const completed = useMemo(() => {
    if (!task) return [] as WorkflowStep[];
    const list: WorkflowStep[] = [];
    if (task.status !== "uploaded") {
      list.push("upload", "parse", "outline", "score", "checklist", "risk");
    }
    if (["confirmed", "generating", "draft_ready", "reviewed", "finalized"].includes(task.status)) {
      list.push("confirm");
    }
    if (task.has_output) list.push("generate", "download");
    return list;
  }, [task]);

  if (loading || !task) {
    return (
      <div className="page">
        <div className="loading">
          <div className="spinner" />
          {processing ? "正在读标解析与评分…" : "加载任务…"}
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-header">
        <h2>{task.filename}</h2>
        <p>标书编制工作区</p>
      </div>

      <StepProgress current={currentStep} completed={completed} />

      <div className="task-meta">
        <span>
          状态 <StatusBadge status={task.status} />
        </span>
        {task.total_score != null && <span>预估 {task.total_score} 分</span>}
        {task.domain && <span>领域 {task.domain}</span>}
        {histCount > 0 && <span>历史标书包 {histCount} 套</span>}
        <Link to="/">← 返回我的标书</Link>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      {task.status === "scored" && evaluation && (
        <div className="card eval-banner">
          <div className="score-ring">
            <div className="score-circle">
              <span className="num">{evaluation.total_score}</span>
              <span className="den">/ {evaluation.max_score}</span>
            </div>
            <div>
              <p className={`eval-tier ${tierClass(evaluation.tier)}`}>
                {evaluation.tier_label}
              </p>
              <p className="eval-reason">{evaluation.recommend_reason}</p>
              <div className="actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={processing}
                  onClick={() => handleConfirm(true)}
                >
                  确认，进入标书编制
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={processing}
                  onClick={() => handleConfirm(false)}
                >
                  否决，不投标
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="tabs tabs-scroll">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            className={`tab${tab === t.key ? " active" : ""}`}
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "parse" && parseResult && (
        <div className="card">
          <div className="card-title">
            招文解读
            <span className="badge badge-primary">{parseResult.parse_mode}</span>
          </div>
          <p className="card-desc">
            共解析 {parseResult.requirements.length} 项评分要求，满分 {parseResult.max_score} 分
          </p>
          {parseResult.template_structure.length > 0 && (
            <div className="alert alert-info">
              招标模板章节：{parseResult.template_structure.join(" · ")}
            </div>
          )}
          <table className="table">
            <thead>
              <tr>
                <th>章节</th>
                <th>评分项</th>
                <th>分值</th>
                <th>必答</th>
              </tr>
            </thead>
            <tbody>
              {parseResult.requirements.map((r) => (
                <tr key={r.id}>
                  <td>{r.section}</td>
                  <td>{r.title}</td>
                  <td>{r.score ?? "—"}</td>
                  <td>{r.is_mandatory ? <span className="badge badge-danger">必答</span> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "outline" && outline && (
        <div className="card">
          <div className="card-title">
            投标大纲
            <span className="badge badge-primary">
              {outline.ready_sections}/{outline.total_sections} 就绪
            </span>
          </div>
          {outline.chapters.map((ch) => (
            <div key={ch.chapter} className="outline-chapter">
              <div className="chapter-title">
                第{ch.chapter}章 {ch.title}
              </div>
              {ch.sections.map((sec) => (
                <div key={sec.id} className="outline-section">
                  <span>
                    {sec.index} {sec.title}
                    {sec.is_mandatory && (
                      <span className="badge badge-danger" style={{ marginLeft: 8 }}>
                        必答
                      </span>
                    )}
                  </span>
                  <span>
                    {sec.status === "ready" && <span className="badge badge-success">已匹配</span>}
                    {sec.status === "risk" && <span className="badge badge-danger">风险</span>}
                    {sec.status === "gap" && <span className="badge badge-warning">待补充</span>}
                  </span>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}

      {tab === "score" && scoring && (
        <div className="card">
          <div className="card-title">模拟打分 — 素材匹配明细</div>
          <table className="table">
            <thead>
              <tr>
                <th>评分项</th>
                <th>章节</th>
                <th>分值</th>
                <th>预估</th>
                <th>置信度</th>
                <th>匹配素材</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {scoring.items.map((item) => (
                <tr key={item.requirement.id}>
                  <td>
                    {item.requirement.title}
                    {item.requirement.is_mandatory && (
                      <span className="badge badge-danger" style={{ marginLeft: 6 }}>
                        必答
                      </span>
                    )}
                  </td>
                  <td>{item.requirement.section}</td>
                  <td>{item.requirement.score ?? "—"}</td>
                  <td>{item.estimated_score}</td>
                  <td>{(item.match_confidence * 100).toFixed(0)}%</td>
                  <td className="cell-muted">
                    {item.satisfied ? (
                      item.matched_assets.map((a) => a.title).join("、") || "—"
                    ) : (
                      <span className="text-danger">{item.gap_reason || "未匹配"}</span>
                    )}
                  </td>
                  <td>
                    {task.status === "confirmed" || task.has_output ? (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={chapterLoading}
                        onClick={() => handleChapter(item.requirement.id)}
                      >
                        单章生成
                      </button>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {(task.status === "confirmed" || task.has_output) && (
            <div className="chapter-panel">
              <strong>单章节补写说明</strong>
              <textarea
                placeholder="补充检索说明（不会触发 AI 自由扩写）"
                value={chapterNote}
                onChange={(e) => setChapterNote(e.target.value)}
              />
            </div>
          )}
        </div>
      )}

      {tab === "evaluation" && evaluation && (
        <div className="card">
          <div className="card-title">
            投标评估
            <span className={`badge ${tierClass(evaluation.tier)}`}>{evaluation.tier_label}</span>
          </div>
          <div className="grid-3 eval-stats">
            <div className="stat-card">
              <div className="label">得分率</div>
              <div className="value primary">{(evaluation.score_rate * 100).toFixed(1)}%</div>
            </div>
            <div className="stat-card">
              <div className="label">必答缺口</div>
              <div className="value">{evaluation.mandatory_gap_count}</div>
            </div>
            <div className="stat-card">
              <div className="label">已满足项</div>
              <div className="value">
                {evaluation.satisfied_count}/{evaluation.total_requirements}
              </div>
            </div>
          </div>
          <p className="card-desc">{evaluation.recommend_reason}</p>

          {evaluation.qualification_gaps.length > 0 && (
            <>
              <h4 className="section-heading">资质/资信缺口</h4>
              <ul className="gap-list">
                {evaluation.qualification_gaps.map((g) => (
                  <li key={g.id}>
                    <strong>{g.title}</strong> — {g.gap_reason}
                  </li>
                ))}
              </ul>
            </>
          )}

          {evaluation.case_gaps.length > 0 && (
            <>
              <h4 className="section-heading">案例缺口</h4>
              <ul className="gap-list">
                {evaluation.case_gaps.map((g) => (
                  <li key={g.id}>
                    <strong>{g.title}</strong> — {g.gap_reason}
                  </li>
                ))}
              </ul>
            </>
          )}

          {evaluation.key_gaps.length > 0 && (
            <>
              <h4 className="section-heading">关键失分项</h4>
              <table className="table">
                <thead>
                  <tr>
                    <th>评分项</th>
                    <th>章节</th>
                    <th>原因</th>
                  </tr>
                </thead>
                <tbody>
                  {evaluation.key_gaps.map((g) => (
                    <tr key={g.id}>
                      <td>{g.title}</td>
                      <td>{g.section}</td>
                      <td className="text-danger">{g.gap_reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}

      {tab === "review" && review && (
        <div className="card">
          <div className="card-title">
            标书审查
            <span className={`badge ${review.passed ? "badge-success" : "badge-danger"}`}>
              {review.passed ? "审查通过" : "待整改"}
            </span>
          </div>
          <div className="grid-3 eval-stats">
            <div className="stat-card">
              <div className="label">清单完成率</div>
              <div className="value">{(review.checklist_completion_rate * 100).toFixed(0)}%</div>
            </div>
            <div className="stat-card">
              <div className="label">模板覆盖率</div>
              <div className="value">{(review.template_coverage_rate * 100).toFixed(0)}%</div>
            </div>
            <div className="stat-card">
              <div className="label">高风险项</div>
              <div className="value">{review.risk.high_risk_count}</div>
            </div>
          </div>
          <p className="card-desc">{review.recommendation}</p>

          {review.template_slots.length > 0 && (
            <>
              <h4 className="section-heading">招标模板章节对照</h4>
              <div className="template-slots">
                {review.template_slots.map((s) => (
                  <div key={s.slot} className={`template-slot${s.covered ? " covered" : ""}`}>
                    <span className="slot-status">{s.covered ? "✓" : "○"}</span>
                    {s.slot}
                  </div>
                ))}
              </div>
            </>
          )}

          <h4 className="section-heading">商务资料清单</h4>
          {Object.entries(review.checklist.categories).map(([cat, items]) =>
            items.length > 0 ? (
              <div key={cat} className="checklist-category">
                <h4>{cat}</h4>
                {items.map((item) => (
                  <div key={item.id} className="checklist-item">
                    <span className={`status-dot ${item.status}`} />
                    <div>
                      <div>{item.title}</div>
                      {item.materials.length > 0 && (
                        <div className="cell-muted">
                          素材：{item.materials.map((m) => m.title).join("、")}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            ) : null
          )}

          <h4 className="section-heading">风险项</h4>
          {review.risk.findings.map((f) => (
            <div key={f.rule_id} className={`risk-item ${f.level}`}>
              <h4>{f.name}</h4>
              <p>{f.message}</p>
            </div>
          ))}
        </div>
      )}

      {tab === "evidence" && evidence && (
        <div className="card">
          <div className="card-title">
            证据链助手
            <span className="badge badge-primary">
              {evidence.complete_count}/{evidence.total_count} 闭环
            </span>
          </div>
          {evidence.chains.length === 0 ? (
            <div className="empty">暂无案例类评分项，或尚未匹配合同素材</div>
          ) : (
            evidence.chains.map((chain, i) => (
              <div key={i} className="evidence-chain-card">
                <div className="evidence-chain-header">
                  <strong>{chain.requirement_title}</strong>
                  <span className={`badge ${chain.complete ? "badge-success" : "badge-warning"}`}>
                    {(chain.completion_rate * 100).toFixed(0)}%
                  </span>
                </div>
                <p className="cell-muted">案例：{chain.case_title}</p>
                {chain.case_file && (
                  <p className="cell-muted path-ref">路径引用：{chain.case_file}</p>
                )}
                <ol className="evidence-steps">
                  {chain.steps.map((step) => (
                    <li key={step.step_id} className={step.satisfied ? "done" : "gap"}>
                      <span className="step-name">{step.name}</span>
                      {step.file_path && (
                        <span className="path-ref">{step.file_path}</span>
                      )}
                      {step.gap_reason && (
                        <span className="text-danger">{step.gap_reason}</span>
                      )}
                    </li>
                  ))}
                </ol>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "duplicate" && duplicate && (
        <div className="card">
          <div className="card-title">
            标书查重
            <span className={`badge ${duplicate.passed ? "badge-success" : "badge-warning"}`}>
              {duplicate.passed ? "通过" : `${duplicate.high_risk_count} 处高风险`}
            </span>
          </div>
          <p className="card-desc">{duplicate.recommendation}</p>
          {duplicate.findings.length === 0 ? (
            <div className="empty">未发现与历史中标标书的高相似段落</div>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>评分项</th>
                  <th>历史标书包</th>
                  <th>相似度</th>
                  <th>风险</th>
                  <th>片段</th>
                </tr>
              </thead>
              <tbody>
                {duplicate.findings.map((f, i) => (
                  <tr key={i}>
                    <td>{f.requirement_title}</td>
                    <td>{f.historical_package}</td>
                    <td>{(f.similarity * 100).toFixed(0)}%</td>
                    <td>
                      <span
                        className={`badge ${f.risk_level === "high" ? "badge-danger" : "badge-warning"}`}
                      >
                        {f.risk_level === "high" ? "高" : "中"}
                      </span>
                    </td>
                    <td className="cell-muted">{f.snippet}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "diff" && tenderDiff && (
        <div className="card">
          <div className="card-title">招标演变对比</div>
          <p className="card-desc">{tenderDiff.summary}</p>
          {tenderDiff.comparisons.length === 0 ? (
            <div className="empty">暂无历史招标文件可对比</div>
          ) : (
            tenderDiff.comparisons.map((c) => (
              <div key={c.package_id} className="diff-card">
                <h4>{c.package_name}</h4>
                <p className="cell-muted">
                  共同 {c.common_count} 项 · 新增 {c.added_requirements.length} · 删除{" "}
                  {c.removed_requirements.length} · 变化率 {(c.change_rate * 100).toFixed(0)}%
                </p>
                {c.added_requirements.length > 0 && (
                  <div>
                    <strong>新增要求：</strong>
                    {c.added_requirements.join("；")}
                  </div>
                )}
                {c.removed_requirements.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <strong>删除要求：</strong>
                    {c.removed_requirements.join("；")}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "generate" && (
        <div className="card">
          <div className="card-title">生成投标文件</div>

          {task.status === "confirmed" && !task.has_output && (
            <>
              <div className="form-row">
                <label>输出模式</label>
                <select
                  className="select-input"
                  value={genOpts.output_mode}
                  onChange={(e) =>
                    setGenOpts((o) => ({ ...o, output_mode: e.target.value }))
                  }
                >
                  <option value="hybrid">混合（推荐）</option>
                  <option value="embed_content">全部嵌入内容</option>
                  <option value="path_reference">路径引用（涉密大文件）</option>
                </select>
              </div>
              <div className="form-row">
                <label>证据链</label>
                <select
                  className="select-input"
                  value={genOpts.evidence_mode}
                  onChange={(e) =>
                    setGenOpts((o) => ({ ...o, evidence_mode: e.target.value }))
                  }
                >
                  <option value="reference">路径引用</option>
                  <option value="embed_pages">嵌入合同关键页</option>
                </select>
              </div>
              <div className="form-row">
                <label>
                  <input
                    type="checkbox"
                    checked={genOpts.include_images}
                    onChange={(e) =>
                      setGenOpts((o) => ({ ...o, include_images: e.target.checked }))
                    }
                  />
                </label>
                <span>包含图片库素材</span>
              </div>
              <div className="form-row">
                <label>
                  <input
                    type="checkbox"
                    checked={genOpts.use_tender_template}
                    onChange={(e) =>
                      setGenOpts((o) => ({
                        ...o,
                        use_tender_template: e.target.checked,
                      }))
                    }
                  />
                </label>
                <span>按招标模板结构填充</span>
              </div>
              <button
                type="button"
                className="btn btn-primary"
                disabled={processing}
                onClick={handleGenerate}
              >
                {processing ? "生成中…" : "分模块生成 Word 初稿"}
              </button>
            </>
          )}

          {output && (
            <div style={{ marginTop: 16 }}>
              <div className="alert alert-success">
                初稿已生成，共 {output.total_gaps} 处待人工补充
                {chapterId && ` · 最近单章 chapter_${chapterId}`}
              </div>
              <div className="actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => openPreview("merged", "合并初稿预览")}
                >
                  在线预览
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => handleDownload("merged", "合并初稿")}
                >
                  下载合并初稿
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => openPreview("business", "商务模块预览")}
                >
                  预览商务
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => openPreview("technical", "技术模块预览")}
                >
                  预览技术
                </button>
              </div>
            </div>
          )}

          {task.status !== "confirmed" && !task.has_output && (
            <div className="empty">请先完成评分并确认投标</div>
          )}
        </div>
      )}

      {wordPreview && (
        <WordPreviewModal
          taskId={taskId!}
          file={wordPreview.file}
          title={wordPreview.title}
          onClose={() => setWordPreview(null)}
        />
      )}
    </div>
  );
}
