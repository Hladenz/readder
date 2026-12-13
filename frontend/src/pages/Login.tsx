import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { api, type User } from "../api";

export default function Login() {
  const qc = useQueryClient();
  const [username, setU] = useState("");
  const [password, setP] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { qc.setQueryData(["me"], await api<User>("/auth/login", { method: "POST", json: { username, password } })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const field = "mt-1.5 w-full rounded-xl bg-ink/70 px-4 py-3 text-paper ring-1 ring-paper/10 placeholder:text-dust/50 focus:ring-2 focus:ring-brass focus:outline-none";

  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden overflow-hidden lg:block" aria-hidden>
        <div className="absolute inset-x-12 bottom-16 flex flex-col gap-14">
          {[0, 1, 2].map((row) => (
            <div key={row} className="tile-row">
              {Array.from({ length: 7 }).map((_, i) => (
                <div key={i} className="tile">
                  <span className="ledge-seg" />
                  <div className="book aspect-[2/3]" style={{ background: ["#2c5241", "#4a3a5c", "#5c3a32", "#2f4a5c", "#6e5427", "#1d3a2d"][(i * 7 + row * 3) % 6] }} />
                </div>
              ))}
            </div>
          ))}
        </div>
        <div className="absolute inset-0 bg-gradient-to-r from-transparent via-transparent to-ink" />
        <div className="absolute inset-0 bg-gradient-to-t from-ink/10 via-ink/40 to-ink" />
        <p className="absolute top-14 left-12 max-w-md font-serif text-5xl leading-[1.05] font-medium text-paper">
          Ask for a book tonight. Find it on your Kindle tomorrow.
        </p>
      </div>

      <div className="flex items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm">
          <img src="/icon.svg" alt="" className="size-14" />
          <h1 className="mt-6 font-serif text-4xl font-semibold">Sign in to Readder</h1>
          <p className="mt-2 text-dust">Use your Calibre-Web account.</p>

          <label className="mt-8 block text-sm font-medium text-dust">Username
            <input className={field} value={username} onChange={(e) => setU(e.target.value)} autoComplete="username" autoFocus required />
          </label>
          <label className="mt-4 block text-sm font-medium text-dust">Password
            <input className={field} type="password" value={password} onChange={(e) => setP(e.target.value)} autoComplete="current-password" required />
          </label>
          {err && <p className="mt-4 rounded-lg bg-rust/10 px-3 py-2 text-sm text-rust ring-1 ring-rust/30" role="alert">{err}</p>}
          <button disabled={busy} className="mt-6 flex w-full items-center justify-center gap-2 rounded-xl bg-brass py-3.5 font-semibold text-ink hover:bg-brass-hi disabled:opacity-60">
            {busy && <Loader2 size={18} className="animate-spin" />}Sign in
          </button>
        </form>
      </div>
    </div>
  );
}
