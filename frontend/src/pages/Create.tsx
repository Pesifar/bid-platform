import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { IconDocument } from "../components/Icons";

export function CreatePage() {
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [domain, setDomain] = useState("general");
  const [useHistory, setUseHistory] = useState(true);

  const handleFile = async (file: File) => {
    const ext = file.name.toLowerCase();
    if (!ext.endsWith(".docx") && !ext.endsWith(".doc") && !ext.endsWith(".pdf")) {
      setError("仅支持 Word / PDF 招标文件");
      return;
    }
    setError("");
    setUploading(true);
    try {
      const task = await api.uploadTender(file);
      sessionStorage.setItem(
        `task_opts_${task.id}`,
        JSON.stringify({ domain, useHistory })
      );
      navigate(`/task/${task.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "上传失败");
    } finally {
      setUploading(false);
    }
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDrag(false);
    const file = e.dataTransfer.files[0];
    if (file) handleFile(file);
  };

  return (
    <div className="page">
      <div className="page-header">
        <h2>新建标书</h2>
        <p>上传招标文件，系统将自动读标、生成大纲并评估素材匹配度</p>
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="form-row">
          <label>行业领域</label>
          <select value={domain} onChange={(e) => setDomain(e.target.value)}>
            <option value="general">通用</option>
            <option value="energy">能源</option>
            <option value="finance">金融</option>
            <option value="manufacturing">制造</option>
            <option value="government">政务</option>
          </select>
        </div>
        <div className="form-row">
          <label>
            <input
              type="checkbox"
              checked={useHistory}
              onChange={(e) => setUseHistory(e.target.checked)}
            />
          </label>
          <span>以标写标 — 优先从历史中标文件匹配（对标喜鹊专项模式）</span>
        </div>
      </div>

      <div
        className={`upload-zone${drag ? " dragover" : ""}`}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".docx,.doc,.pdf"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) handleFile(f);
          }}
        />
        <div className="icon"><IconDocument size={28} /></div>
        <h3>{uploading ? "上传中…" : "点击或拖拽上传招标文件"}</h3>
        <p>支持 .docx / .doc / .pdf，上传后自动进入读标解析流程</p>
      </div>

      {error && <div className="alert alert-danger" style={{ marginTop: 16 }}>{error}</div>}
    </div>
  );
}
