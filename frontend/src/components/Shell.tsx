import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  FileCheck2,
  Layers,
  LayoutGrid,
  LogOut,
  MessageSquareText,
  Package,
  PanelLeftClose,
  PanelLeftOpen,
  Store,
  UserCheck,
} from "lucide-react";
import { BrandMark } from "./BrandMark";
import { useAuth } from "../auth/AuthContext";
import { QualityProvider, useQuality } from "./QualityContext";

interface RouteMeta {
  title: string;
  subtitle: string;
  fullBleed?: boolean;
}

function getRouteMeta(pathname: string): RouteMeta {
  if (pathname.startsWith("/sellers")) {
    return {
      title: "Sellers",
      subtitle: "Trace seller risk, root causes, and linked review evidence",
      fullBleed: true,
    };
  }
  if (pathname.startsWith("/chat")) {
    return {
      title: "Evidence Chat",
      subtitle: "Ask grounded questions across reviews and seller policy clauses",
      fullBleed: true,
    };
  }
  if (pathname.startsWith("/products")) {
    return {
      title: "Products",
      subtitle: "Order-item volume, value, and freight charges by product",
    };
  }
  if (pathname.startsWith("/topics")) {
    return {
      title: "Topics",
      subtitle: "Review complaint clusters and TF-IDF explanation tokens",
    };
  }
  if (pathname.startsWith("/seller-portal")) {
    return {
      title: "Seller Portal",
      subtitle: "Partner-facing scorecard, benchmarks, and action checklist",
    };
  }
  if (pathname.startsWith("/notices")) {
    return {
      title: "Notices",
      subtitle: "Draft review, approval stamp, and immutable audit ledger",
      fullBleed: true,
    };
  }
  return {
    title: "Dashboard",
    subtitle: "Returns attribution and delivery delay overview",
  };
}

