import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { IconPlus } from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import type { BidStatus, BidTask, KnowledgeStats } from "../types";

const STATUS_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "全部状态" },
  { value: "uploaded", label: "已上传" },
  { value: "scored", label: "已评分" },
  { value: "confirmed", label: "已确认" },
  { value: "draft_ready", label: "初稿就绪" },
];

const DOMAIN_LABELS: Record<string, string> = {
  general: "通用",
  energy: "能源",
  finance: "金融",
  manufacturing: "制造",
  government: "政务",
};

function tierBadge(task: BidTask) {
  if (task.recommend_bid == null) return <span className="badge badge-muted">待评估</span>;
  if (task.recommend_bid) return <span className="badge badge-success">建议投标</span>;
  return <span className="badge badge-danger">不建议</span>;
}

export function HomePage() {
  const [tasks, setTasks] = useState<BidTask[]>([]);
  const [stats, setStats] = useState<KnowledgeStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [searchQ, setSearchQ] = useState("");

  const loadTasks = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [t, s] = await Promise.all([
        api.listTasks({
          limit: 50,
          status: statusFilter || undefined,
          q: searchQ.trim() || undefined,
        }),
        api.knowledgeStats(),
      ]);
      setTasks(t);
      setStats(s);
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, searchQ]);

  useEffect(() => {
    loadTasks();
  }, [loadTasks]);

  return (
    <div className="page">
      <div className="page-header">
        <h2>我的标书</h2>
        <p>管理标书任务，进入工作区完成读标、评估、审查与生成</p>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {stats && (
        <div className="grid-3" style={{ marginBottom: 24 }}>
          <div className="stat-card">
            <div className="label">知识库素材</div>
            <div className="value primary">
              {Object.values(stats.assets_by_category).reduce((a, b) => a + b, 0)}
            </div>
          </div>
          <div className="stat-card">
            <div className="label">标书任务</div>
            <div className="value">{tasks.length}</div>
          </div>
          <div className="stat-card">
            <div className="label">历史标书包</div>
            <div className="value">{stats.historical_packages}</div>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-title">
          <span>标书任务列表</span>
          <Link to="/create" className="btn btn-primary btn-sm">
            <IconPlus size={16} />
            新建标书
          </Link>
        </div>

        <div className="toolbar">
          <input
            type="search"
            className="input-text"
            placeholder="搜索文件名…"
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && loadTasks()}
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="select-input"
          >
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadTasks}>
            刷新
          </button>
        </div>

        {loading ? (
          <div className="loading">
            <div className="spinner" /> 加载中…
          </div>
        ) : tasks.length === 0 ? (
          <div className="empty">
            暂无任务，<Link to="/create">上传招标文件</Link> 开始编制
          </div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>文件名</th>
                <th>状态</th>
                <th>领域</th>
                <th>预估得分</th>
                <th>投标建议</th>
                <th>初稿</th>
                <th>创建时间</th>
                <th>快捷入口</th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((t) => (
                <tr key={t.id}>
                  <td>
                    <Link to={`/task/${t.id}`} className="link-primary">
                      {t.filename}
                    </Link>
                  </td>
                  <td>
                    <StatusBadge status={t.status as BidStatus} />
                  </td>
                  <td>{DOMAIN_LABELS[t.domain || "general"] || t.domain || "—"}</td>
                  <td>{t.total_score != null ? `${t.total_score} 分` : "—"}</td>
                  <td>{tierBadge(t)}</td>
                  <td>
                    {t.has_output ? (
                      <span className="badge badge-success">已生成</span>
                    ) : (
                      <span className="badge badge-muted">未生成</span>
                    )}
                  </td>
                  <td>{new Date(t.created_at).toLocaleString("zh-CN")}</td>
                  <td>
                    <div className="action-links">
                      <Link to={`/task/${t.id}?tab=parse`}>解读</Link>
                      <Link to={`/task/${t.id}?tab=evaluation`}>评估</Link>
                      <Link to={`/task/${t.id}?tab=review`}>审查</Link>
                      <Link to={`/task/${t.id}?tab=generate`}>生成</Link>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
