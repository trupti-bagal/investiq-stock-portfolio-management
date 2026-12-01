import { useEffect, useMemo, useRef, useState } from "react";

export default function SearchableSelect({
  value, options, onChange, placeholder = "Search options", emptyText = "No matches", id,
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const wrapperRef = useRef(null);
  const selected = options.find((option) => String(option.value) === String(value));

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return options;
    return options.filter((option) => String(option.label).toLowerCase().includes(needle));
  }, [options, query]);

  useEffect(() => {
    if (!open) return undefined;
    const onDocumentClick = (event) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target)) setOpen(false);
    };
    const onKeyDown = (event) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDocumentClick);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocumentClick);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div className="searchable-select" ref={wrapperRef}>
      <button
        id={id}
        className="form-control searchable-select-trigger"
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => { setQuery(""); setOpen((current) => !current); }}
      >
        <span>{selected?.label || placeholder}</span><span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="searchable-select-menu" role="listbox">
          <input
            className="form-control"
            autoFocus
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Type to filter…"
            aria-label="Filter options"
          />
          <div className="searchable-select-options">
            {filtered.length ? filtered.map((option) => (
              <button
                key={option.value}
                type="button"
                role="option"
                aria-selected={String(option.value) === String(value)}
                className={String(option.value) === String(value) ? "active" : ""}
                onClick={() => { onChange?.(option.value); setOpen(false); }}
              >
                {option.label}
              </button>
            )) : <div className="empty-state small">{emptyText}</div>}
          </div>
        </div>
      )}
    </div>
  );
}
