import { useState, useEffect } from "react";
import { useAuth } from "../context/AuthContext";
import { BG_IMAGES } from "../components/authImages";

// Advance the finance-themed background every 9 seconds. The cross-fade itself
// is handled by the CSS opacity transition on .auth-bg-image.
const SLIDE_INTERVAL_MS = 9000;

import { TrendingUp, ArrowRight, ShieldCheck, Mail, Lock, User, AtSign, UserCheck, Percent } from "lucide-react";

function fmtErr(e) {
  if (!e) return "Something went wrong";
  if (e?.data && typeof e.data === "object" && e.data.error) return e.data.error;
  if (e?.message) return e.message;
  if (typeof e === "string") return e;
  return "Something went wrong";
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const USERNAME_PATTERN = /^[A-Za-z0-9_.-]{3,30}$/;

function validateRegistration({ name, username, email, password, confirmPassword }) {
  if (name.trim().length < 2 || name.trim().length > 120) {
    return "Enter your full name (2 to 120 characters).";
  }
  if (!USERNAME_PATTERN.test(username.trim())) {
    return "Username must be 3 to 30 characters and use only letters, numbers, dots, dashes or underscores.";
  }
  if (!EMAIL_PATTERN.test(email.trim()) || email.trim().length > 254) {
    return "Enter a valid email address.";
  }
  if (password.length < 8 || password.length > 128) {
    return "Password must be between 8 and 128 characters.";
  }
  if (password !== confirmPassword) {
    return "Password and confirmation do not match.";
  }
  if (!/[a-z]/.test(password) || !/[A-Z]/.test(password)) {
    return "Password needs both upper and lower case letters.";
  }
  if (!/\d/.test(password)) {
    return "Password needs at least one number.";
  }
  if (!/[^A-Za-z0-9]/.test(password)) {
    return "Password needs at least one special character.";
  }
  return "";
}

export default function Auth() {
  const { login, register, verifyOtp, resendOtp } = useAuth();
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({
    name: "", username: "", email: "", password: "", confirmPassword: "", risk_profile: "MEDIUM",
  });
  const [otpEmail, setOtpEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [otpMinutes, setOtpMinutes] = useState(5);
  const [cooldown, setCooldown] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);
  const [bgIndex, setBgIndex] = useState(0);

  // One timer for the lifetime of the auth screen. Sequential cycling guarantees
  // a different image on every tick and makes the 9-second cadence testable.
  // The cleanup prevents duplicate timers on unmount/remount (e.g. StrictMode).
  useEffect(() => {
    if (BG_IMAGES.length <= 1) return undefined;
    const timer = setInterval(() => {
      setBgIndex((i) => (i + 1) % BG_IMAGES.length);
    }, SLIDE_INTERVAL_MS);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (cooldown <= 0) return undefined;
    const timer = setInterval(() => setCooldown((n) => Math.max(0, n - 1)), 1000);
    return () => clearInterval(timer);
  }, [cooldown]);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    if (mode === "register") {
      const validationError = validateRegistration(form);
      if (validationError) {
        setError(validationError);
        return;
      }
    } else if (!form.email.trim() || !form.password) {
      setError("Enter your email address and password.");
      return;
    }
    setLoading(true);
    try {
      if (mode === "login") {
        await login(form.email.trim(), form.password);
      } else {
        const result = await register({
          name: form.name.trim(),
          username: form.username.trim(),
          email: form.email.trim(),
          password: form.password,
          confirmPassword: form.confirmPassword,
          risk_profile: form.risk_profile,
        });
        if (result.verificationRequired === false) {
          // OTP is paused. AuthContext stores the returned session, so the app
          // shell replaces this screen on the next render.
          if (!result.token) await login(result.email || form.email.trim(), form.password);
          setNotice(result.message || "Account created. You are now signed in.");
          return;
        }
        setOtpEmail(result.email || form.email.trim());
        setOtpMinutes(Math.max(1, Math.round(Number(result.expiresIn || 300) / 60)));
        setOtp("");
        setCooldown(Number(result.retryAfter) || 60);
        setNotice(result.message || `Verification code sent to ${result.email || form.email.trim()}.`);
        setMode("otp");
      }
    } catch (err) {
      setError(fmtErr(err));
    } finally {
      setLoading(false);
    }
  };

  const verify = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    if (!/^\d{6}$/.test(otp)) {
      setError("Enter the six-digit code from your email.");
      return;
    }
    setLoading(true);
    try {
      await verifyOtp(otpEmail, otp);
      // Verification activates the account; sign in with the password already
      // supplied during registration so the user lands in the app.
      await login(otpEmail, form.password);
    } catch (err) {
      setError(fmtErr(err));
      if (err?.status === 400 && /expired/i.test(err.message)) setOtp("");
    } finally {
      setLoading(false);
    }
  };

  const resend = async () => {
    if (cooldown > 0 || loading) return;
    setError("");
    setNotice("");
    setLoading(true);
    try {
      const result = await resendOtp(otpEmail);
      setCooldown(Number(result.retryAfter) || 60);
      setOtp("");
      setNotice(result.message || `A new verification code was sent to ${otpEmail}.`);
    } catch (err) {
      const message = fmtErr(err);
      setError(message);
      if (err?.data?.retryAfter) setCooldown(Number(err.data.retryAfter));
    } finally {
      setLoading(false);
    }
  };

  const handleChange = (key) => (e) => {
    setForm({ ...form, [key]: e.target.value });
  };

  return (
    <div className="auth-page">
      {/* Animated Stock Market Background */}
      <div className="auth-bg">
        {BG_IMAGES.map((src, i) => (
          <div
            key={src}
            className={`auth-bg-image${i === bgIndex ? " active" : ""}`}
            style={{ backgroundImage: `url(${src})` }}
          />
        ))}
        <div className="auth-overlay" />
        {/* Floating stock indicators */}
        <div className="auth-floaters">
          <span className="floater f1">AAPL +2.45%</span>
          <span className="floater f2">TCS +1.19%</span>
          <span className="floater f3">RELIANCE +1.23%</span>
          <span className="floater f4">NIFTY 50 ▲</span>
          <span className="floater f5">INFY -0.77%</span>
          <span className="floater f6">GOLD +0.62%</span>
        </div>
        {/* Glowing chart line */}
        <svg className="auth-chart" viewBox="0 0 1200 400" preserveAspectRatio="none">
          <defs>
            <linearGradient id="authChartGrad" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="#60a5fa" stopOpacity="0.1" />
              <stop offset="50%" stopColor="#a78bfa" stopOpacity="0.9" />
              <stop offset="100%" stopColor="#34d399" stopOpacity="0.1" />
            </linearGradient>
            <filter id="authGlow" x="-20%" y="-20%" width="140%" height="140%">
              <feGaussianBlur stdDeviation="4" result="blur" />
              <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
            </filter>
          </defs>
          <polyline
            points="0,300 120,260 240,280 360,220 480,240 600,180 720,200 840,140 960,160 1080,100 1200,120"
            fill="none"
            stroke="url(#authChartGrad)"
            strokeWidth="2.5"
            filter="url(#authGlow)"
            className="auth-chart-line"
          />
        </svg>
        {/* Grid pattern */}
        <div className="auth-grid" />
        {/* Glowing orbs */}
        <div className="auth-orb o1" />
        <div className="auth-orb o2" />
        <div className="auth-orb o3" />
        {/* Animated price lines */}
        <div className="auth-line l1" />
        <div className="auth-line l2" />
        <div className="auth-line l3" />
        {/* Floating candlestick markers */}
        <div className="candle c1" />
        <div className="candle c2" />
        <div className="candle c3" />
        <div className="candle c4" />
        <div className="candle c5" />
      </div>

      <div className="auth-card">
        <div className="auth-header">
          <div className="logo">
            <div className="mark">
              <TrendingUp className="w-6 h-6" />
            </div>
            <div className="text">
              <div className="title">InvestIQ</div>
              <div className="tag">Stock Portfolio Management System</div>
            </div>
          </div>
          <div className="shield">
            <ShieldCheck className="w-5 h-5" />
            <span className="shield-text">Secure Login</span>
          </div>
        </div>

        {mode !== "otp" && (
          <div className="auth-tabs">
            <button type="button" className={`tab-btn ${mode === "login" ? "active" : ""}`} onClick={() => { setMode("login"); setError(""); setNotice(""); }}>
              Sign In
            </button>
            <button type="button" className={`tab-btn ${mode === "register" ? "active" : ""}`} onClick={() => { setMode("register"); setError(""); setNotice(""); }}>
              Create Account
            </button>
          </div>
        )}

        {notice && (
          <div className="auth-success" role="status" aria-live="polite">
            <span className="success-icon">✓</span>
            {notice}
          </div>
        )}
        {error && (
          <div className="auth-error" role="alert">
            <span className="error-icon">⚠</span>
            {error}
          </div>
        )}

        {mode === "otp" ? (
          <form onSubmit={verify} noValidate>
            <div style={{ marginBottom: 16 }}>
              <div style={{ fontWeight: 700, fontSize: "1rem", marginBottom: 6 }}>Verify your email</div>
              <div style={{ fontSize: "0.82rem", color: "#64748b", lineHeight: 1.5 }}>
                We sent a six-digit verification code to <strong>{otpEmail}</strong>. The code expires in {otpMinutes} minutes.
              </div>
            </div>
            <div className="form-group">
              <label className="form-label"><Mail className="form-icon" /> Verification code</label>
              <input
                className="form-control"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                placeholder="000000"
                autoFocus
                required
              />
            </div>
            <button className="btn btn-primary auth-submit" type="submit" disabled={loading || otp.length !== 6}>
              <ArrowRight className="w-4 h-4 mr-2" />
              {loading ? "Verifying..." : "Verify & Continue"}
            </button>
            <div style={{ marginTop: 14, textAlign: "center", fontSize: "0.8rem", color: "#64748b" }}>
              {cooldown > 0 ? (
                <span>You can request a new code in {cooldown}s</span>
              ) : (
                <button type="button" className="link-btn" onClick={resend} disabled={loading}>Resend code</button>
              )}
            </div>
            <div style={{ marginTop: 8, textAlign: "center" }}>
              <button type="button" className="link-btn" onClick={() => { setMode("login"); setOtp(""); setError(""); setNotice(""); }}>
                Back to sign in
              </button>
            </div>
          </form>
        ) : (
        <form onSubmit={submit} noValidate>
          {mode === "register" && (
            <div className="form-group">
              <label className="form-label">
                <User className="form-icon" /> Full Name
              </label>
              <input
                className="form-control"
                value={form.name}
                onChange={handleChange("name")}
                placeholder="John Doe"
                required
                autoComplete="name"
              />
            </div>
          )}
          {mode === "register" && (
            <div className="form-group">
              <label className="form-label">
                <AtSign className="form-icon" /> Username
              </label>
              <input
                className="form-control"
                value={form.username}
                onChange={handleChange("username")}
                placeholder="trupti_invests"
                required
                autoComplete="username"
                minLength={3}
                maxLength={30}
              />
            </div>
          )}
          <div className="form-group">
            <label className="form-label">
              <Mail className="form-icon" /> Email Address
            </label>
            <input
              className="form-control"
              type="email"
              value={form.email}
              onChange={handleChange("email")}
              placeholder="john@example.com"
              required
              autoComplete="email"
            />
          </div>
          <div className="form-group">
            <label className="form-label">
              <Lock className="form-icon" /> Password
            </label>
            <input
              className="form-control"
              type="password"
              value={form.password}
              onChange={handleChange("password")}
              placeholder="••••••••"
              required
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              minLength={8}
            />
          </div>
          {mode === "register" && (
            <div className="form-group">
              <label className="form-label">
                <UserCheck className="form-icon" /> Confirm Password
              </label>
              <input
                className="form-control"
                type="password"
                value={form.confirmPassword}
                onChange={handleChange("confirmPassword")}
                placeholder="Re-enter your password"
                required
                autoComplete="new-password"
                minLength={8}
              />
            </div>
          )}
          {mode === "register" && (
            <div className="form-group">
              <label className="form-label">
                <Percent className="form-icon" /> Risk Profile
              </label>
              <select className="form-control" value={form.risk_profile} onChange={handleChange("risk_profile")}>
                <option value="LOW">Low — Conservative</option>
                <option value="MEDIUM">Medium — Balanced</option>
                <option value="HIGH">High — Aggressive</option>
              </select>
            </div>
          )}
          <button className="btn btn-primary auth-submit" type="submit" disabled={loading}>
            <ArrowRight className="w-4 h-4 mr-2" />
            {loading ? "Please wait..." : mode === "login" ? "Sign In" : "Create Account"}
          </button>
        </form>
        )}

        <div className="auth-footer">
          {mode === "otp" ? (
            <><span>Need help?</span><button type="button" className="link-btn" onClick={resend} disabled={cooldown > 0 || loading}>Resend code</button></>
          ) : mode === "login" ? (
            <>
              <span>Don't have an account?</span>
              <button type="button" onClick={() => { setMode("register"); setError(""); setNotice(""); }} className="link-btn">Sign up</button>
              <span aria-hidden="true">·</span>
              <button type="button" className="link-btn" onClick={() => { window.location.hash = "#/forgot-password"; }}>Forgot Password?</button>
              <span aria-hidden="true">·</span>
              <button type="button" className="link-btn" onClick={() => { window.location.hash = "#/admin/login"; }}>Admin sign in</button>
            </>
          ) : (
            <>
              <span>Already have an account?</span>
              <button type="button" onClick={() => { setMode("login"); setError(""); setNotice(""); }} className="link-btn">Sign in</button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
