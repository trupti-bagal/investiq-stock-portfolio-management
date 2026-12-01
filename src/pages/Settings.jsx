import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import { useAuth } from "../context/AuthContext";
import { download, get, post, put } from "../api";
import ConfirmDialog from "../components/ConfirmDialog";
import SearchableSelect from "../components/SearchableSelect";

const APP_VERSION = "1.0.0";
const SECTIONS = [
  ["profile", "Profile"], ["appearance", "Appearance"], ["security", "Security"],
  ["notifications", "Notifications"], ["portfolio", "Portfolio preferences"],
  ["data", "Data management"], ["account", "Account management"], ["about", "About"],
];
const DATE_FORMATS = [
  ["YYYY-MM-DD", "2026-11-26"], ["DD/MM/YYYY", "26/11/2026"],
  ["MM/DD/YYYY", "11/26/2026"], ["DD MMM YYYY", "26 Nov 2026"],
];
const EXPORT_FILES = [
  ["Transactions", "All active trades and audited corrections", "/export/transactions", "investiq-transactions.csv"],
  ["Holdings", "Current holdings with manual prices and valuation dates", "/export/holdings", "investiq-holdings.csv"],
  ["Dividends", "Recorded dividend and IDCW income", "/export/dividends", "investiq-dividends.csv"],
  ["SIP history", "Manually recorded instalments only", "/export/sip-instalments", "investiq-sip-history.csv"],
];

const passwordRules = (value) => [
  { label: "At least 8 characters", ok: value.length >= 8 },
  { label: "Upper and lower case", ok: /[a-z]/.test(value) && /[A-Z]/.test(value) },
  { label: "At least one number", ok: /\d/.test(value) },
  { label: "At least one special character", ok: /[^A-Za-z0-9]/.test(value) },
];

