import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Mail, ShieldCheck, TrendingUp } from "lucide-react";
import { post } from "../api";
import AuthBackdrop from "../components/AuthBackdrop";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function fmtErr(e) {
  if (e?.data && typeof e.data === "object" && e.data.error) return e.data.error;
  if (e?.message) return e.message;
  return "Something went wrong. Please try again.";
}

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState("idle");
  const [message, setMessage] = useState("");
  const [retryAfter, setRetryAfter] = useState(0);

  useEffect(() => {
    if (retryAfter <= 0) return undefined;
    const timer = setInterval(() => setRetryAfter((n) => Math.max(0, n - 1)), 1000);
    return () => clearInterval(timer);
  }, [retryAfter]);

  const submit = async (event) => {
    event.preventDefault();
    const value = email.trim();
    if (!EMAIL_PATTERN.test(value) || value.length > 254) {
      setStatus("error");
      setMessage("Enter a valid email address.");
      return;
    }
    setStatus("loading");
    setMessage("");
    try {
      const result = await post("/auth/forgot-password", { email: value });
      setStatus("success");
      setMessage(result.message || "If an account exists for that email, a password reset link has been sent.");
      setRetryAfter(Number(result.retryAfter) || 0);
    } catch (err) {
      setStatus("error");
      setMessage(fmtErr(err));
      if (err?.data?.retryAfter) setRetryAfter(Number(err.data.retryAfter));
    }
  };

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
            <span className="shield-text">Secure Recovery</span>
          </div>
        </div>

        {status === "success" ? (
          <div className="auth-success" role="status" aria-live="polite">
            <span className="success-icon">✓</span>
            {message}
          </div>
        ) : null}
        {status === "error" ? (
          <div className="auth-error" role="alert">
            <span className="error-icon">⚠</span>
            {message}
          </div>
        ) : null}

        {status === "success" ? (
          <>
            <p style={{ fontSize: "0.86rem", lineHeight: 1.6, color: "#64748b" }}>
              The link expires in 15 minutes and can be used once. Check your inbox and spam folder.
            </p>
            <button
              className="btn btn-primary auth-submit"
              type="button"
              onClick={() => { window.location.hash = ""; }}
            >
              <ArrowLeft className="w-4 h-4 mr-2" />
              Back to sign in
            </button>
          </>
        ) : (
          <form onSubmit={submit} noValidate>
            <div style={{ marginBottom: 16 }}>
              <div style={{ fontWeight: 700, fontSize: "1rem", marginBottom: 6 }}>Reset your password</div>
              <div style={{ fontSize: "0.82rem", color: "#64748b", lineHeight: 1.5 }}>
                Enter your registered email address. If an account exists, we will send a secure reset link.
              </div>
            </div>
            <div className="form-group">
              <label className="form-label"><Mail className="form-icon" /> Email Address</label>
              <input
                className="form-control"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="john@example.com"
                autoComplete="email"
                required
                maxLength={254}
              />
            </div>
            <button className="btn btn-primary auth-submit" type="submit" disabled={status === "loading" || retryAfter > 0}>
              <ArrowRight className="w-4 h-4 mr-2" />
              {status === "loading" ? "Sending..." : retryAfter > 0 ? `Try again in ${retryAfter}s` : "Send reset link"}
            </button>
          </form>
        )}

        <div className="auth-footer">
          <span>Remembered your password?</span>
          <button type="button" className="link-btn" onClick={() => { window.location.hash = ""; }}>Sign in</button>
          <span aria-hidden="true">·</span>
          <button type="button" className="link-btn" onClick={() => { window.location.hash = "#/admin/login"; }}>Admin sign in</button>
        </div>
      </div>
    </div>
  );
}
