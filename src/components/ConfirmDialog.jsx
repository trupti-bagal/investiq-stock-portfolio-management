import { useEffect, useRef } from "react";

export default function ConfirmDialog({
  open, title, description, children, confirmLabel = "Confirm",
  cancelLabel = "Cancel", danger = false, busy = false, disabled = false,
  confirmationText, confirmationValue, onConfirmationChange,
  onCancel, onConfirm,
}) {
  const confirmRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const previous = document.activeElement;
    const timer = setTimeout(() => {
      if (inputRef.current) inputRef.current.focus();
      else if (confirmRef.current) confirmRef.current.focus();
    }, 0);
    const onKeyDown = (event) => {
      if (event.key === "Escape" && !busy) onCancel?.();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("keydown", onKeyDown);
      if (previous && typeof previous.focus === "function") previous.focus();
    };
  }, [open, busy, onCancel]);

  if (!open) return null;
  return (
    <div className="modal-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onCancel?.(); }}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="confirm-dialog-title">
        <div className="modal-header">
          <div className="card-title" id="confirm-dialog-title">{title}</div>
          <button className="modal-close" type="button" aria-label="Close dialog" disabled={busy} onClick={onCancel}>×</button>
        </div>
        <div className="modal-body">
          {description && <p className="form-hint" style={{ marginBottom: 12 }}>{description}</p>}
          {children}
          {confirmationText && (
            <div className="form-group" style={{ marginTop: 14 }}>
              <label className="form-label" htmlFor="confirmation-input">
                Type <strong>{confirmationText}</strong> to confirm
              </label>
              <input
                id="confirmation-input"
                ref={inputRef}
                className="form-control"
                value={confirmationValue || ""}
                onChange={(e) => onConfirmationChange?.(e.target.value)}
                autoComplete="off"
                placeholder={confirmationText}
              />
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button className="btn btn-outline" type="button" disabled={busy} onClick={onCancel}>{cancelLabel}</button>
          <button
            ref={confirmRef}
            className={`btn ${danger ? "btn-danger" : "btn-primary"}`}
            type="button"
            disabled={busy || disabled}
            onClick={onConfirm}
          >
            {busy ? "Please wait…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