function initialsOf(name: string | undefined): string {
  if (!name) return "RS";
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function ShellInner() {
  const { user, isApprover, logout } = useAuth();
  const { healthState, passedCount, totalCount, setStripOpen, toggleStrip } =
    useQuality();
  const location = useLocation();
  const navigate = useNavigate();

  const [collapsed, setCollapsed] = useState<boolean>(() =>
    typeof window !== "undefined" ? window.innerWidth < 768 : false
  );

  useEffect(() => {
    const onResize = () => {
      if (window.innerWidth < 768) {
        setCollapsed(true);
      }
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const meta = getRouteMeta(location.pathname);

  const handleHealthClick = () => {
    if (location.pathname !== "/dashboard") {
      setStripOpen(true);
      navigate("/dashboard");
    } else {
      toggleStrip();
    }
  };

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  const roleLabel = isApprover ? "Category Manager" : "Seller Quality Analyst";

  return (
    <div className="shell">
      <aside className={`rail${collapsed ? " collapsed" : ""}`} aria-label="Primary">
        <div className="rail-head">
          <BrandMark size={24} tone="ink" />
          {!collapsed ? <span className="rail-wordmark">ReturnSense</span> : null}
        </div>

        <nav className="rail-nav" aria-label="Workspace navigation">
          <NavLink
            to="/dashboard"
            className={({ isActive }) => `rail-link${isActive ? " active" : ""}`}
            title="Dashboard"
          >
            <LayoutGrid size={17} aria-hidden="true" />
            {!collapsed ? <span>Dashboard</span> : null}
          </NavLink>
          <NavLink
            to="/sellers"
            className={({ isActive }) => `rail-link${isActive ? " active" : ""}`}
            title="Sellers"
          >
            <Store size={17} aria-hidden="true" />
            {!collapsed ? <span>Sellers</span> : null}
          </NavLink>
          <NavLink
            to="/chat"
            className={({ isActive }) => `rail-link${isActive ? " active" : ""}`}
            title="Evidence Chat"
          >
            <MessageSquareText size={17} aria-hidden="true" />
            {!collapsed ? <span>Evidence Chat</span> : null}
          </NavLink>
          <NavLink
            to="/notices"
            className={({ isActive }) => `rail-link${isActive ? " active" : ""}`}
            title="Notices"
          >
            <FileCheck2 size={17} aria-hidden="true" />
            {!collapsed ? <span>Notices</span> : null}
          </NavLink>

          <div className="rail-divider" aria-hidden="true" />

          <NavLink
            to="/products"
            className={({ isActive }) => `rail-link${isActive ? " active" : ""}`}
            title="Products"
          >
            <Package size={17} aria-hidden="true" />
            {!collapsed ? <span>Products</span> : null}
          </NavLink>
          <NavLink
            to="/topics"
            className={({ isActive }) => `rail-link${isActive ? " active" : ""}`}
            title="Topics"
          >
            <Layers size={17} aria-hidden="true" />
            {!collapsed ? <span>Topics</span> : null}
          </NavLink>
          <NavLink
            to="/seller-portal"
            className={({ isActive }) => `rail-link${isActive ? " active" : ""}`}
            title="Seller Portal"
          >
            <UserCheck size={17} aria-hidden="true" />
            {!collapsed ? <span>Seller Portal</span> : null}
          </NavLink>
        </nav>

        <div className="rail-foot">
          <div className="role-chip" title={`${user?.full_name} (${roleLabel})`}>
            <span className="role-avatar" aria-hidden="true">
              {initialsOf(user?.full_name)}
            </span>
            {!collapsed ? (
              <div className="role-meta">
                <div className="role-title">{roleLabel}</div>
              </div>
            ) : null}
          </div>

          <div className="rail-foot-actions">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={handleLogout}
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut size={15} aria-hidden="true" />
              {!collapsed ? <span>Sign out</span> : null}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setCollapsed((v) => !v)}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? (
                <PanelLeftOpen size={15} aria-hidden="true" />
              ) : (
                <PanelLeftClose size={15} aria-hidden="true" />
              )}
            </button>
          </div>
        </div>
      </aside>

      <div className="shell-main">
        <header className="topbar">
          <div className="topbar-left">
            <h1 className="topbar-title">{meta.title}</h1>
            <span className="topbar-subtitle">{meta.subtitle}</span>
          </div>

          <div className="topbar-right">
            <button
              type="button"
              className="health-trigger"
              onClick={handleHealthClick}
              aria-label="Toggle data quality checks"
            >
              <span className={`status-dot ${healthState}`} aria-hidden="true" />
              <span className="mono">
                {totalCount > 0 ? `${passedCount}/${totalCount}` : "Quality"}
              </span>
            </button>
            <span className="topbar-user">{user?.full_name || user?.email}</span>
          </div>
        </header>

        <main className={`content-area${meta.fullBleed ? " full-bleed" : ""}`}>
          <Outlet />
        </main>
      </div>

      <nav className="bottom-tabs" aria-label="Mobile navigation">
        <NavLink
          to="/dashboard"
          className={({ isActive }) => `bottom-tab-link${isActive ? " active" : ""}`}
          aria-label="Dashboard"
        >
          <LayoutGrid size={19} aria-hidden="true" />
        </NavLink>
        <NavLink
          to="/sellers"
          className={({ isActive }) => `bottom-tab-link${isActive ? " active" : ""}`}
          aria-label="Sellers"
        >
          <Store size={19} aria-hidden="true" />
        </NavLink>
        <NavLink
          to="/chat"
          className={({ isActive }) => `bottom-tab-link${isActive ? " active" : ""}`}
          aria-label="Evidence Chat"
        >
          <MessageSquareText size={19} aria-hidden="true" />
        </NavLink>
        <NavLink
          to="/notices"
          className={({ isActive }) => `bottom-tab-link${isActive ? " active" : ""}`}
          aria-label="Notices"
        >
          <FileCheck2 size={19} aria-hidden="true" />
        </NavLink>
        <NavLink
          to="/products"
          className={({ isActive }) => `bottom-tab-link${isActive ? " active" : ""}`}
          aria-label="Products"
        >
          <Package size={19} aria-hidden="true" />
        </NavLink>
        <NavLink
          to="/topics"
          className={({ isActive }) => `bottom-tab-link${isActive ? " active" : ""}`}
          aria-label="Topics"
        >
          <Layers size={19} aria-hidden="true" />
        </NavLink>
        <NavLink
          to="/seller-portal"
          className={({ isActive }) => `bottom-tab-link${isActive ? " active" : ""}`}
          aria-label="Seller Portal"
        >
          <UserCheck size={19} aria-hidden="true" />
        </NavLink>
      </nav>
    </div>
  );
}

export function Shell() {
  return (
    <QualityProvider>
      <ShellInner />
    </QualityProvider>
  );
}
