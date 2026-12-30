import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Point relative /api calls at the running Flask server.
const base = process.env.API_BASE || "http://127.0.0.1:5055";
const realFetch = globalThis.fetch;
globalThis.fetch = (url, opts) => realFetch(typeof url === "string" && url.startsWith("/") ? base + url : url, opts);
window.confirm = () => true;
window.prompt = () => "Saved from history";
afterEach(() => { cleanup(); sessionStorage.clear(); });
