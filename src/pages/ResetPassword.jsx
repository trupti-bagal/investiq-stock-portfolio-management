import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Lock, ShieldCheck, TrendingUp, UserCheck } from "lucide-react";
import { post } from "../api";
import { useAuth } from "../context/AuthContext";
import AuthBackdrop from "../components/AuthBackdrop";

const COMMON_PASSWORDS = new Set([
  "password", "password123", "12345678", "123456789", "qwerty123",
  "admin123", "letmein123", "welcome123", "investiq123",
]);

function tokenFromHash() {
  const hash = window.location.hash || "";
  const query = hash.includes("?") ? hash.split("?")[1] : "";
  return new URLSearchParams(query).get("token") || "";
}

function fmtErr(e) {
  if (e?.data && typeof e.data === "object" && e.data.error) return e.data.error;
  if (e?.message) return e.message;
  return "Something went wrong. Please try again.";
}

function passwordError(password, confirm) {
  if (password.length < 8) return "Password must be at least 8 characters.";
  if (password.length > 128) return "Password must be 128 characters or fewer.";
  if (password !== confirm) return "New password and confirmation do not match.";
  if (COMMON_PASSWORDS.has(password.toLowerCase())) return "Choose a password that is not a common example.";
  if (!/[a-z]/.test(password) || !/[A-Z]/.test(password)) return "Use both upper and lower case letters.";
  if (!/\d/.test(password)) return "Include at least one number.";
  if (!/[^A-Za-z0-9]/.test(password)) return "Include at least one special character.";
  return "";
}

export default function ResetPassword() {
  const { clearLocalSession } = useAuth();
  const [token, setToken] = useState(tokenFromHash);
  const [status, setStatus] = useState(token ? "checking" : "invalid");
  const [message, setMessage] = useState(() => token
    ? "" : "This reset link is missing its token. Request a new one.");
  const [expiresIn, setExpiresIn] = useState(900);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");

  useEffect(() => {
    // Hash routing can change the token without remounting this component.
    const syncToken = () => {
      const next = tokenFromHash();
      setToken(next);
      setStatus(next ? "checking" : "invalid");
      setMessage(next ? "" : "This reset link is missing its token. Request a new one.");
    };
    window.addEventListener("hashchange", syncToken);
    return () => window.removeEventListener("hashchange", syncToken);
  }, []);

  useEffect(() => {
    if (!token) return undefined;
    let active = true;
    post("/auth/reset-password/check", { token })
      .then((result) => {
        if (!active) return;
        setExpiresIn(Number(result.expiresIn) || 900);
        setStatus("ready");
      })
      .catch((err) => {
        if (!active) return;
        setStatus("invalid");
        setMessage(fmtErr(err));
      });
    return () => { active = false; };
  }, [token]);

  const submit = async (event) => {
    event.preventDefault();
    const validation = passwordError(password, confirm);
    if (validation) {
      setStatus("error");
      setMessage(validation);
      return;
    }
    setStatus("loading");
    setMessage("");
    try {
      const result = await post("/auth/reset-password", {
        token,
        password,
        confirm_password: confirm,
      });
      clearLocalSession();
      setStatus("success");
      setMessage(result.message || "Password reset successful. Please sign in with your new password.");
    } catch (err) {
      const text = fmtErr(err);
      setStatus(err?.status === 400 ? "invalid" : "error");
      setMessage(text);
    }
  };

  const requestNew = () => { window.location.hash = "#/forgot-password"; };
  const signIn = () => { window.location.hash = ""; };

  return (
    <div className="auth-page">
      <AuthBackdrop />
      <div className="auth-card">
        <div className="auth-header">
          <div className="logo">
            <div className="mark"><TrendingUp className="w-6 h-6" /></div>
            <div className="text">
              <div className="title">InvestIQ</div>
              <div className="tag">Stock Portfolio Management System</div>
            </div>
          </div>
          <div className="shield">
            <ShieldCheck className="w-5 h-5" />
            <span className="shield-text">Secure Reset</span>
          </div>
        </div>

        {status === "checking" ? (
          <div className="auth-success" role="status" aria-live="polite">Checking your reset link…</div>
        ) : null}
        {status === "success" ? (
          <div className="auth-success" role="status" aria-live="polite">
            <span className="success-icon">✓</span>
            {message}
          </div>
        ) : null}
        {(status === "error" || status === "invalid") ? (
          <div className="auth-error" role="alert">
            <span className="error-icon">⚠</span>
            {message || "This password reset link is invalid or has expired."}
          </div>
        ) : null}

        {status === "success" ? (
          <button className="btn btn-primary auth-submit" type="button" onClick={signIn}>
            <ArrowLeft className="w-4 h-4 mr-2" />
            Go to sign in
          </button>
        ) : status === "invalid" ? (
          <button className="btn btn-primary auth-submit" type="button" onClick={requestNew}>
            <ArrowRight className="w-4 h-4 mr-2" />
            Request a new link
          </button>
        ) : status === "checking" ? null : (
          <form onSubmit={submit} noValidate>
            <div style={{ marginBottom: 16 }}>
              <div style={{ fontWeight: 700, fontSize: "1rem", marginBottom: 6 }}>Choose a new password</div>
              <div style={{ fontSize: "0.82rem", color: "#64748b", lineHeight: 1.5 }}>
                This link expires in 15 minutes ({Math.max(1, Math.round(expiresIn / 60))} min left) and can be used once.
              </div>
            </div>
            <div className="form-group">
              <label className="form-label"><Lock className="form-icon" /> New Password</label>
              <input
                className="form-control"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete="new-password"
                minLength={8}
                maxLength={128}
              />
            </div>
            <div className="form-group">
              <label className="form-label"><UserCheck className="form-icon" /> Confirm Password</label>
              <input
                className="form-control"
                type="password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                placeholder="Re-enter your new password"
                autoComplete="new-password"
                minLength={8}
                maxLength={128}
              />
            </div>
            <button className="btn btn-primary auth-submit" type="submit" disabled={status === "loading"}>
              <ArrowRight className="w-4 h-4 mr-2" />
              {status === "loading" ? "Saving..." : "Reset password"}
            </button>
          </form>
        )}

        <div className="auth-footer">
          <span>Back to InvestIQ?</span>
          <button type="button" className="link-btn" onClick={signIn}>Sign in</button>
        </div>
      </div>
    </div>
  );
}
