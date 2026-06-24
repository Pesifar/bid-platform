import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { KnowledgeStats } from "../types";

const CATEGORY_LABELS: Record<string, string> = {
  material: "资质材料",
  solution: "技术方案",
  case: "合同案例",
  image: "图片",
};

interface LibraryPageProps {
  title: string;
  description: string;
  category?: string;
  highlightCategories?: string[];
}

export function LibraryPage({
  title,
  description,
  category,
  highlightCategories,
}: LibraryPageProps) {
  const [stats, setStats] = useState<KnowledgeStats | null>(null);
  const [query, setQuery] = useState("");
  const [productTab, setProductTab] = useState<"solution" | "case">("solution");
  const [results, setResults] = useState<
    Array<{ title: string; category: string; snippet: string; score: number }>
  >([]);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");

  const activeCategory =
    category || (title === "产品库" ? productTab : undefined);

  useEffect(() => {
    api.knowledgeStats().then(setStats).catch((e) => setError(e.message));
  }, []);

  const search = async () => {
    if (!query.trim()) return;
    setSearching(true);
    setError("");
    try {
      const hits = await api.knowledgeSearch(query.trim(), {
        category: activeCategory,
        top_k: 10,
      });
      setResults(hits);
    } catch (e) {
      setError(e instanceof Error ? e.message : "检索失败");
    } finally {
      setSearching(false);
    }
  };

  const statEntries = stats
    ? Object.entries(stats.assets_by_category).filter(([cat]) =>
        highlightCategories ? highlightCategories.includes(cat) : true
      )
    : [];

  return (
    <div className="page">
      <div className="page-header">
        <h2>{title}</h2>
        <p>{description}</p>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {stats && statEntries.length > 0 && (
        <div className="grid-3" style={{ marginBottom: 24 }}>
          {statEntries.map(([cat, count]) => (
            <div key={cat} className="stat-card">
              <div className="label">{CATEGORY_LABELS[cat] || cat}</div>
              <div className="value">{count}</div>
            </div>
          ))}
        </div>
      )}

      <div className="card">
        <div className="card-title">素材检索</div>

        {title === "产品库" && (
          <div className="sub-tabs" style={{ marginBottom: 16 }}>
            <button
              type="button"
              className={`sub-tab${productTab === "solution" ? " active" : ""}`}
              onClick={() => setProductTab("solution")}
            >
              技术方案
            </button>
            <button
              type="button"
              className={`sub-tab${productTab === "case" ? " active" : ""}`}
              onClick={() => setProductTab("case")}
            >
              合同案例
            </button>
          </div>
        )}

        <div className="form-row">
          <input
            type="text"
            className="input-text"
            placeholder={
              category === "material"
                ? "搜索资质、财务、营业执照…"
                : "输入关键词检索素材"
            }
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search()}
          />
          <button className="btn btn-primary" onClick={search} disabled={searching}>
            {searching ? "检索中…" : "检索"}
          </button>
        </div>

        {results.length > 0 && (
          <table className="table">
            <thead>
              <tr>
                <th>标题</th>
                <th>分类</th>
                <th>相关度</th>
                <th>摘要</th>
              </tr>
            </thead>
            <tbody>
              {results.map((r, i) => (
                <tr key={i}>
                  <td>{r.title}</td>
                  <td>
                    <span className="badge badge-muted">
                      {CATEGORY_LABELS[r.category] || r.category}
                    </span>
                  </td>
                  <td>{(r.score * 100).toFixed(0)}%</td>
                  <td className="cell-muted">{r.snippet.slice(0, 120)}…</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export function KnowledgePage() {
  return (
    <LibraryPage
      title="知识库"
      description="全部素材统一检索 — 资质、方案、案例、历史标书"
    />
  );
}

export function CreditLibraryPage() {
  return (
    <LibraryPage
      title="资信库"
      description="资质、财务、营业执照等客观证明材料"
      category="material"
      highlightCategories={["material"]}
    />
  );
}

export function ProductsLibraryPage() {
  return (
    <LibraryPage
      title="产品库"
      description="技术方案与合同案例 — ITO、人力、安全等解决方案"
      highlightCategories={["solution", "case"]}
    />
  );
}
