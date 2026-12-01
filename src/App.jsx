import { useEffect, useState } from "react";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { AppProvider, useApp } from "./context/AppContext";
import Sidebar from "./components/Sidebar";
import AdminShell from "./components/AdminShell";
import Dashboard from "./pages/Dashboard";
import Stocks from "./pages/Stocks";
import BuySell from "./pages/BuySell";
import Portfolio from "./pages/Portfolio";
import PriceHistory from "./pages/PriceHistory";
import Analytics from "./pages/Analytics";
import Transactions from "./pages/Transactions";
import Watchlist from "./pages/Watchlist";
import Markets from "./pages/Markets";
import MutualFunds from "./pages/MutualFunds";
import Dividends from "./pages/Dividends";
import Goals from "./pages/Goals";
import Settings from "./pages/Settings";
import Auth from "./pages/Auth";
import AdminLogin from "./pages/AdminLogin";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import ErrorBoundary from "./components/ErrorBoundary";
import "./index.css";

function Shell() {
  const [activePage, setActivePage] = useState("dashboard");
  const [navigationPayload, setNavigationPayload] = useState(null);
  const { notification } = useApp();
  const navigate = (page, payload = null) => {
    setNavigationPayload(payload);
    setActivePage(page);
  };
  const pages = {
    dashboard: <Dashboard onNavigate={navigate} />,
    stocks: <Stocks />,
    buysell: <BuySell onNavigate={navigate} preselectedAsset={navigationPayload} />,
    portfolio: <Portfolio onNavigate={navigate} />,
    pricehistory: <PriceHistory onNavigate={navigate} />,
    analytics: <Analytics onNavigate={navigate} />,
    transactions: <Transactions />,
    watchlist: <Watchlist onNavigate={navigate} />,
    markets: <Markets onNavigate={navigate} />,
    mutualfunds: <MutualFunds />,
    sips: <MutualFunds initialTab="sips" />,
    dividends: <Dividends />,
    goals: <Goals />,
    settings: <Settings />,
  };
  return (
    <div className="app-layout">
      <Sidebar activePage={activePage} onNavigate={navigate} />
      <ErrorBoundary>{pages[activePage] || pages.dashboard}</ErrorBoundary>
      {notification && <div className={`notification ${notification.type}`} role="status" aria-live="polite">{notification.msg}</div>}
    </div>
  );
}

function parseAdminRoute() {
  const hash = window.location.hash.toLowerCase().replace(/\/$/, "");
  if (hash === "#/admin/login") return "admin-login";
  if (hash === "#/admin/users") return "admin-users";
  if (hash === "#/admin/market-data") return "admin-market-data";
  if (hash === "#/admin/audit-logs") return "admin-audit-logs";
  if (hash === "#/admin/announcements") return "admin-announcements";
  if (hash === "#/admin" || hash === "#/admin/" || hash === "#/admin/dashboard") {
    return "admin-dashboard";
  }
  return null;
}

function parsePublicRoute() {
  const path = (window.location.hash || "").split("?")[0].toLowerCase().replace(/\/$/, "");
  if (path === "#/forgot-password") return "forgot-password";
  if (path === "#/reset-password") return "reset-password";
  return null;
}

function AdminAccessDenied({ onReturn }) {
  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-header">
          <div className="logo">
            <div className="mark">🛡️</div>
            <div className="text">
              <div className="title">InvestIQ</div>
              <div className="tag">Administration Console</div>
            </div>
          </div>
        </div>
        <div className="auth-error" role="alert">This area is restricted to administrator accounts.</div>
        <button className="btn btn-primary auth-submit" type="button" onClick={onReturn}>Return to my dashboard</button>
      </div>
    </div>
  );
}

function AppContent() {
  const { user, loading, isAdmin } = useAuth();
  const [adminRoute, setAdminRoute] = useState(parseAdminRoute);
  const [publicRoute, setPublicRoute] = useState(parsePublicRoute);

  useEffect(() => {
    const syncRoute = () => {
      setAdminRoute(parseAdminRoute());
      setPublicRoute(parsePublicRoute());
    };
    window.addEventListener("hashchange", syncRoute);
    return () => window.removeEventListener("hashchange", syncRoute);
  }, []);

  useEffect(() => {
    if (user && isAdmin && (adminRoute === null || adminRoute === "admin-login")) {
      window.location.hash = "#/admin";
    }
  }, [user, isAdmin, adminRoute]);

  if (loading) return <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>Loading...</div>;

  if (user && isAdmin) return <AdminShell activePage={adminRoute || "admin-dashboard"} />;

  if (adminRoute === "admin-login") {
    return <AdminLogin />;
  }
  if (adminRoute) {
    if (!user) return <AdminLogin />;
    return <AdminAccessDenied onReturn={() => { window.location.hash = ""; }} />;
  }
  if (publicRoute === "forgot-password") return <ForgotPassword />;
  if (publicRoute === "reset-password") return <ResetPassword />;
  if (!user) return <Auth />;
  return (
    <AppProvider>
      <Shell />
    </AppProvider>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <ErrorBoundary>
        <AppContent />
      </ErrorBoundary>
    </AuthProvider>
  );
}
