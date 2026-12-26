import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { RotateCw, Search, Send, Trash2, X } from "lucide-react";
import { api, type Req } from "../api";
import { useMe } from "../auth";
import Cover from "../components/Cover";
import StatusTrail, { StatusPill } from "../components/StatusTrail";

const ago = (iso: string) => {
  const s = (Date.now() - new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z").getTime()) / 1000;
  const f = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (s < 3600) return f.format(-Math.max(1, Math.round(s / 60)), "minute");
  if (s < 86400) return f.format(-Math.round(s / 3600), "hour");
  return f.format(-Math.round(s / 86400), "day");
};

function RequestRow({ r, showUser }: { r: Req; showUser: boolean }) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["requests"] });
  const retry = useMutation({ mutationFn: () => api(`/requests/${r.id}/retry`, { method: "POST" }), onSuccess: refresh });
  const del = useMutation({ mutationFn: () => api(`/requests/${r.id}`, { method: "DELETE" }), onSuccess: refresh });
  const btn = "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm text-dust ring-1 ring-paper/10 hover:bg-moss hover:text-paper disabled:opacity-50";

  return (
    <li className="grid grid-cols-[64px_minmax(0,1fr)] gap-x-4 rounded-2xl bg-shelf/80 p-4 ring-1 ring-paper/5 sm:grid-cols-[84px_minmax(0,1fr)] sm:gap-x-6 sm:p-5">
      <Cover src={r.cover_url} title={r.title} author={r.author} />
      <div className="min-w-0">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="min-w-0">
            <h3 className="font-serif text-xl leading-tight font-semibold">{r.title}</h3>
            <p className="mt-0.5 text-sm text-dust">
              {r.author}{showUser && <> for <span className="text-paper">{r.username}</span></>}, requested {ago(r.created_at)}
            </p>
          </div>
          <StatusPill status={r.status} />
        </div>
      </div>
      <div className="col-span-2 min-w-0 sm:col-span-1 sm:col-start-2">
        {r.status !== "failed" && <div className="mt-5"><StatusTrail status={r.status} progress={r.progress} /></div>}
        {r.status === "sent" && (
          <p className="mt-4 text-sm text-dust">
            Emailed to {showUser ? `${r.username}'s` : "your"} Kindle{r.sent_at ? ` ${ago(r.sent_at)}` : ""}. Not there after 10 minutes?{" "}
            <Link to="/profile" className="text-brass hover:text-brass-hi">Check that Amazon accepts the library's emails</Link>.
          </p>
        )}
        {r.status === "searching" && (r.search_note || r.title_note) && (
          <div className="mt-4 space-y-1 rounded-lg bg-paper/5 px-3 py-2 text-sm text-dust ring-1 ring-paper/10">
            {r.search_note && <p>{r.search_note}{r.searched_at && !r.search_note.startsWith("The last search") && ` Last checked ${ago(r.searched_at)}; Readder searches again every day.`}</p>}
            {r.title_note && <p>{r.title_note}</p>}
          </div>
        )}
        {r.error && (r.status === "failed"
          ? <p className="mt-4 rounded-lg bg-rust/10 px-3 py-2 text-sm text-rust ring-1 ring-rust/25">{r.error}</p>
          : <p className="mt-4 rounded-lg bg-paper/5 px-3 py-2 text-sm text-dust ring-1 ring-paper/10">{r.error}</p>)}
        <div className="mt-4 flex flex-wrap gap-2">
          {(r.status === "failed" || r.status === "searching") && (
            <button className={btn} disabled={retry.isPending} onClick={() => retry.mutate()}><RotateCw size={14} />Search again</button>
          )}
          {r.status === "sent" && <button className={btn} disabled={retry.isPending} onClick={() => retry.mutate()}><Send size={14} />Send again</button>}
          <button className={btn} disabled={del.isPending} onClick={() => del.mutate()}><Trash2 size={14} />Remove</button>
        </div>
      </div>
    </li>
  );
}

const GROUPS = [
  { key: "active", label: "On the way", statuses: ["requested", "searching", "downloading"] },
  { key: "available", label: "Available", statuses: ["imported", "in_library"] },
  { key: "sent", label: "Sent to Kindle", statuses: ["sent"] },
  { key: "failed", label: "Need attention", statuses: ["failed"] },
] as const;
type Group = (typeof GROUPS)[number]["key"] | "all";
const SORTS = { newest: "Newest first", oldest: "Oldest first", updated: "Recently updated", title: "Title A–Z" } as const;

