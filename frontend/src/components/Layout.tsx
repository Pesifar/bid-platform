import { NavLink, useNavigate } from "react-router-dom";
import { clearAuth, getUser } from "../auth";
import {
  IconBook,
  IconBox,
  IconBuilding,
  IconFiles,
  IconImage,
  IconLogo,
  IconLogout,
  IconPlus,
  IconSettings,
} from "./Icons";

interface LayoutProps {
  children: React.ReactNode;
}

const WORKFLOW_NAV = [
  { to: "/create", label: "新建标书", Icon: IconPlus, end: false },
  { to: "/", label: "我的标书", Icon: IconFiles, end: true },
];

const LIBRARY_NAV = [
  { to: "/library/knowledge", label: "知识库", Icon: IconBook },
  { to: "/library/credit", label: "资信库", Icon: IconBuilding },
  { to: "/library/products", label: "产品库", Icon: IconBox },
  { to: "/images", label: "图片库", Icon: IconImage },
];

const ADMIN_NAV = [
  { to: "/admin/models", label: "模型管理", Icon: IconSettings },
];

export function Layout({ children }: LayoutProps) {
  const navigate = useNavigate();
  const user = getUser();

  const handleLogout = () => {
    clearAuth();
    navigate("/login", { replace: true });
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="sidebar-logo">
            <IconLogo size={36} />
          </div>
          <div>
            <h1>智能标书平台</h1>
            <p>素材匹配 · 分块生成 · 人工审校</p>
          </div>
        </div>

        <nav className="sidebar-nav" aria-label="标书流程">
          <div className="nav-section-label">标书流程</div>
          {WORKFLOW_NAV.map(({ to, label, Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `nav-item${isActive ? " active" : ""}`
              }
            >
              <span className="nav-icon">
                <Icon size={18} />
              </span>
              {label}
            </NavLink>
          ))}

          <div className="nav-section-label">素材库</div>
          {LIBRARY_NAV.map(({ to, label, Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `nav-item${isActive ? " active" : ""}`
              }
            >
              <span className="nav-icon">
                <Icon size={18} />
              </span>
              {label}
            </NavLink>
          ))}

          <div className="nav-section-label">系统管理</div>
          {ADMIN_NAV.map(({ to, label, Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `nav-item${isActive ? " active" : ""}`
              }
            >
              <span className="nav-icon">
                <Icon size={18} />
              </span>
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-user">
            <span className="sidebar-user-role">管理员</span>
            <span className="sidebar-user-name">{user?.username || "admin"}</span>
          </div>
          <button type="button" className="btn-logout" onClick={handleLogout}>
            <IconLogout size={16} />
            退出登录
          </button>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}