export default function Settings() {
  const {
    portfolios, currentPortfolioId, summary, preferences, notificationPrefs,
    savePreferences, saveNotificationPreferences, showNotification,
  } = useApp();
  const { user, logoutCurrent, logoutAll, reload, clearLocalSession } = useAuth();

  const [catalogue, setCatalogue] = useState(null);
  const [catalogueError, setCatalogueError] = useState("");
  const [catalogueAttempt, setCatalogueAttempt] = useState(0);

  const [profile, setProfile] = useState({ name: "", username: "", phone: "", risk_profile: "MEDIUM" });
  const [profileError, setProfileError] = useState("");
  const [profileBusy, setProfileBusy] = useState(false);

  const [appearanceError, setAppearanceError] = useState("");
  const [appearanceBusy, setAppearanceBusy] = useState(false);
  const [portfolioPrefs, setPortfolioPrefs] = useState({ dateFormat: "YYYY-MM-DD", defaultPortfolioId: "" });
  const [portfolioPrefsError, setPortfolioPrefsError] = useState("");

  const [security, setSecurity] = useState(null);
  const [securityError, setSecurityError] = useState("");
  const [password, setPassword] = useState({ current: "", next: "", confirm: "" });
  const [passwordError, setPasswordError] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [logoutDialog, setLogoutDialog] = useState(null);
  const [logoutBusy, setLogoutBusy] = useState(false);

  const [notificationError, setNotificationError] = useState("");
  const [exportBusy, setExportBusy] = useState("");
  const [accountPreview, setAccountPreview] = useState(null);
  const [accountDialog, setAccountDialog] = useState(false);
  const [accountPreviewBusy, setAccountPreviewBusy] = useState(false);
  const [accountConfirm, setAccountConfirm] = useState("");
  const [accountPassword, setAccountPassword] = useState("");
  const [accountError, setAccountError] = useState("");
  const [accountBusy, setAccountBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    setCatalogue(null);
    setCatalogueError("");
    get("/settings/catalogue")
      .then((data) => { if (alive) setCatalogue(data); })
      .catch((error) => { if (alive) setCatalogueError(error.message || "Catalogue counts could not be loaded."); });
    return () => { alive = false; };
  }, [catalogueAttempt]);

  useEffect(() => {
    if (!user) return;
    get("/auth/me").then((data) => {
      setProfile({
        name: data.user?.name || "",
        username: data.user?.username || "",
        phone: data.user?.phone || "",
        risk_profile: data.user?.risk_profile || "MEDIUM",
      });
    }).catch(() => {});
    get("/auth/security").then(setSecurity).catch((error) => setSecurityError(error.message || "Security details unavailable."));
  }, [user]);

  useEffect(() => {
    setPortfolioPrefs({
      dateFormat: preferences.dateFormat || "YYYY-MM-DD",
      defaultPortfolioId: preferences.defaultPortfolioId || "",
    });
  }, [preferences.dateFormat, preferences.defaultPortfolioId]);

  const rules = useMemo(() => passwordRules(password.next), [password.next]);

  const jumpTo = (id) => {
    document.getElementById(`settings-${id}`)?.scrollIntoView({
      behavior: preferences.display?.reduceMotion ? "auto" : "smooth", block: "start",
    });
  };

  const changeAppearance = async (patch) => {
    setAppearanceBusy(true);
    setAppearanceError("");
    try { await savePreferences(patch); }
    catch (error) { setAppearanceError(error.message || "Preference could not be saved."); }
    finally { setAppearanceBusy(false); }
  };

  const saveProfile = async (event) => {
    event.preventDefault();
    const name = profile.name.trim();
    if (name.length < 2 || name.length > 120) {
      setProfileError("Name must be between 2 and 120 characters.");
      return;
    }
    const username = profile.username.trim();
    if (!/^[A-Za-z0-9_.-]{3,30}$/.test(username)) {
      setProfileError("Username must be 3 to 30 characters and use only letters, numbers, dots, dashes or underscores.");
      return;
    }
    if (profile.phone.length > 20) {
      setProfileError("Phone number must be 20 characters or fewer.");
      return;
    }
    setProfileBusy(true);
    setProfileError("");
    try {
      const result = await put("/auth/me", {
        name, username, phone: profile.phone, risk_profile: profile.risk_profile,
      });
      await reload();
      setProfile((current) => ({
        ...current, name: result.user?.name || name, username: result.user?.username || username,
        phone: result.user?.phone || "", risk_profile: result.user?.risk_profile || current.risk_profile,
      }));
      showNotification(result.message || "Profile updated", "success", "security");
    } catch (error) {
      setProfileError(error.message || "Profile could not be saved.");
    } finally { setProfileBusy(false); }
  };

  const submitPassword = async (event) => {
    event.preventDefault();
    setPasswordError("");
    if (password.next !== password.confirm) {
      setPasswordError("New password and confirmation do not match.");
      return;
    }
    setPasswordBusy(true);
    try {
      const result = await post("/auth/change-password", {
        current_password: password.current, new_password: password.next, confirm_password: password.confirm,
      });
      showNotification(result.message || "Password changed. Please sign in again.", "success", "security");
      setPassword({ current: "", next: "", confirm: "" });
      window.setTimeout(clearLocalSession, 1200);
    } catch (error) {
      setPasswordError(error.message || "Password could not be changed.");
    } finally { setPasswordBusy(false); }
  };

  const confirmLogout = async () => {
    setLogoutBusy(true);
    try {
      if (logoutDialog === "current") {
        await logoutCurrent();
      } else {
        await logoutAll();
      }
    } finally {
      setLogoutBusy(false);
      setLogoutDialog(null);
    }
  };

  const toggleNotification = async (type, enabled) => {
    setNotificationError("");
    try { await saveNotificationPreferences({ [type]: enabled }); }
    catch (error) { setNotificationError(error.message || "Preference could not be saved."); }
  };

  const savePortfolioPrefs = async (event) => {
    event.preventDefault();
    setPortfolioPrefsError("");
    try {
      await savePreferences({
        dateFormat: portfolioPrefs.dateFormat,
        defaultPortfolioId: portfolioPrefs.defaultPortfolioId || null,
      });
      const selected = portfolios.find((p) => p.portfolio_id === Number(portfolioPrefs.defaultPortfolioId));
      if (selected) showNotification(`${selected.portfolio_name} is now your default portfolio`, "success", "security");
    } catch (error) {
      setPortfolioPrefsError(error.message || "Preferences could not be saved.");
    }
  };

  const runExport = async (path, filename) => {
    setExportBusy(path);
    try {
      await download(path, filename);
      showNotification(`${filename} downloaded`, "info", "general");
    } catch (error) {
      showNotification(error.message || "Export failed", "error");
    } finally { setExportBusy(""); }
  };

  const openAccountDialog = async () => {
    setAccountDialog(true);
    setAccountError("");
    setAccountConfirm("");
    setAccountPassword("");
    setAccountPreview(null);
    setAccountPreviewBusy(true);
    try { setAccountPreview(await get("/auth/account/deletion-preview")); }
    catch (error) { setAccountError(error.message || "Deletion preview could not be loaded."); }
    finally { setAccountPreviewBusy(false); }
  };

  const confirmDeactivation = async () => {
    setAccountBusy(true);
    setAccountError("");
    try {
      const result = await post("/auth/account/delete", {
        confirmation: accountConfirm, password: accountPassword,
      });
      showNotification(result.message || "Account deactivated", "success", "security");
      setAccountDialog(false);
      window.setTimeout(clearLocalSession, 1200);
    } catch (error) {
      setAccountError(error.message || "Account could not be deactivated.");
    } finally { setAccountBusy(false); }
  };

  const portfolioOptions = portfolios.map((portfolio) => ({
    value: portfolio.portfolio_id, label: portfolio.portfolio_name,
  }));
  const notificationEvents = notificationPrefs
    ? Object.entries(notificationPrefs).map(([type, enabled]) => ({ type, enabled }))
    : [];

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Settings</div>
          <div className="topbar-subtitle">Profile, appearance, security and data controls for your account</div>
        </div>
      </div>

      <div className="page-content">
        <div className="info-strip" style={{ marginBottom: 18 }}>
          InvestIQ is a manual investment tracker. It never connects to a bank, places real orders, or stores payment credentials.
        </div>

        <div className="settings-jump" aria-label="Settings sections">
          {SECTIONS.map(([id, label]) => (
            <button key={id} className="btn btn-ghost btn-sm" type="button" onClick={() => jumpTo(id)}>{label}</button>
          ))}
        </div>

        <section className="card settings-section" id="settings-profile">
          <div className="card-header"><div><div className="card-title">Profile</div><div className="card-subtitle">Your personal details stored with this account</div></div></div>
          <div className="card-body">
            <form className="form-grid-3" onSubmit={saveProfile}>
              <div className="form-group">
                <label className="form-label" htmlFor="profile-name">Name</label>
                <input id="profile-name" className="form-control" value={profile.name} onChange={(e) => setProfile({ ...profile, name: e.target.value })} />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="profile-username">Username</label>
                <input id="profile-username" className="form-control" value={profile.username} maxLength={30} onChange={(e) => setProfile({ ...profile, username: e.target.value })} autoComplete="username" />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="profile-email">Email</label>
                <input id="profile-email" className="form-control" value={user?.email || ""} disabled />
                <div className="form-hint">Changing email requires a new verification code and is not available here.</div>
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="profile-phone">Phone</label>
                <input id="profile-phone" className="form-control" value={profile.phone} maxLength={20} onChange={(e) => setProfile({ ...profile, phone: e.target.value })} placeholder="Optional" />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="profile-risk">Risk profile</label>
                <select id="profile-risk" className="form-control" value={profile.risk_profile} onChange={(e) => setProfile({ ...profile, risk_profile: e.target.value })}>
                  <option value="LOW">Low</option><option value="MEDIUM">Medium</option><option value="HIGH">High</option>
                </select>
              </div>
              <div className="form-group">
                <span className="form-label">Email verification</span>
                <div className="settings-row"><span>{security?.emailVerified || user?.emailVerified || user?.email_verified ? "Verified" : "Not verified"}</span></div>
              </div>
              <div className="form-group">
                <span className="form-label">Member since</span>
                <div className="settings-row"><span>{String(user?.registration_date || "—").slice(0, 10)}</span></div>
              </div>
              {profileError && <div className="form-error" style={{ gridColumn: "1 / -1" }}>{profileError}</div>}
              <div style={{ gridColumn: "1 / -1" }}>
                <button className="btn btn-primary" type="submit" disabled={profileBusy}>{profileBusy ? "Saving…" : "Save profile"}</button>
              </div>
            </form>
          </div>
        </section>

        <section className="card settings-section" id="settings-appearance">
          <div className="card-header"><div><div className="card-title">Appearance</div><div className="card-subtitle">Applied across tables, charts, forms, modals and navigation</div></div></div>
          <div className="card-body">
            {appearanceError && <div className="form-error" style={{ marginBottom: 12 }}>{appearanceError}</div>}
            <div className="theme-options">
              {[
                ["LIGHT", "Light", "☀️"], ["DARK", "Dark", "🌙"],
              ].map(([value, label, icon]) => (
                <button
                  key={value}
                  type="button"
                  className={`theme-option ${preferences.theme === value ? "active" : ""}`}
                  aria-pressed={preferences.theme === value}
                  disabled={appearanceBusy}
                  onClick={() => changeAppearance({ theme: value })}
                >
                  <span className="theme-icon">{icon}</span><strong>{label}</strong>
                </button>
              ))}
            </div>
            <div className="form-hint" style={{ marginTop: 8 }}>
              Light is the default. Your choice is saved automatically and is never taken from your device settings.
            </div>
            <div className="display-options">
              {[
                ["compactTables", "Compact tables", "Reduce row spacing on data-heavy pages"],
                ["highContrast", "Higher contrast", "Stronger borders and text contrast"],
                ["reduceMotion", "Reduce motion", "Minimise transitions and smooth scrolling"],
              ].map(([key, label, hint]) => (
                <label className="toggle-row" key={key}>
                  <span><strong>{label}</strong><small>{hint}</small></span>
                  <input
                    type="checkbox"
                    checked={!!preferences.display?.[key]}
                    disabled={appearanceBusy}
                    onChange={(event) => changeAppearance({ display: { [key]: event.target.checked } })}
                  />
                </label>
              ))}
            </div>
          </div>
        </section>

        <section className="card settings-section" id="settings-security">
          <div className="card-header"><div><div className="card-title">Security</div><div className="card-subtitle">Password, verification and active session controls</div></div></div>
          <div className="card-body">
            {securityError && <div className="form-error" style={{ marginBottom: 12 }}>{securityError}</div>}
            <div className="grid-2">
              <form onSubmit={submitPassword}>
                <div className="form-group">
                  <label className="form-label" htmlFor="current-password">Current password</label>
                  <input id="current-password" className="form-control" type="password" autoComplete="current-password" value={password.current} onChange={(e) => setPassword({ ...password, current: e.target.value })} />
                </div>
                <div className="form-group">
                  <label className="form-label" htmlFor="new-password">New password</label>
                  <input id="new-password" className="form-control" type="password" autoComplete="new-password" value={password.next} onChange={(e) => setPassword({ ...password, next: e.target.value })} />
                </div>
                <div className="form-group">
                  <label className="form-label" htmlFor="confirm-password">Confirm new password</label>
                  <input id="confirm-password" className="form-control" type="password" autoComplete="new-password" value={password.confirm} onChange={(e) => setPassword({ ...password, confirm: e.target.value })} />
                </div>
                <div className="password-rules">
                  {rules.map((rule) => <span key={rule.label} className={rule.ok ? "ok" : ""}>{rule.ok ? "✓" : "○"} {rule.label}</span>)}
                </div>
                {passwordError && <div className="form-error" style={{ marginTop: 10 }}>{passwordError}</div>}
                <button className="btn btn-primary" type="submit" style={{ marginTop: 14 }} disabled={passwordBusy || !password.current || !password.next}>
                  {passwordBusy ? "Changing…" : "Change password"}
                </button>
                <div className="form-hint" style={{ marginTop: 6 }}>Changing your password signs you out of every device.</div>
              </form>
              <div>
                <div className="settings-row"><span>Email verification</span><strong>{security?.emailVerified ? "Verified" : "Pending / not verified"}</strong></div>
                <div className="settings-row"><span>Last sign-in</span><strong>{security?.lastLoginAt ? String(security.lastLoginAt).replace("T", " ").slice(0, 16) : "Not recorded yet"}</strong></div>
                <div className="settings-row"><span>Password last changed</span><strong>{security?.passwordChangedAt ? String(security.passwordChangedAt).slice(0, 10) : "Since account creation"}</strong></div>
                <div className="settings-row"><span>Login two-factor authentication</span><strong>Not enabled</strong></div>
                <div className="settings-row"><span>Email code delivery</span><strong>{security ? (security.otpEmailDeliveryConfigured ? "Configured" : "Requires SMTP setup") : "Checking…"}</strong></div>
                <div className="row-actions" style={{ marginTop: 14 }}>
                  <button className="btn btn-outline btn-sm" type="button" onClick={() => setLogoutDialog("current")}>Sign out this device</button>
                  <button className="btn btn-outline btn-sm" type="button" onClick={() => setLogoutDialog("all")}>Sign out all devices</button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="card settings-section" id="settings-notifications">
          <div className="card-header"><div><div className="card-title">Notifications</div><div className="card-subtitle">In-app confirmation messages only</div></div></div>
          <div className="card-body">
            <div className="info-strip warning" style={{ marginBottom: 14 }}>
              These preferences do not send email, SMS or push notifications. Email is used only for account verification codes when SMTP is configured.
            </div>
            {notificationError && <div className="form-error" style={{ marginBottom: 12 }}>{notificationError}</div>}
            <div className="notification-options">
              {(notificationEvents.length ? notificationEvents : [
                { type: "trade", enabled: true }, { type: "price", enabled: true }, { type: "goal", enabled: true },
                { type: "sip", enabled: true }, { type: "security", enabled: true },
              ]).map((event) => {
                const labels = {
                  trade: ["Trade confirmations", "Bought, sold and audited deletion messages"],
                  price: ["Price updates", "Manual price and valuation messages"],
                  goal: ["Goal updates", "Savings goal changes"],
                  sip: ["SIP records", "Manually recorded instalments"],
                  security: ["Security changes", "Profile, password and preference confirmations"],
                };
                return (
                  <label className="toggle-row" key={event.type}>
                    <span><strong>{labels[event.type]?.[0] || event.type}</strong><small>{labels[event.type]?.[1]}</small></span>
                    <input type="checkbox" checked={!!event.enabled} onChange={(e) => toggleNotification(event.type, e.target.checked)} />
                  </label>
                );
              })}
            </div>
          </div>
        </section>

        <section className="card settings-section" id="settings-portfolio">
          <div className="card-header"><div><div className="card-title">Portfolio preferences</div><div className="card-subtitle">Display defaults for your investment data</div></div></div>
          <div className="card-body">
            <form className="form-grid-3" onSubmit={savePortfolioPrefs}>
              <div className="form-group">
                <label className="form-label" htmlFor="currency-pref">Display currency</label>
                <input id="currency-pref" className="form-control" value="INR — Indian Rupee" disabled />
                <div className="form-hint">Other currencies are not converted because no verified FX source is connected.</div>
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="date-format">Date format</label>
                <select id="date-format" className="form-control" value={portfolioPrefs.dateFormat} onChange={(e) => setPortfolioPrefs({ ...portfolioPrefs, dateFormat: e.target.value })}>
                  {DATE_FORMATS.map(([value, example]) => <option key={value} value={value}>{example}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="default-portfolio">Default portfolio</label>
                <SearchableSelect id="default-portfolio" value={portfolioPrefs.defaultPortfolioId || currentPortfolioId || ""} options={portfolioOptions} onChange={(value) => setPortfolioPrefs({ ...portfolioPrefs, defaultPortfolioId: value })} placeholder="Choose a portfolio" />
              </div>
              {portfolioPrefsError && <div className="form-error" style={{ gridColumn: "1 / -1" }}>{portfolioPrefsError}</div>}
              <div style={{ gridColumn: "1 / -1" }}>
                <button className="btn btn-primary" type="submit">Save portfolio preferences</button>
              </div>
            </form>
          </div>
        </section>

        <section className="card settings-section" id="settings-data">
          <div className="card-header"><div><div className="card-title">Data management</div><div className="card-subtitle">Download your own records as CSV</div></div></div>
          <div className="card-body">
            <div className="info-strip" style={{ marginBottom: 14 }}>
              Exports include only portfolios, SIPs and records owned by your account. Amounts are in INR and valuations use only manually updated prices.
            </div>
            <div className="export-grid">
              {EXPORT_FILES.map(([label, hint, path, filename]) => (
                <button key={path} className="export-card" type="button" disabled={!!exportBusy} onClick={() => runExport(path, filename)}>
                  <strong>{label}</strong><span>{hint}</span><small>{exportBusy === path ? "Preparing download…" : "Download CSV"}</small>
                </button>
              ))}
            </div>
          </div>
        </section>

        <section className="card settings-section" id="settings-account">
          <div className="card-header"><div><div className="card-title">Account management</div><div className="card-subtitle">Session control and account deletion</div></div></div>
          <div className="card-body">
            <div className="settings-row"><span>Account status</span><strong>{security?.accountStatus || "ACTIVE"}</strong></div>
            <div className="settings-row"><span>Active portfolio</span><strong>{portfolios.find((p) => p.portfolio_id === currentPortfolioId)?.portfolio_name || "—"}</strong></div>
            <div className="settings-row"><span>Holdings valued</span><strong>{summary?.holding_count ?? "—"}</strong></div>
            <div className="row-actions" style={{ marginTop: 14 }}>
              <button className="btn btn-outline btn-sm" type="button" onClick={() => setLogoutDialog("current")}>Sign out this device</button>
              <button className="btn btn-outline btn-sm" type="button" onClick={() => setLogoutDialog("all")}>Sign out all devices</button>
              <button className="btn btn-danger btn-sm" type="button" onClick={openAccountDialog}>Delete account</button>
            </div>
            <div className="form-hint" style={{ marginTop: 10 }}>
              Account deletion permanently disables sign-in. This version retains financial records and audit history; it never erases immutable trade history.
            </div>
          </div>
        </section>

        <section className="card settings-section" id="settings-about">
          <div className="card-header"><div><div className="card-title">About</div><div className="card-subtitle">Application and data-source information</div></div></div>
          <div className="card-body">
            <div className="settings-row"><span>Application</span><strong>InvestIQ Portfolio Management System</strong></div>
            <div className="settings-row"><span>Version</span><strong>{APP_VERSION}</strong></div>
            <div className="settings-row"><span>Purpose</span><strong>Manual tracking of Indian equities, mutual funds, SIPs, goals and dividends</strong></div>
            <div className="settings-row"><span>Technology</span><strong>React + Vite frontend, Flask REST API, MySQL database</strong></div>
            <div className="settings-row"><span>Official NAV source</span><strong>AMFI NAVAll.txt reference data</strong></div>
            <div className="settings-row"><span>Catalogue instruments</span><strong>{catalogue ? catalogue.total.toLocaleString("en-IN") : catalogueError ? "Unavailable" : "Loading…"}</strong></div>
            <div className="settings-row"><span>AMFI schemes</span><strong>{catalogue ? catalogue.mutualFunds.toLocaleString("en-IN") : "—"}</strong></div>
            <div className="settings-row"><span>Benchmark rankings</span><strong>Not available</strong></div>
            {catalogueError && (
              <div className="error-state">
                <span>{catalogueError}</span>
                <button className="btn btn-primary btn-sm" type="button" onClick={() => setCatalogueAttempt((n) => n + 1)}>Retry</button>
              </div>
            )}
          </div>
        </section>
      </div>

      <ConfirmDialog
        open={!!logoutDialog}
        title={logoutDialog === "current" ? "Sign out this device?" : "Sign out all devices?"}
        description={logoutDialog === "current"
          ? "Your other signed-in devices will keep working. This browser will be signed out."
          : "Every device signed in to this account will need to sign in again."}
        confirmLabel="Sign out"
        busy={logoutBusy}
        onCancel={() => setLogoutDialog(null)}
        onConfirm={confirmLogout}
      />

      <ConfirmDialog
        open={accountDialog}
        title="Delete account?"
        description="This is a permanent deactivation, not a reversible sign-out."
        confirmLabel="Deactivate account"
        danger
        busy={accountBusy || accountPreviewBusy}
        disabled={accountConfirm.trim().toUpperCase() !== "DELETE" || !accountPassword || !!accountPreviewBusy}
        confirmationText="DELETE"
        confirmationValue={accountConfirm}
        onConfirmationChange={setAccountConfirm}
        onCancel={() => setAccountDialog(false)}
        onConfirm={confirmDeactivation}
      >
        {accountPreviewBusy ? <div className="loading-state">Preparing deletion preview…</div> : accountError ? <div className="error-state">{accountError}</div> : accountPreview && (
          <>
            <div className="delete-detail-card">
              {Object.entries(accountPreview.counts).map(([key, value]) => (
                <div key={key}><span>{key.replace(/([A-Z])/g, " $1")}</span><strong>{value}</strong></div>
              ))}
            </div>
            <div className="delete-blocked" style={{ marginTop: 12 }}>
              Financial records, manual price history and deletion audits are retained. This action cannot be undone from the app, and automatic reactivation is not available.
            </div>
            <div className="form-group" style={{ marginTop: 12 }}>
              <label className="form-label" htmlFor="account-delete-password">Confirm with your password</label>
              <input id="account-delete-password" className="form-control" type="password" value={accountPassword} onChange={(e) => setAccountPassword(e.target.value)} autoComplete="current-password" />
            </div>
          </>
        )}
      </ConfirmDialog>
    </div>
  );
}