export default function Requests() {
  const me = useMe();
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [group, setGroup] = useState<Group>("all");
  const [q, setQ] = useState("");
  const [who, setWho] = useState("");
  const [sort, setSort] = useState<keyof typeof SORTS>("newest");
  const { data, isLoading } = useQuery({
    queryKey: ["requests", scope], queryFn: () => api<Req[]>(`/requests?scope=${scope}`), refetchInterval: 15_000,
  });
  const tab = (s: typeof scope) => `rounded-lg px-4 py-1.5 text-sm font-medium ${scope === s ? "bg-brass text-ink" : "text-dust hover:text-paper"}`;
  const everyone = scope === "all";

  // Search and person filters apply first, so the tile counts show what each status filter would leave.
  const needle = q.trim().toLowerCase();
  const base = (data ?? []).filter((r) =>
    (!needle || `${r.title} ${r.author}`.toLowerCase().includes(needle)) && (!everyone || !who || r.username === who));
  const inGroup = (r: Req, g: Group) => g === "all" || (GROUPS.find((x) => x.key === g)!.statuses as readonly string[]).includes(r.status);
  const shown = base.filter((r) => inGroup(r, group)).sort((a, b) =>
    sort === "title" ? a.title.localeCompare(b.title)
      : sort === "oldest" ? a.created_at.localeCompare(b.created_at)
      : sort === "updated" ? b.updated_at.localeCompare(a.updated_at)
      : b.created_at.localeCompare(a.created_at));
  const people = [...new Set((data ?? []).map((r) => r.username))].sort();
  const filtered = group !== "all" || !!needle || (everyone && !!who);
  const clear = () => { setGroup("all"); setQ(""); setWho(""); };
  const field = "rounded-xl bg-moss/60 px-3 py-2 text-sm text-paper ring-1 ring-paper/10 focus:ring-brass/50 focus:outline-none";

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-serif text-4xl font-semibold tracking-tight">Requests</h1>
          <p className="mt-2 text-dust">Follow each book from request to your Kindle.</p>
        </div>
        {me?.is_admin && (
          <div className="flex rounded-xl bg-moss/60 p-1 ring-1 ring-paper/10">
            <button className={tab("mine")} onClick={() => { setScope("mine"); setWho(""); }}>Mine</button>
            <button className={tab("all")} onClick={() => setScope("all")}>Everyone</button>
          </div>
        )}
      </div>
      {isLoading ? (
        <div className="mt-8 space-y-4">{[0, 1, 2].map((i) => <div key={i} className="h-36 animate-pulse rounded-2xl bg-shelf/70" />)}</div>
      ) : data?.length ? (
        <>
          <div className="mt-8 flex flex-wrap gap-3">
            {GROUPS.map((g) => {
              const on = group === g.key;
              return (
                <button key={g.key} onClick={() => setGroup(on ? "all" : g.key)} aria-pressed={on}
                  className={`min-w-36 flex-1 rounded-2xl px-5 py-4 text-left ring-1 transition sm:flex-none ${on ? "bg-moss ring-brass/60" : "bg-shelf/80 ring-paper/5 hover:ring-paper/20"}`}>
                  <p className="font-serif text-3xl font-semibold">{base.filter((r) => inGroup(r, g.key)).length}</p>
                  <p className={`text-sm ${on ? "text-brass" : "text-dust"}`}>{g.label}</p>
                </button>
              );
            })}
          </div>

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <label className="relative min-w-0 flex-1 basis-56">
              <Search size={16} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-dust" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title or author"
                className={`${field} w-full pl-9`} aria-label="Search requests" />
            </label>
            {everyone && people.length > 1 && (
              <select value={who} onChange={(e) => setWho(e.target.value)} className={field} aria-label="Requested by">
                <option value="">Everyone</option>
                {people.map((u) => <option key={u} value={u}>{u}</option>)}
              </select>
            )}
            <select value={sort} onChange={(e) => setSort(e.target.value as keyof typeof SORTS)} className={field} aria-label="Sort">
              {Object.entries(SORTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            {filtered && (
              <button onClick={clear} className="inline-flex items-center gap-1 text-sm text-dust hover:text-paper"><X size={14} />Clear filters</button>
            )}
          </div>
          {filtered && <p className="mt-3 text-sm text-dust">Showing {shown.length} of {data.length}</p>}

          {shown.length ? (
            <ul className="mt-4 grid gap-4 xl:grid-cols-2">{shown.map((r) => <RequestRow key={r.id} r={r} showUser={everyone} />)}</ul>
          ) : (
            <div className="mt-6 rounded-2xl border border-dashed border-paper/15 p-8 text-center">
              <p className="font-serif text-xl">No requests match</p>
              <button onClick={clear} className="mt-3 text-sm text-brass hover:text-brass-hi">Clear filters</button>
            </div>
          )}
        </>
      ) : (
        <div className="mt-10 rounded-2xl border border-dashed border-paper/15 p-10 text-center">
          <p className="font-serif text-2xl">Nothing requested yet</p>
          <p className="mt-2 text-dust">Find a book and it will show up here while it's on its way.</p>
          <Link to="/" className="mt-6 inline-block rounded-xl bg-brass px-5 py-2.5 font-semibold text-ink hover:bg-brass-hi">Find a book</Link>
        </div>
      )}
    </div>
  );
}
