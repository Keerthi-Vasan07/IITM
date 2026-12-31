import React, { useState } from "react";
import { api, setCsrfToken } from "../api.js";

export default function LoginPage({ needsSetup, onSuccess }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    const u = username.trim();
    if (!u || !password) {
      setError("Please enter both your username and password.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.login(u, password);
      setCsrfToken(res.csrf_token || "");
      onSuccess(res.user);
    } catch (err) {
      setError(err.message || "Sign in failed. Please check your credentials.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{
      minHeight: "100vh",
      display: "grid",
      placeItems: "center",
      background: "linear-gradient(135deg, #f1f5f9 0%, #e2e8f0 100%)",
      padding: 20,
    }}>
      <div className="card" style={{
        width: "min(420px, 100%)",
        padding: "32px 28px",
        boxShadow: "0 16px 40px rgba(15, 23, 42, 0.08)",
        borderRadius: 14,
        background: "#ffffff",
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 22 }}>
          <div style={{
            width: 40, height: 40, borderRadius: 10, background: "#2f6fed",
            display: "grid", placeItems: "center", flexShrink: 0,
          }}>
            <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true">
              <path d="M8 22V10h4v12zm6 0V14h4v8zm6 0V8h4v14z" fill="#fff" />
            </svg>
          </div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 17, color: "#0f172a", lineHeight: 1.2 }}>
              IITM Infrastructure
            </div>
            <div style={{ fontSize: 12, color: "#64748b" }}>Intelligence Platform</div>
          </div>
        </div>

        <h1 style={{ fontSize: 20, margin: "0 0 6px", color: "#0f172a" }}>Sign in</h1>
        <p className="small muted" style={{ margin: "0 0 18px" }}>
          Enter your administrator or team account credentials to continue.
        </p>

        {needsSetup && (
          <div className="notice small" role="alert" style={{ marginBottom: 14 }}>
            <b>Initial admin setup required.</b> Configure <code>ADMIN_USERNAME</code> and{" "}
            <code>ADMIN_PASSWORD</code> in <code>.env</code> (or run{" "}
            <code>python -m backend.auth create-admin --username &lt;name&gt;</code>) and restart the server.
          </div>
        )}

        {error && (
          <div role="alert" style={{
            marginBottom: 14, padding: "9px 12px", borderRadius: 8,
            background: "#fef2f2", border: "1px solid #fecaca", color: "#b91c1c", fontSize: 13,
          }}>
            {error}
          </div>
        )}

        <form onSubmit={submit} className="stack" style={{ gap: 14 }}>
          <label className="small" style={{ display: "grid", gap: 5, fontWeight: 500, color: "#334155" }}>
            Username
            <input
              type="text"
              autoComplete="username"
              autoFocus
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter username"
              disabled={busy}
              style={{ width: "100%", minHeight: 40, padding: "8px 12px", fontSize: 14 }}
            />
          </label>

          <label className="small" style={{ display: "grid", gap: 5, fontWeight: 500, color: "#334155" }}>
            Password
            <span style={{ position: "relative", display: "flex", alignItems: "center" }}>
              <input
                type={showPw ? "text" : "password"}
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                disabled={busy}
                style={{ width: "100%", minHeight: 40, padding: "8px 58px 8px 12px", fontSize: 14 }}
              />
              <button
                type="button"
                onClick={() => setShowPw((v) => !v)}
                aria-label={showPw ? "Hide password" : "Show password"}
                className="btn ghost sm"
                style={{ position: "absolute", right: 4, fontSize: 11, padding: "4px 8px" }}
              >
                {showPw ? "Hide" : "Show"}
              </button>
            </span>
          </label>

          <button
            type="submit"
            className="btn primary"
            disabled={busy || !username.trim() || !password}
            style={{ width: "100%", minHeight: 42, fontSize: 14, fontWeight: 600, marginTop: 4 }}
          >
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <div className="small faint" style={{ marginTop: 18, textAlign: "center" }}>
          Authorized access only. Contact your administrator for an account.
        </div>
      </div>
    </div>
  );
}
