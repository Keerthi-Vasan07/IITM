import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Loading } from "./common.jsx";

export default function UserManagement({ currentUser }) {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [role, setRole] = useState("VIEWER");

  const [resetTarget, setResetTarget] = useState(null);
  const [resetPw, setResetPw] = useState("");
  const [resetConfirm, setResetConfirm] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.adminUsers();
      setUsers(res.users || []);
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const create = async (e) => {
    e.preventDefault();
    setMsg(null);
    if (password !== confirmPassword) {
      setMsg({ kind: "err", text: "Passwords do not match." });
      return;
    }
    setBusy(true);
    try {
      await api.createUser({ username: username.trim(), password, confirm_password: confirmPassword, role });
      setUsername(""); setPassword(""); setConfirmPassword(""); setRole("VIEWER");
      setMsg({ kind: "ok", text: `User created with ${role} permissions.` });
      await load();
    } catch (err) {
      setMsg({ kind: "err", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const changeRole = async (u, nextRole) => {
    setBusy(true); setMsg(null);
    try {
      await api.updateUser(u.id, { role: nextRole });
      setMsg({ kind: "ok", text: `Updated ${u.username}'s permission to ${nextRole}.` });
      await load();
    } catch (err) {
      setMsg({ kind: "err", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const toggleActive = async (u) => {
    const action = u.is_active ? "deactivate" : "activate";
    if (!window.confirm(`${u.is_active ? "Deactivate" : "Activate"} account "${u.username}"?`)) return;
    setBusy(true); setMsg(null);
    try {
      await api.updateUser(u.id, { is_active: !u.is_active });
      setMsg({ kind: "ok", text: `Account ${u.username} ${action}d.` });
      await load();
    } catch (err) {
      setMsg({ kind: "err", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const remove = async (u) => {
    if (!window.confirm(`Permanently delete user account "${u.username}"?`)) return;
    setBusy(true); setMsg(null);
    try {
      await api.deleteUser(u.id);
      setMsg({ kind: "ok", text: `Deleted user ${u.username}.` });
      await load();
    } catch (err) {
      setMsg({ kind: "err", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const submitReset = async (e) => {
    e.preventDefault();
    if (!resetTarget) return;
    if (resetPw !== resetConfirm) {
      setMsg({ kind: "err", text: "Reset passwords do not match." });
      return;
    }
    setBusy(true); setMsg(null);
    try {
      await api.resetUserPassword(resetTarget.id, { password: resetPw, confirm_password: resetConfirm });
      setMsg({ kind: "ok", text: `Password reset for ${resetTarget.username}. Existing sessions invalidated.` });
      setResetTarget(null); setResetPw(""); setResetConfirm("");
      await load();
    } catch (err) {
      setMsg({ kind: "err", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack" style={{ gap: 14 }}>
      <div>
        <h1 style={{ margin: 0 }}>User Management</h1>
        <p className="muted small" style={{ marginTop: 4 }}>
          Administrator-only panel. Create Viewer (read-only) or Editor accounts, manage permissions, reset passwords, or deactivate access.
        </p>
      </div>

      {msg && (
        <div role="status" className={msg.kind === "ok" ? "badge blue" : "notice"} style={{ padding: "8px 12px" }}>
          {msg.text}
        </div>
      )}

      <div className="card">
        <h2 style={{ marginTop: 0, fontSize: 16 }}>Create User</h2>
        <form onSubmit={create} className="row" style={{ gap: 10, alignItems: "end", flexWrap: "wrap" }}>
          <label className="small">
            Username<br />
            <input required value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Enter username" style={{ minWidth: 170 }} />
          </label>
          <label className="small">
            Password<br />
            <input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Min 8 chars, letters + digits" style={{ minWidth: 185 }} />
          </label>
          <label className="small">
            Confirm Password<br />
            <input type="password" required minLength={8} value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} placeholder="Repeat password" style={{ minWidth: 165 }} />
          </label>
          <label className="small">
            Permission<br />
            <select value={role} onChange={(e) => setRole(e.target.value)} style={{ minWidth: 120 }}>
              <option value="VIEWER">VIEWER</option>
              <option value="EDITOR">EDITOR</option>
            </select>
          </label>
          <button className="btn primary" disabled={busy}>Create User</button>
        </form>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0, fontSize: 16 }}>Existing Users ({users.length})</h2>
        {loading ? <Loading what="users" /> : error ? <ErrorBox error={error} /> : (
          <div className="table-wrap">
            <table className="t">
              <thead>
                <tr>
                  <th>Username</th>
                  <th>Permission</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Last Login</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const isSelf = currentUser && currentUser.id === u.id;
                  const isAdmin = u.role === "ADMIN";
                  return (
                    <tr key={u.id}>
                      <td><b>{u.username}</b>{isSelf && <span className="faint small"> (you)</span>}</td>
                      <td>
                        {isAdmin ? (
                          <span className="badge blue">ADMIN</span>
                        ) : (
                          <select
                            value={u.role}
                            disabled={busy}
                            onChange={(e) => changeRole(u, e.target.value)}
                            aria-label={`Permission for ${u.username}`}
                          >
                            <option value="VIEWER">VIEWER</option>
                            <option value="EDITOR">EDITOR</option>
                          </select>
                        )}
                      </td>
                      <td>
                        <span className={"badge " + (u.is_active ? "blue" : "grey")}>
                          {u.is_active ? "Active" : "Inactive"}
                        </span>
                      </td>
                      <td className="small muted">{u.created_at || "—"}</td>
                      <td className="small muted">{u.last_login || "Never"}</td>
                      <td>
                        <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                          <button className="btn sm" disabled={busy} onClick={() => { setResetTarget(u); setResetPw(""); setResetConfirm(""); }}>
                            Reset Password
                          </button>
                          {!isSelf && (
                            <>
                              <button className="btn sm" disabled={busy} onClick={() => toggleActive(u)}>
                                {u.is_active ? "Deactivate" : "Activate"}
                              </button>
                              <button className="btn sm danger" disabled={busy} onClick={() => remove(u)}>
                                Delete
                              </button>
                            </>
                          )}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {resetTarget && (
        <div style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.45)", display: "grid", placeItems: "center", zIndex: 100, padding: 16 }}>
          <form className="card stack" style={{ width: "min(400px, 100%)", gap: 12, padding: 20 }} onSubmit={submitReset}>
            <h3 style={{ margin: 0 }}>Reset password for “{resetTarget.username}”</h3>
            <label className="small">
              New Password<br />
              <input type="password" required minLength={8} autoFocus value={resetPw} onChange={(e) => setResetPw(e.target.value)} style={{ width: "100%" }} />
            </label>
            <label className="small">
              Confirm New Password<br />
              <input type="password" required minLength={8} value={resetConfirm} onChange={(e) => setResetConfirm(e.target.value)} style={{ width: "100%" }} />
            </label>
            <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn sm" onClick={() => setResetTarget(null)}>Cancel</button>
              <button className="btn sm primary" disabled={busy}>Reset Password</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
