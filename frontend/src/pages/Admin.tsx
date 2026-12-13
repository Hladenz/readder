import { useQuery } from "@tanstack/react-query";
import { CircleCheck, CircleX } from "lucide-react";
import { api } from "../api";

type Status = {
  chaptarr: { url: string; ok?: boolean; error?: string; version?: string; root_folders?: string[];
    quality_profiles?: { id: number; name: string }[]; metadata_profiles?: { id: number; name: string }[] };
  cwa: { url: string; ok?: boolean; error?: string };
  settings: Record<string, string | number>;
};
type U = { id: number; username: string; is_admin: boolean; kindle_email: string; last_login: string; requests: number };

function Service({ name, ok, url, error, children }: { name: string; ok?: boolean; url: string; error?: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-2xl bg-shelf/80 p-5 ring-1 ring-paper/5">
      <div className="flex items-center gap-2.5">
        {ok ? <CircleCheck className="text-brass" size={20} /> : <CircleX className="text-rust" size={20} />}
        <h3 className="font-serif text-xl font-semibold">{name}</h3>
      </div>
      <p className="mt-1 truncate text-sm text-dust">{url}</p>
      {error && <p className="mt-3 text-sm text-rust">{error}</p>}
      {children}
    </div>
  );
}

const Row = ({ k, v }: { k: string; v: React.ReactNode }) => (
  <div className="flex justify-between gap-4 border-t border-paper/5 py-2 text-sm"><dt className="text-dust">{k}</dt><dd className="text-right">{v}</dd></div>
);

export default function Admin() {
  const st = useQuery({ queryKey: ["admin-status"], queryFn: () => api<Status>("/admin/status") });
  const users = useQuery({ queryKey: ["admin-users"], queryFn: () => api<U[]>("/admin/users") });
  const s = st.data;

  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="font-serif text-4xl font-semibold tracking-tight">Settings</h1>
      <p className="mt-2 text-dust">Connections are set with environment variables on the container.</p>

      <div className="mt-8 grid gap-4 md:grid-cols-2">
        {st.isLoading ? [0, 1].map((i) => <div key={i} className="h-48 animate-pulse rounded-2xl bg-shelf/70" />) : s && <>
          <Service name="Chaptarr" ok={s.chaptarr.ok} url={s.chaptarr.url} error={s.chaptarr.error}>
            {s.chaptarr.ok && <dl className="mt-4">
              <Row k="Version" v={s.chaptarr.version} />
              <Row k="Root folders" v={s.chaptarr.root_folders?.join(", ")} />
              <Row k="Quality profiles" v={s.chaptarr.quality_profiles?.map((p) => `${p.name} (${p.id})`).join(", ")} />
              <Row k="Metadata profiles" v={s.chaptarr.metadata_profiles?.map((p) => `${p.name} (${p.id})`).join(", ")} />
            </dl>}
          </Service>
          <Service name="Calibre-Web-Automated" ok={s.cwa.ok} url={s.cwa.url} error={s.cwa.error}>
            <dl className="mt-4">
              {Object.entries(s.settings).map(([k, v]) => <Row key={k} k={k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())} v={String(v)} />)}
            </dl>
          </Service>
        </>}
      </div>

      <h2 className="mt-12 font-serif text-2xl font-medium">Readers</h2>
      <div className="mt-4 overflow-x-auto rounded-2xl bg-shelf/80 ring-1 ring-paper/5">
        <table className="w-full text-left text-sm">
          <thead className="text-dust"><tr>{["Reader", "Kindle email", "Requests", "Last signed in"].map((h) => <th key={h} className="px-5 py-3 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {users.data?.map((u) => (
              <tr key={u.id} className="border-t border-paper/5">
                <td className="px-5 py-3 font-medium">{u.username}{u.is_admin && <span className="ml-2 rounded bg-brass/20 px-1.5 py-0.5 text-xs text-brass">admin</span>}</td>
                <td className="px-5 py-3 text-dust">{u.kindle_email || "Not set"}</td>
                <td className="px-5 py-3">{u.requests}</td>
                <td className="px-5 py-3 text-dust">{new Date(u.last_login + (u.last_login.endsWith("Z") ? "" : "Z")).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
