import { useEffect, useRef, useState } from "react";
import { renderAsync } from "docx-preview";
import { api } from "../api/client";

interface WordPreviewModalProps {
  taskId: string;
  file: string;
  title: string;
  onClose: () => void;
}

export function WordPreviewModal({ taskId, file, title, onClose }: WordPreviewModalProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    let cancelled = false;

    (async () => {
      setLoading(true);
      setError("");
      el.innerHTML = "";
      try {
        const blob = await api.downloadBlob(taskId, file);
        if (cancelled) return;
        await renderAsync(blob, el, undefined, {
          className: "docx",
          inWrapper: true,
          ignoreWidth: false,
          ignoreHeight: false,
          breakPages: true,
        });
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "预览失败");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [taskId, file]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="modal-overlay" onClick={onClose} role="presentation">
      <div
        className="modal-panel word-preview-panel"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="modal-header">
          <h3>{title}</h3>
          <div className="modal-header-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={downloading}
              onClick={async () => {
                setDownloading(true);
                try {
                  const blob = await api.downloadBlob(taskId, file);
                  const objectUrl = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = objectUrl;
                  a.download = `${title}.docx`;
                  document.body.appendChild(a);
                  a.click();
                  a.remove();
                  URL.revokeObjectURL(objectUrl);
                } catch (e) {
                  setError(e instanceof Error ? e.message : "下载失败");
                } finally {
                  setDownloading(false);
                }
              }}
            >
              {downloading ? "下载中…" : "下载"}
            </button>
            <button type="button" className="modal-close" onClick={onClose}>
              ✕
            </button>
          </div>
        </div>
        <div className="modal-body word-preview-body">
          {loading && (
            <div className="loading">
              <div className="spinner" /> 正在渲染 Word 文档…
            </div>
          )}
          {error && <div className="alert alert-danger">{error}</div>}
          <div ref={containerRef} className="word-preview-container" />
        </div>
      </div>
    </div>
  );
}
