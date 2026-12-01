import { useState } from "react";
import { ArrowRight, Lock, Mail, ShieldCheck, TrendingUp } from "lucide-react";
import { useAuth } from "../context/AuthContext";

function errorMessage(error) {
  if (error?.data && typeof error.data === "object" && error.data.error) return error.data.error;
  return error?.message || "Administrator sign-in failed";
}

export default function AdminLogin() {
  const { adminLogin } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    if (!email.trim() || !password) {
      setError("Enter your administrator email and password.");
      return;
    }
    setLoading(true);
    try {
      await adminLogin(email.trim(), password);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-page">
      <div className="auth-bg">
        <div className="auth-grid" />
        <div className="auth-orb o1" />
        <div className="auth-orb o2" />
        <div className="auth-line l1" />
        <div className="auth-line l2" />
        <div className="candle c1" />
        <div className="candle c3" />
        <div className="candle c5" />
      </div>

      <div className="auth-card">
        <div className="auth-header">
          <div className="logo">
            <div className="mark"><TrendingUp className="w-6 h-6" /></div>
            <div className="text">
              <div className="title">InvestIQ</div>
              <div className="tag">Administration Console</div>
            </div>
          </div>
          <div className="shield">
            <ShieldCheck className="w-5 h-5" />
            <span className="shield-text">Admin Only</span>
          </div>
        </div>

        <div style={{ marginBottom: 22 }}>
          <div style={{ fontWeight: 800, fontSize: "1.25rem", marginBottom: 6 }}>Administrator sign in</div>
          <div style={{ fontSize: "0.82rem", color: "#64748b", lineHeight: 1.55 }}>
            Use the dedicated administrator account created by the backend setup process. Customer accounts cannot access this console.
          </div>
        </div>

        {error && (
          <div className="auth-error" role="alert">
            <span className="error-icon">⚠</span>
            {error}
          </div>
        )}

        <form onSubmit={submit} noValidate>
          <div className="form-group">
            <label className="form-label"><Mail className="form-icon" /> Administrator Email</label>
            <input
              className="form-control"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="admin@example.com"
              autoComplete="username"
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label"><Lock className="form-icon" /> Password</label>
            <input
              className="form-control"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="••••••••"
              autoComplete="current-password"
              required
            />
          </div>
          <button className="btn btn-primary auth-submit" type="submit" disabled={loading}>
            <ArrowRight className="w-4 h-4 mr-2" />
            {loading ? "Please wait..." : "Sign In to Admin Console"}
          </button>
        </form>

        <div className="auth-footer">
          <span>Looking for your portfolio?</span>
          <button type="button" className="link-btn" onClick={() => { window.location.hash = ""; }}>Customer sign in</button>
        </div>
      </div>
    </div>
  );
}
