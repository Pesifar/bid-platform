import { useCallback, useEffect, useRef, useState } from "react";
import { api, IMAGE_TYPE_LABELS } from "../api/client";
import { IconImage } from "../components/Icons";
import type { ImageAsset } from "../types";

const DOMAINS = [
  { value: "", label: "全部领域" },
  { value: "general", label: "通用" },
  { value: "energy", label: "能源" },
  { value: "finance", label: "金融" },
  { value: "manufacturing", label: "制造" },
  { value: "government", label: "政务" },
];

const IMAGE_TYPES = [
  { value: "", label: "全部类型" },
  ...Object.entries(IMAGE_TYPE_LABELS).map(([value, label]) => ({ value, label })),
];

export function ImagesPage() {
  const [images, setImages] = useState<ImageAsset[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [filterType, setFilterType] = useState("");
  const [filterDomain, setFilterDomain] = useState("");
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [uploadType, setUploadType] = useState("general");
  const [uploadDomain, setUploadDomain] = useState("general");
  const [requiresFresh, setRequiresFresh] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const rows = await api.listImages({
        image_type: filterType || undefined,
        domain: filterDomain || undefined,
      });
      setImages(rows);
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, [filterType, filterDomain]);

  useEffect(() => {
    load();
  }, [load]);

  const handleUpload = async (file: File) => {
    setUploading(true);
    setError("");
    try {
      await api.uploadImage(file, {
        image_type: uploadType,
        domain: uploadDomain,
        requires_fresh: requiresFresh,
      });
      setMessage(`已上传：${file.name}`);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "上传失败");
    } finally {
      setUploading(false);
    }
  };

  const preview = images.find((i) => i.id === previewId);

  return (
    <div className="page">
      <div className="page-header">
        <h2>图片库</h2>
        <p>社保截图、场地照片、合同关键页 — 对标喜鹊 /gallery，用于投标嵌入与证据链</p>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-title">上传图片</div>
        <div className="grid-3" style={{ marginBottom: 12 }}>
          <div className="form-row">
            <label>类型</label>
            <select value={uploadType} onChange={(e) => setUploadType(e.target.value)}>
              {IMAGE_TYPES.filter((t) => t.value).map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </div>
          <div className="form-row">
            <label>领域</label>
            <select value={uploadDomain} onChange={(e) => setUploadDomain(e.target.value)}>
              {DOMAINS.filter((d) => d.value).map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </div>
          <div className="form-row">
            <label>
              <input
                type="checkbox"
                checked={requiresFresh}
                onChange={(e) => setRequiresFresh(e.target.checked)}
              />
            </label>
            <span>需定期更新（如社保截图）</span>
          </div>
        </div>
        <div
          className="upload-zone"
          style={{ padding: "28px 24px" }}
          onClick={() => !uploading && inputRef.current?.click()}
        >
          <input
            ref={inputRef}
            type="file"
            accept="image/*"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleUpload(f);
              e.target.value = "";
            }}
          />
          <div className="icon"><IconImage size={28} /></div>
          <h3>{uploading ? "上传中…" : "点击上传图片"}</h3>
          <p>支持 PNG / JPG / WEBP / GIF</p>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>图片列表（{images.length}）</span>
          <div style={{ display: "flex", gap: 8 }}>
            <select
              value={filterType}
              onChange={(e) => setFilterType(e.target.value)}
              style={{ padding: "6px 10px", borderRadius: 6, border: "1px solid var(--border)" }}
            >
              {IMAGE_TYPES.map((t) => (
                <option key={t.value || "all"} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            <select
              value={filterDomain}
              onChange={(e) => setFilterDomain(e.target.value)}
              style={{ padding: "6px 10px", borderRadius: 6, border: "1px solid var(--border)" }}
            >
              {DOMAINS.map((d) => (
                <option key={d.value || "all"} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {loading ? (
          <div className="loading">
            <div className="spinner" /> 加载中…
          </div>
        ) : images.length === 0 ? (
          <div className="empty">暂无图片，请上传或运行 p3_setup 生成示例数据</div>
        ) : (
          <div className="image-grid">
            {images.map((img) => (
              <div key={img.id} className="image-card">
                <button
                  type="button"
                  className="image-thumb-btn"
                  onClick={() => setPreviewId(img.id)}
                >
                  <img src={api.imageFileUrl(img.id)} alt={img.title} loading="lazy" />
                </button>
                <div className="image-card-info">
                  <div className="image-card-title" title={img.title}>
                    {img.title}
                  </div>
                  <div className="image-card-meta">
                    <span className="badge badge-muted">
                      {IMAGE_TYPE_LABELS[img.image_type] || img.image_type}
                    </span>
                    <span className="badge badge-primary">{img.domain}</span>
                    {img.requires_fresh && (
                      <span className="badge badge-warning">需更新</span>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {preview && (
        <div className="modal-overlay" onClick={() => setPreviewId(null)} role="presentation">
          <div
            className="modal-panel image-preview-panel"
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
          >
            <div className="modal-header">
              <h3>{preview.title}</h3>
              <button
                type="button"
                className="modal-close"
                onClick={() => setPreviewId(null)}
              >
                ✕
              </button>
            </div>
            <div className="modal-body image-preview-body">
              <img src={api.imageFileUrl(preview.id)} alt={preview.title} />
              <div className="image-preview-meta">
                <span>类型：{IMAGE_TYPE_LABELS[preview.image_type] || preview.image_type}</span>
                <span>领域：{preview.domain}</span>
                {preview.requires_fresh && <span className="badge badge-warning">需定期更新</span>}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
