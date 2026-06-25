import { useEffect, useState } from "react";
import { api } from "../api/client";
import { IconCpu, IconChart } from "../components/Icons";
import type { ModelConfig, ModelConfigForm, ModelStatsOut, TestResult } from "../types";

const EMPTY_FORM: ModelConfigForm = {
  name: "",
  api_base: "https://www.codexapis.com/v1",
  api_key: "",
  model: "claude-sonnet-4-6",
  embedding_model: "",
  description: "",
};

const PRESET_MODELS = [
  "claude-sonnet-4-6",
  "claude-opus-4-8",
  "claude-haiku-4-5-20251001",
  "gpt-4o",
  "gpt-4o-mini",
  "gpt-4-turbo",
  "gpt-3.5-turbo",
  "deepseek-chat",
  "qwen-turbo",
];

const PRESET_BASES = [
  { label: "codexapis 代理 (Anthropic)", value: "https://www.codexapis.com/v1" },
  { label: "OpenAI 官方", value: "https://api.openai.com/v1" },
  { label: "DeepSeek", value: "https://api.deepseek.com/v1" },
  { label: "通义千问", value: "https://dashscope.aliyuncs.com/compatible-mode/v1" },
  { label: "月之暗面", value: "https://api.moonshot.cn/v1" },
];

