import { useApp } from "../context/AppContext";
import { useAuth } from "../context/AuthContext";

const sections = [
  { id: "main", label: "Main Menu" },
  { id: "invest", label: "Investments" },
  { id: "other", label: "Tools" },
];

const navItems = [
  { id: "dashboard", label: "Dashboard", icon: "📊", section: "main" },
  { id: "stocks", label: "Asset Catalogue", icon: "📈", section: "main" },
  { id: "buysell", label: "Buy / Sell", icon: "💱", section: "main" },
  { id: "portfolio", label: "My Portfolio", icon: "💼", section: "main" },
  { id: "pricehistory", label: "Price History", icon: "🕘", section: "main" },
  { id: "transactions", label: "Transactions", icon: "🔄", section: "main" },
  { id: "mutualfunds", label: "Mutual Funds", icon: "🏦", section: "invest" },
  { id: "sips", label: "SIPs", icon: "🔁", section: "invest" },
  { id: "goals", label: "Investment Goals", icon: "🎯", section: "invest" },
  { id: "dividends", label: "Dividends", icon: "💰", section: "invest" },
  { id: "watchlist", label: "Watchlist", icon: "⭐", section: "invest" },
  { id: "markets", label: "Markets", icon: "🌐", section: "invest" },
  { id: "analytics", label: "Analytics", icon: "📉", section: "invest" },
  { id: "settings", label: "Settings", icon: "⚙️", section: "other" },
];

export default function Sidebar({ activePage, onNavigate }) {
  const { holdings, watchlist, portfolios, currentPortfolioId, setCurrentPortfolioId } = useApp();
  const { user, logout } = useAuth();

  return (
    <aside className="sidebar">
      <div className="sidebar-logo">
        <a className="sidebar-logo-mark" href="#top" onClick={(e) => { e.preventDefault(); onNavigate("dashboard"); }}>
          <div className="sidebar-logo-icon">📈</div>
          <span>InvestIQ</span>
        </a>
        <div className="sidebar-tagline">Portfolio Management System</div>
      </div>

      <nav className="sidebar-nav">
        {sections.map((section) => (
          <div key={section.id}>
            <div className="sidebar-section-label" style={{ marginTop: section.id === "main" ? 0 : 8 }}>{section.label}</div>
            {navItems.filter((n) => n.section === section.id).map((item) => (
              <button
                key={item.id}
                className={`sidebar-nav-item ${activePage === item.id ? "active" : ""}`}
                onClick={() => onNavigate(item.id)}
              >
                <span>{item.icon}</span>
                <span>{item.label}</span>
                {item.id === "portfolio" && holdings.length > 0 && (
                  <span className="sidebar-badge">{holdings.length}</span>
                )}
                {item.id === "watchlist" && watchlist.length > 0 && (
                  <span className="sidebar-badge green">{watchlist.length}</span>
                )}
              </button>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-bottom">
        {portfolios && portfolios.length > 0 && (
          <div style={{ marginBottom: 10 }}>
            <div style={{ fontSize: "0.7rem", color: "#94a3b8", marginBottom: 4 }}>Portfolio</div>
            <select
              className="form-control"
              style={{ width: "100%", fontSize: "0.8rem" }}
              value={currentPortfolioId || ""}
              onChange={(e) => setCurrentPortfolioId(Number(e.target.value))}
            >
              {portfolios.map((p) => (
                <option key={p.portfolio_id} value={p.portfolio_id}>{p.portfolio_name}</option>
              ))}
            </select>
          </div>
        )}
        <div className="user-card">
          <div className="user-avatar">{(user?.name || "U").slice(0, 2).toUpperCase()}</div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="user-name">{user?.name || "User"}</div>
            <div className="user-balance">{user?.email}</div>
          </div>
        </div>
        <button className="btn btn-ghost btn-sm" style={{ width: "100%", marginTop: 8 }} onClick={() => { void logout(); }}>Logout</button>
      </div>
    </aside>
  );
}
