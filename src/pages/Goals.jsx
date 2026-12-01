import { useState } from "react";
import { useApp } from "../context/AppContext";
import ConfirmDialog from "../components/ConfirmDialog";

const fmt = (n) => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const ICONS = ["🎯", "🏠", "✈️", "🚗", "💍", "📚", "💻", "🛡️", "🌴", "💰"];

function GoalModal({ goal, onClose }) {
  const { addGoal, updateGoal } = useApp();
  const [form, setForm] = useState({
    name: goal?.name || "",
    targetAmount: goal?.targetAmount ?? "",
    currentAmount: goal?.currentAmount ?? 0,
    targetDate: goal?.targetDate ? String(goal.targetDate).slice(0, 10) : "",
    description: goal?.description || "",
    icon: goal?.icon || "🎯",
    status: goal?.status || "ACTIVE",
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (!form.name.trim()) return setError("Give your goal a name.");
    if (!(Number(form.targetAmount) > 0)) return setError("Target amount must be greater than zero.");
    if (Number(form.currentAmount) < 0) return setError("Saved amount cannot be negative.");
    setSaving(true);
    const payload = {
      name: form.name.trim(), targetAmount: Number(form.targetAmount),
      currentAmount: Number(form.currentAmount) || 0,
      targetDate: form.targetDate || null, description: form.description || null,
      icon: form.icon, status: form.status,
    };
    const res = goal ? await updateGoal(goal.goal_id, payload) : await addGoal(payload);
    setSaving(false);
    if (res && res.success) onClose(); else setError(res?.message || "Could not save goal");
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <div className="modal-header"><div className="modal-title">{goal ? "Edit Goal" : "Add Investment Goal"}</div><button className="modal-close" onClick={onClose}>✕</button></div>
        <form onSubmit={submit}>
          <div className="modal-body">
            {error && <div className="notification error" style={{ position: "static", marginBottom: 10 }}>{error}</div>}
            <div className="form-group"><label className="form-label">Goal name *</label><input className="form-control" value={form.name} onChange={set("name")} placeholder="e.g. Emergency Fund" required /></div>
            <div className="form-row">
              <div className="form-group"><label className="form-label">Target amount (₹) *</label><input className="form-control" type="number" min="1" step="0.01" value={form.targetAmount} onChange={set("targetAmount")} required /></div>
              <div className="form-group"><label className="form-label">Already saved (₹)</label><input className="form-control" type="number" min="0" step="0.01" value={form.currentAmount} onChange={set("currentAmount")} /></div>
            </div>
            <div className="form-row">
              <div className="form-group"><label className="form-label">Target date</label><input className="form-control" type="date" value={form.targetDate} onChange={set("targetDate")} /></div>
              <div className="form-group"><label className="form-label">Status</label><select className="form-control" value={form.status} onChange={set("status")}><option value="ACTIVE">Active</option><option value="PAUSED">Paused</option><option value="COMPLETED">Completed</option></select></div>
            </div>
            <div className="form-group"><label className="form-label">Description</label><input className="form-control" value={form.description} onChange={set("description")} placeholder="Optional note" /></div>
            <div className="form-group"><label className="form-label">Icon</label><div className="chips">{ICONS.map((i) => <span key={i} className={`chip ${form.icon === i ? "active" : ""}`} onClick={() => setForm({ ...form, icon: i })}>{i}</span>)}</div></div>
          </div>
          <div className="modal-footer"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button><button type="submit" className="btn btn-primary" disabled={saving}>{saving ? "Saving…" : "Save Goal"}</button></div>
        </form>
      </div>
    </div>
  );
}

export default function Goals() {
  const { goals, deleteGoal, updateGoalSaved } = useApp();
  const [modal, setModal] = useState(undefined);
  const [amountTarget, setAmountTarget] = useState(null);
  const [amountValue, setAmountValue] = useState("");
  const [amountError, setAmountError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState(null);
  const active = goals.filter((g) => g.status === "ACTIVE");
  const completed = goals.filter((g) => g.status === "COMPLETED" || g.currentAmount >= g.targetAmount).length;
  const totalTarget = goals.reduce((a, g) => a + Number(g.targetAmount), 0);
  const totalSaved = goals.reduce((a, g) => a + Number(g.currentAmount), 0);

  const openAmount = (goal) => {
    setAmountTarget(goal);
    setAmountValue("");
    setAmountError("");
  };

  const confirmAmount = async () => {
    if (!amountTarget) return;
    const added = Number(amountValue);
    if (!Number.isFinite(added) || added <= 0) {
      setAmountError("Enter a positive amount.");
      return;
    }
    await updateGoalSaved(amountTarget.goal_id, Number(amountTarget.currentAmount) + added);
    setAmountTarget(null);
    setAmountValue("");
  };

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div><div className="topbar-title">Investment Goals</div><div className="topbar-subtitle">Save towards something specific — progress updates instantly</div></div>
        <div className="topbar-actions"><button className="btn btn-primary btn-sm" onClick={() => setModal(null)}>+ Add Goal</button></div>
      </div>
      <div className="page-content">
        <div className="stats-grid" style={{ marginBottom: 18 }}>
          <div className="stat-card"><div className="stat-icon">🎯</div><div className="stat-label">GOALS</div><div className="stat-value">{goals.length}</div><div className="stat-sub">{active.length} active</div></div>
          <div className="stat-card"><div className="stat-icon">💰</div><div className="stat-label">TOTAL TARGET</div><div className="stat-value">{fmt(totalTarget)}</div><div className="stat-sub">Across all goals</div></div>
          <div className="stat-card"><div className="stat-icon">🏁</div><div className="stat-label">TOTAL SAVED</div><div className="stat-value">{fmt(totalSaved)}</div><div className="stat-sub">{totalTarget ? Math.round(totalSaved / totalTarget * 100) : 0}% of target</div></div>
          <div className="stat-card"><div className="stat-icon">✅</div><div className="stat-label">COMPLETED</div><div className="stat-value">{completed}</div><div className="stat-sub">Fully funded</div></div>
        </div>

        {goals.length === 0 ? (
          <div className="card empty-state"><div className="empty-state-icon">🎯</div><p>No goals yet. Add your first financial goal!</p><button className="btn btn-primary btn-sm" onClick={() => setModal(null)}>+ Add Goal</button></div>
        ) : (
          <div className="goals-grid">
            {goals.map((g) => {
              const target = Number(g.targetAmount);
              const saved = Number(g.currentAmount);
              const progress = Math.min(100, Math.round(saved / target * 100));
              const remaining = Math.max(0, target - saved);
              return (
                <div className="card goal-card" key={g.goal_id}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "start" }}>
                    <div style={{ fontSize: "2rem" }}>{g.icon || "🎯"}</div>
                    <span className={`goal-status ${String(g.status).toLowerCase()}`}>{g.status}</span>
                  </div>
                  <div className="goal-title">{g.name}</div>
                  {g.description && <div className="goal-description">{g.description}</div>}
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.82rem", marginTop: 12 }}>
                    <span style={{ color: "#64748b" }}>Saved {fmt(saved)}</span><strong>{fmt(target)}</strong>
                  </div>
                  <div className="progress-track"><div className="progress-fill" style={{ width: `${progress}%` }} /></div>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.75rem", color: "#64748b", marginTop: 6 }}>
                    <span>{progress}% complete</span><span>{remaining > 0 ? `${fmt(remaining)} to go` : "Goal achieved!"}</span>
                  </div>
                  {g.targetDate && <div className="goal-date">🎯 Target: {String(g.targetDate).slice(0, 10)}</div>}
                  <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
                    <button className="btn btn-success btn-sm" onClick={() => openAmount(g)}>+ Add money</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setModal(g)}>Edit</button>
                    <button className="btn btn-danger btn-sm" onClick={() => setDeleteTarget(g)}>Delete</button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
      {modal !== undefined && <GoalModal goal={modal} onClose={() => setModal(undefined)} />}
      <ConfirmDialog
        open={!!amountTarget}
        title={`Add money to ${amountTarget?.name || "goal"}`}
        description="Record the amount you have set aside. This is a manual savings record."
        confirmLabel="Add money"
        disabled={!amountValue}
        onCancel={() => setAmountTarget(null)}
        onConfirm={confirmAmount}
      >
        <div className="form-group">
          <label className="form-label" htmlFor="goal-amount">Amount in INR</label>
          <input id="goal-amount" className="form-control" type="number" min="0.01" step="0.01" value={amountValue} onChange={(e) => { setAmountValue(e.target.value); setAmountError(""); }} />
        </div>
        {amountError && <div className="form-error" style={{ marginTop: 8 }}>{amountError}</div>}
      </ConfirmDialog>
      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete goal?"
        description={deleteTarget ? `“${deleteTarget.name}” will be removed. Recorded trades are not affected.` : ""}
        confirmLabel="Delete goal"
        danger
        onCancel={() => setDeleteTarget(null)}
        onConfirm={async () => { await deleteGoal(deleteTarget.goal_id); setDeleteTarget(null); }}
      />
    </div>
  );
}