export function ModelConfigPage() {
  const [configs, setConfigs] = useState<ModelConfig[]>([]);
  const [stats, setStats] = useState<ModelStatsOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [statsLoading, setStatsLoading] = useState(true);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");

  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<ModelConfig | null>(null);
  const [form, setForm] = useState<ModelConfigForm>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, TestResult>>({});
  const [activatingId, setActivatingId] = useState<string | null>(null);

  const [tab, setTab] = useState<"configs" | "stats">("configs");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const list = await api.listModelConfigs();
      setConfigs(list);
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    } finally {
      setLoading(false);
    }
  };

  const loadStats = async () => {
    setStatsLoading(true);
    try {
      const s = await api.modelTokenStats();
      setStats(s);
    } catch {
      // stats failure is non-critical
    } finally {
      setStatsLoading(false);
    }
  };

  useEffect(() => {
    load();
    loadStats();
  }, []);

  const flash = (m: string) => {
    setMsg(m);
    setTimeout(() => setMsg(""), 3000);
  };

  const openCreate = () => {
    setEditing(null);
    setForm(EMPTY_FORM);
    setShowForm(true);
  };

  const openEdit = (cfg: ModelConfig) => {
    setEditing(cfg);
    setForm({
      name: cfg.name,
      api_base: cfg.api_base,
      api_key: cfg.api_key_masked,
      model: cfg.model,
      embedding_model: cfg.embedding_model ?? "",
      description: cfg.description ?? "",
    });
    setShowForm(true);
  };

  const handleSave = async () => {
    if (!form.name.trim() || !form.api_base.trim() || !form.model.trim()) {
      setError("名称、API Base URL、模型名称为必填项");
      return;
    }
    setSaving(true);
    setError("");
    try {
      if (editing) {
        await api.updateModelConfig(editing.id, form);
        flash("配置已更新");
      } else {
        await api.createModelConfig(form);
        flash("配置已创建");
      }
      setShowForm(false);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (cfg: ModelConfig) => {
    if (!confirm(`确认删除配置「${cfg.name}」？`)) return;
    setError("");
    try {
      await api.deleteModelConfig(cfg.id);
      flash("已删除");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "删除失败");
    }
  };

  const handleActivate = async (cfg: ModelConfig) => {
    setActivatingId(cfg.id);
    setError("");
    try {
      await api.activateModelConfig(cfg.id);
      flash(`已激活「${cfg.name}」`);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "激活失败");
    } finally {
      setActivatingId(null);
    }
  };

  const handleTest = async (cfg: ModelConfig) => {
    setTestingId(cfg.id);
    try {
      const result = await api.testModelConfig(cfg.id);
      setTestResults((prev) => ({ ...prev, [cfg.id]: result }));
    } catch (e) {
      setTestResults((prev) => ({
        ...prev,
        [cfg.id]: { ok: false, message: e instanceof Error ? e.message : "测试失败" },
      }));
    } finally {
      setTestingId(null);
    }
  };

  const fmtNum = (n: number) =>
    n >= 1_000_000
      ? `${(n / 1_000_000).toFixed(2)}M`
      : n >= 1_000
      ? `${(n / 1_000).toFixed(1)}K`
      : String(n);

  return (
    <div className="page">
      <div className="page-header">
        <h2>模型管理</h2>
        <p>配置调用模型的接入信息，激活后全平台生效；可查看各模型的 token 消耗与成本</p>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {msg && <div className="alert alert-success">{msg}</div>}

      <div className="tab-bar">
        <button
          type="button"
          className={`tab-btn${tab === "configs" ? " active" : ""}`}
          onClick={() => setTab("configs")}
        >
          <IconCpu size={15} />
          模型配置
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "stats" ? " active" : ""}`}
          onClick={() => { setTab("stats"); loadStats(); }}
        >
          <IconChart size={15} />
          token 用量
        </button>
      </div>

      {tab === "configs" && (
        <>
          <div className="section-toolbar">
            <span className="text-muted" style={{ fontSize: 13 }}>
              {configs.length} 条配置
            </span>
            <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
              + 新增配置
            </button>
          </div>

          {loading ? (
            <div className="loading-text">加载中…</div>
          ) : configs.length === 0 ? (
            <div className="empty-state">
              <p>暂无模型配置，点击「新增配置」添加第一条</p>
            </div>
          ) : (
            <div className="model-list">
              {configs.map((cfg) => {
                const testRes = testResults[cfg.id];
                return (
                  <div key={cfg.id} className={`model-card${cfg.is_active ? " model-card--active" : ""}`}>
                    <div className="model-card-header">
                      <div className="model-card-title">
                        <span className="model-name">{cfg.name}</span>
                        {cfg.is_active && (
                          <span className="badge badge-success">当前激活</span>
                        )}
                      </div>
                      <div className="model-card-actions">
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          onClick={() => handleTest(cfg)}
                          disabled={testingId === cfg.id}
                          title="测试连接"
                        >
                          {testingId === cfg.id ? "测试中…" : "测试连接"}
                        </button>
                        {!cfg.is_active && (
                          <button
                            type="button"
                            className="btn btn-sm btn-outline"
                            onClick={() => handleActivate(cfg)}
                            disabled={activatingId === cfg.id}
                          >
                            {activatingId === cfg.id ? "激活中…" : "激活"}
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          onClick={() => openEdit(cfg)}
                        >
                          编辑
                        </button>
                        {!cfg.is_active && (
                          <button
                            type="button"
                            className="btn btn-sm btn-danger-ghost"
                            onClick={() => handleDelete(cfg)}
                          >
                            删除
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="model-card-body">
                      <div className="model-meta-grid">
                        <div className="model-meta-item">
                          <span className="meta-label">API Base</span>
                          <span className="meta-value mono">{cfg.api_base}</span>
                        </div>
                        <div className="model-meta-item">
                          <span className="meta-label">模型</span>
                          <span className="meta-value mono">{cfg.model}</span>
                        </div>
                        <div className="model-meta-item">
                          <span className="meta-label">API Key</span>
                          <span className="meta-value mono">{cfg.api_key_masked}</span>
                        </div>
                        {cfg.embedding_model && (
                          <div className="model-meta-item">
                            <span className="meta-label">Embedding 模型</span>
                            <span className="meta-value mono">{cfg.embedding_model}</span>
                          </div>
                        )}
                        {cfg.description && (
                          <div className="model-meta-item" style={{ gridColumn: "1 / -1" }}>
                            <span className="meta-label">备注</span>
                            <span className="meta-value">{cfg.description}</span>
                          </div>
                        )}
                      </div>

                      {testRes && (
                        <div className={`test-result${testRes.ok ? " test-result--ok" : " test-result--fail"}`}>
                          {testRes.ok ? "✓ " : "✗ "}
                          {testRes.message}
                          {testRes.model_response && (
                            <span className="test-response"> — 模型回复：「{testRes.model_response}」</span>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {tab === "stats" && (
        <div className="stats-section">
          {statsLoading ? (
            <div className="loading-text">加载中…</div>
          ) : !stats || stats.by_model.length === 0 ? (
            <div className="empty-state">
              <p>暂无 token 用量数据，调用模型后会自动记录</p>
            </div>
          ) : (
            <>
              <div className="stats-summary">
                <div className="stat-card">
                  <div className="stat-label">累计 Token</div>
                  <div className="stat-value">{fmtNum(stats.total_tokens)}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">累计费用（USD）</div>
                  <div className="stat-value">${stats.total_cost_usd.toFixed(4)}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">涉及模型数</div>
                  <div className="stat-value">{stats.by_model.length}</div>
                </div>
              </div>

              <table className="data-table">
                <thead>
                  <tr>
                    <th>模型</th>
                    <th style={{ textAlign: "right" }}>调用次数</th>
                    <th style={{ textAlign: "right" }}>输入 Token</th>
                    <th style={{ textAlign: "right" }}>输出 Token</th>
                    <th style={{ textAlign: "right" }}>合计 Token</th>
                    <th style={{ textAlign: "right" }}>费用 (USD)</th>
                  </tr>
                </thead>
                <tbody>
                  {stats.by_model.map((row) => (
                    <tr key={row.model}>
                      <td className="mono">{row.model}</td>
                      <td style={{ textAlign: "right" }}>{row.total_calls.toLocaleString()}</td>
                      <td style={{ textAlign: "right" }}>{fmtNum(row.prompt_tokens)}</td>
                      <td style={{ textAlign: "right" }}>{fmtNum(row.completion_tokens)}</td>
                      <td style={{ textAlign: "right" }}>{fmtNum(row.total_tokens)}</td>
                      <td style={{ textAlign: "right" }}>
                        {row.cost_usd > 0 ? `$${row.cost_usd.toFixed(4)}` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="table-total">
                    <td>合计</td>
                    <td style={{ textAlign: "right" }}>
                      {stats.by_model.reduce((s, r) => s + r.total_calls, 0).toLocaleString()}
                    </td>
                    <td style={{ textAlign: "right" }}>
                      {fmtNum(stats.by_model.reduce((s, r) => s + r.prompt_tokens, 0))}
                    </td>
                    <td style={{ textAlign: "right" }}>
                      {fmtNum(stats.by_model.reduce((s, r) => s + r.completion_tokens, 0))}
                    </td>
                    <td style={{ textAlign: "right" }}>{fmtNum(stats.total_tokens)}</td>
                    <td style={{ textAlign: "right" }}>${stats.total_cost_usd.toFixed(4)}</td>
                  </tr>
                </tfoot>
              </table>
            </>
          )}
        </div>
      )}

      {showForm && (
        <div className="modal-overlay" onClick={(e) => e.target === e.currentTarget && setShowForm(false)}>
          <div className="modal" role="dialog" aria-modal="true">
            <div className="modal-header">
              <h3>{editing ? "编辑模型配置" : "新增模型配置"}</h3>
              <button
                type="button"
                className="modal-close"
                onClick={() => setShowForm(false)}
                aria-label="关闭"
              >
                ×
              </button>
            </div>

            <div className="modal-body">
              {error && <div className="alert alert-error" style={{ marginBottom: 12 }}>{error}</div>}

              <div className="form-group">
                <label className="form-label">配置名称 *</label>
                <input
                  className="form-input"
                  value={form.name}
                  onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                  placeholder="例如：生产环境 GPT-4o"
                />
              </div>

              <div className="form-group">
                <label className="form-label">API Base URL *</label>
                <input
                  className="form-input mono"
                  list="preset-bases"
                  value={form.api_base}
                  onChange={(e) => setForm((f) => ({ ...f, api_base: e.target.value }))}
                  placeholder="https://www.codexapis.com/v1"
                />
                <datalist id="preset-bases">
                  {PRESET_BASES.map((b) => (
                    <option key={b.value} value={b.value} label={b.label} />
                  ))}
                </datalist>
                <p className="form-hint">填到 /v1 层级，末尾不加斜杠</p>
              </div>

              <div className="form-group">
                <label className="form-label">API Key *</label>
                <input
                  className="form-input mono"
                  type="password"
                  value={form.api_key}
                  onChange={(e) => setForm((f) => ({ ...f, api_key: e.target.value }))}
                  placeholder={editing ? "不修改请留空或保持原值" : "sk-…"}
                  autoComplete="new-password"
                />
                {editing && (
                  <p className="form-hint">仅输入星号时不会更新 key；需修改请输入新 key</p>
                )}
              </div>

              <div className="form-group">
                <label className="form-label">模型名称 *</label>
                <input
                  className="form-input mono"
                  list="preset-models"
                  value={form.model}
                  onChange={(e) => setForm((f) => ({ ...f, model: e.target.value }))}
                  placeholder="gpt-4o"
                />
                <datalist id="preset-models">
                  {PRESET_MODELS.map((m) => <option key={m} value={m} />)}
                </datalist>
              </div>

              <div className="form-group">
                <label className="form-label">Embedding 模型</label>
                <input
                  className="form-input mono"
                  value={form.embedding_model}
                  onChange={(e) => setForm((f) => ({ ...f, embedding_model: e.target.value }))}
                  placeholder="text-embedding-3-large（留空则使用系统默认）"
                />
              </div>

              <div className="form-group">
                <label className="form-label">备注</label>
                <textarea
                  className="form-input"
                  rows={2}
                  value={form.description}
                  onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
                  placeholder="可选描述，如用途、费率等"
                />
              </div>
            </div>

            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setShowForm(false)}
              >
                取消
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleSave}
                disabled={saving}
              >
                {saving ? "保存中…" : "保存"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
