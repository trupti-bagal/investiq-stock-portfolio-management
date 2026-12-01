import { useCallback, useEffect, useState } from "react";
import { get, post, put } from "../api";

export default function AdminMarketData() {
  const [tab, setTab] = useState("companies");
  const [companies, setCompanies] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [newCompany, setNewCompany] = useState({ company_name: "", sector: "", industry: "" });
  const [editing, setEditing] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ search, page: String(page), pageSize: "25" });
      const data = await get(`/admin/companies?${params.toString()}`);
      setCompanies(data.companies || []);
      setTotal(data.total || 0);
    } catch (e) {
      setError(e.message || "Could not load companies");
    } finally {
      setLoading(false);
    }
  }, [search, page]);

  useEffect(() => {
    if (tab === "companies") load();
  }, [tab, load]);

  const createCompany = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await post("/admin/companies", newCompany);
      setNotice("Company created.");
      setNewCompany({ company_name: "", sector: "", industry: "" });
      load();
    } catch (e2) {
      setError(e2.message || "Could not create company");
    }
  };

  const saveEdit = async () => {
    if (!editing) return;
    try {
      await put(`/admin/companies/${editing.company_id}`, {
        company_name: editing.company_name,
        sector: editing.sector,
        industry: editing.industry,
      });
      setNotice("Company updated.");
      setEditing(null);
      load();
    } catch (e) {
      setError(e.message || "Could not update company");
    }
  };

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Market Data Management</div>
          <div className="topbar-subtitle">Manage company details and catalogue metadata. Customer financial records are not modified.</div>
        </div>
      </div>
      <div className="page-content">
        {notice && <div className="auth-success" role="status" onClick={() => setNotice("")}>{notice}</div>}
        {error && <div className="auth-error" role="alert">{error}</div>}

        <div className="tab-group" style={{ marginBottom: 16 }}>
          <button className={`tab-btn ${tab === "companies" ? "active" : ""}`} onClick={() => setTab("companies")}>Companies</button>
        </div>

        {tab === "companies" && (
          <>
            <div className="card" style={{ marginBottom: 18 }}>
              <div className="card-header"><div className="card-title">Add Company</div></div>
              <div className="card-body">
                <form className="form-grid-3" onSubmit={createCompany}>
                  <div className="form-group">
                    <label className="form-label">Company name</label>
                    <input className="form-control" value={newCompany.company_name}
                      onChange={(e) => setNewCompany({ ...newCompany, company_name: e.target.value })} required />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Sector</label>
                    <input className="form-control" value={newCompany.sector}
                      onChange={(e) => setNewCompany({ ...newCompany, sector: e.target.value })} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Industry</label>
                    <input className="form-control" value={newCompany.industry}
                      onChange={(e) => setNewCompany({ ...newCompany, industry: e.target.value })} />
                  </div>
                  <div style={{ gridColumn: "1 / -1" }}>
                    <button className="btn btn-primary btn-sm" type="submit">Add Company</button>
                  </div>
                </form>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <div className="card-title">Companies</div>
                  <div className="card-subtitle">{loading ? "Loading…" : `${total} companies`}</div>
                </div>
                <input className="form-control" style={{ maxWidth: 220 }} placeholder="Search" value={search}
                  onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
              </div>
              <div className="card-body">
                {loading ? <div className="loading-state">Loading…</div> : (
                  <div className="table-wrapper">
                    <table>
                      <thead><tr><th>Name</th><th>Sector</th><th>Industry</th><th>Actions</th></tr></thead>
                      <tbody>
                        {companies.map((c) => (
                          <tr key={c.company_id}>
                            <td className="td-name">{editing?.company_id === c.company_id ? (
                              <input className="form-control" value={editing.company_name}
                                onChange={(e) => setEditing({ ...editing, company_name: e.target.value })} />
                            ) : c.company_name}</td>
                            <td>{editing?.company_id === c.company_id ? (
                              <input className="form-control" value={editing.sector || ""}
                                onChange={(e) => setEditing({ ...editing, sector: e.target.value })} />
                            ) : (c.sector || "—")}</td>
                            <td>{editing?.company_id === c.company_id ? (
                              <input className="form-control" value={editing.industry || ""}
                                onChange={(e) => setEditing({ ...editing, industry: e.target.value })} />
                            ) : (c.industry || "—")}</td>
                            <td>
                              {editing?.company_id === c.company_id ? (
                                <div className="row-actions">
                                  <button className="btn btn-primary btn-sm" onClick={saveEdit}>Save</button>
                                  <button className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>Cancel</button>
                                </div>
                              ) : (
                                <button className="btn btn-ghost btn-sm" onClick={() => setEditing({ ...c })}>Edit</button>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}