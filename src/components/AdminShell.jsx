import { useAuth } from "../context/AuthContext";
import ErrorBoundary from "./ErrorBoundary";
import AdminDashboard from "../pages/AdminDashboard";
import AdminUsers from "../pages/AdminUsers";
import AdminMarketData from "../pages/AdminMarketData";
import AdminAuditLogs from "../pages/AdminAuditLogs";
import AdminAnnouncements from "../pages/AdminAnnouncements";

const navItems = [
  { id: "admin-dashboard", label: "Overview", icon: "📊", hash: "#/admin" },
  { id: "admin-users", label: "User Management", icon: "👥", hash: "#/admin/users" },
  { id: "admin-market-data", label: "Market Data", icon: "🏢", hash: "#/admin/market-data" },
  { id: "admin-announcements", label: "Notifications", icon: "📣", hash: "#/admin/announcements" },
  { id: "admin-audit-logs", label: "Audit Logs", icon: "📜", hash: "#/admin/audit-logs" },
];

export default function AdminShell({ activePage }) {
  const { user, logout } = useAuth();
  const navigate = (page) => {
    const item = navItems.find((entry) => entry.id === page);
    window.location.hash = item ? item.hash : "#/admin";
  };
  const pages = {
    "admin-dashboard": <AdminDashboard onNavigate={navigate} />,
    "admin-users": <AdminUsers />,
    "admin-market-data": <AdminMarketData />,
    "admin-announcements": <AdminAnnouncements />,
    "admin-audit-logs": <AdminAuditLogs />,
  };

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div className="sidebar-logo">
          <a
            className="sidebar-logo-mark"
            href="#/admin"
            onClick={(event) => { event.preventDefault(); navigate("admin-dashboard"); }}
          >
            <div className="sidebar-logo-icon">🛡️</div>
            <span>InvestIQ</span>
          </a>
          <div className="sidebar-tagline">Administration Console</div>
        </div>

        <nav className="sidebar-nav">
          <div className="sidebar-section-label" style={{ marginTop: 0 }}>Administration</div>
          {navItems.map((item) => (
            <button
              key={item.id}
              className={`sidebar-nav-item ${activePage === item.id ? "active" : ""}`}
              onClick={() => navigate(item.id)}
            >
              <span>{item.icon}</span>
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="user-card">
            <div className="user-avatar">{(user?.name || "A").slice(0, 2).toUpperCase()}</div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="user-name">{user?.name || "Administrator"}</div>
              <div className="user-balance">Administrator</div>
            </div>
          </div>
          <button
            className="btn btn-ghost btn-sm"
            style={{ width: "100%", marginTop: 8 }}
            onClick={() => { void logout().then(() => { window.location.hash = "#/admin/login"; }); }}
          >
            Sign Out
          </button>
        </div>
      </aside>
      <ErrorBoundary>{pages[activePage] || pages["admin-dashboard"]}</ErrorBoundary>
    </div>
  );
}
