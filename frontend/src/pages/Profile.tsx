import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, ExternalLink, KeyRound, Loader2, LogOut, Send } from "lucide-react";
import { api, type Profile as P, type User } from "../api";

function Card({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-3xl bg-shelf/80 p-6 ring-1 ring-paper/5 sm:p-7">
      <h2 className="font-serif text-2xl font-medium">{title}</h2>
      {hint && <p className="mt-1 text-sm text-dust">{hint}</p>}
      <div className="mt-5">{children}</div>
    </section>
  );
}

const field = "w-full rounded-xl bg-ink/70 px-4 py-3 text-paper ring-1 ring-paper/10 placeholder:text-dust/50 focus:ring-2 focus:ring-brass focus:outline-none";
const primary = "inline-flex items-center justify-center gap-2 rounded-xl bg-brass px-5 py-3 font-semibold text-ink hover:bg-brass-hi disabled:opacity-50";

function CopyText({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button onClick={() => { navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); }}
      className="inline-flex max-w-full items-center gap-2 rounded-lg bg-ink/70 px-3 py-2 text-left font-mono text-sm break-all text-paper ring-1 ring-paper/10 hover:ring-brass">
      {text} {done ? <Check size={15} className="text-brass" /> : <Copy size={15} className="text-dust" />}
    </button>
  );
}

function KindleSetup({ p }: { p: P }) {
  const qc = useQueryClient();
  const [email, setEmail] = useState(p.kindle_email);
  useEffect(() => setEmail(p.kindle_email), [p.kindle_email]);
  const save = useMutation({
    mutationFn: (body: Partial<Pick<User, "kindle_email" | "auto_send">>) => api<User>("/auth/me", { method: "PATCH", json: body }),
    onSuccess: (u) => { qc.setQueryData(["me"], u); qc.invalidateQueries({ queryKey: ["profile"] }); },
  });
  const step = (n: number, done: boolean, title: string, body: React.ReactNode) => (
    <li className="grid grid-cols-[32px_minmax(0,1fr)] gap-4">
      <span className={`grid size-8 place-items-center rounded-full text-sm font-semibold ${done ? "bg-brass text-ink" : "bg-moss text-paper ring-1 ring-paper/15"}`}>
        {done ? <Check size={16} /> : n}
      </span>
      <div className="pb-7">
        <p className="font-medium">{title}</p>
        <div className="mt-2 text-sm leading-relaxed break-words text-dust">{body}</div>
      </div>
    </li>
  );

  return (
    <Card title="Kindle delivery" hint="Three steps, once. After that, books you request arrive on your Kindle by themselves.">
      <ol>
        {step(1, !!p.kindle_email, "Find your Kindle's email address", <>
          On Amazon, open <a className="text-paper underline decoration-brass/50 underline-offset-4 hover:decoration-brass" href="https://www.amazon.com/myk" target="_blank" rel="noreferrer">
          Manage Your Content and Devices <ExternalLink size={12} className="inline" /></a>, then <span className="text-paper">Preferences</span> → <span className="text-paper">Personal Document Settings</span>.
          Each Kindle and Kindle app has an address ending in <span className="text-paper">@kindle.com</span>.
        </>)}
        {step(2, !!p.sender_email && !!p.kindle_email, "Let the library email your Kindle", <>
          On the same page, under <span className="text-paper">Approved Personal Document E-mail List</span>, add:
          <div className="mt-2">{p.sender_email ? <CopyText text={p.sender_email} /> : <span className="text-paper">the address your library sends from (ask your admin)</span>}</div>
          Amazon ignores email from addresses that aren't on this list.
        </>)}
        {step(3, !!p.kindle_email, "Save your Kindle address here", (
          <form className="mt-1 flex flex-col gap-3 sm:flex-row" onSubmit={(e) => { e.preventDefault(); save.mutate({ kindle_email: email }); }}>
            <input className={field} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="yourname_123@kindle.com" aria-label="Kindle email" />
            <button className={primary} disabled={save.isPending || email.trim() === p.kindle_email}>
              {save.isPending ? <Loader2 size={18} className="animate-spin" /> : <Check size={18} />}Save
            </button>
          </form>
        ))}
      </ol>
      {save.error && <p className="-mt-3 mb-4 text-sm text-rust">{(save.error as Error).message}</p>}
      {save.isSuccess && !save.isPending && <p className="-mt-3 mb-4 text-sm text-brass">Saved to your CWA profile.</p>}

      <details className="mb-5 rounded-2xl bg-ink/40 p-4 text-sm ring-1 ring-paper/5">
        <summary className="cursor-pointer font-medium">A book was sent but isn't on my Kindle</summary>
        <ul className="mt-3 list-disc space-y-2 pl-5 text-dust">
          <li>Check step 2: Amazon silently drops email from senders that aren't on your approved list.</li>
          <li>Look for an email from Amazon asking you to verify a document. Amazon holds some documents until you click it.</li>
          <li>On Amazon's <a className="text-paper underline decoration-brass/50 underline-offset-4" href="https://www.amazon.com/hz/mycd/digital-console/contentlist/pdocs/dateDsc" target="_blank" rel="noreferrer">Docs list</a>, see if the book arrived. If it's there, connect your Kindle to Wi-Fi and sync.</li>
          <li>Still nothing? Ask your admin to check the email task in CWA. Amazon replies to the sending address when it can't convert a file.</li>
        </ul>
      </details>

      <label className="flex cursor-pointer items-center justify-between gap-4 rounded-2xl bg-ink/50 p-4 ring-1 ring-paper/5">
        <span>
          <span className="flex items-center gap-2 font-medium"><Send size={16} className="text-brass" /> Send new books automatically</span>
          <span className="mt-0.5 block text-sm text-dust">When a book you requested arrives, email it to your Kindle.</span>
        </span>
        <input type="checkbox" className="peer sr-only" checked={p.auto_send} onChange={(e) => save.mutate({ auto_send: e.target.checked })} />
        <span className="relative h-7 w-12 shrink-0 rounded-full bg-paper/15 transition peer-checked:bg-brass peer-focus-visible:ring-2 peer-focus-visible:ring-brass-hi after:absolute after:top-1 after:left-1 after:size-5 after:rounded-full after:bg-paper after:transition peer-checked:after:translate-x-5" />
      </label>
    </Card>
  );
}

function PasswordCard() {
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const change = useMutation({
    mutationFn: () => api<{ message: string }>("/auth/password", { method: "POST", json: { new_password: pw } }),
    onSuccess: () => { setPw(""); setAgain(""); },
  });
  const mismatch = again.length > 0 && pw !== again;
  return (
    <Card title="Password" hint="This is your CWA password, so it changes for CWA too.">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (!mismatch) change.mutate(); }}>
        <input className={field} type="password" autoComplete="new-password" placeholder="New password" value={pw} onChange={(e) => setPw(e.target.value)} minLength={8} required aria-label="New password" />
        <input className={field} type="password" autoComplete="new-password" placeholder="Type it again" value={again} onChange={(e) => setAgain(e.target.value)} required aria-label="Confirm new password" />
        {mismatch && <p className="text-sm text-rust">The two passwords don't match.</p>}
        {change.error && <p className="text-sm text-rust">{(change.error as Error).message}</p>}
        {change.isSuccess && <p className="text-sm text-brass">Password changed.</p>}
        <button className={primary} disabled={change.isPending || !pw || mismatch}>
          {change.isPending ? <Loader2 size={18} className="animate-spin" /> : <KeyRound size={18} />}Change password
        </button>
      </form>
    </Card>
  );
}

export default function Profile({ onLogout }: { onLogout: () => void }) {
  const { data: p, isLoading, error } = useQuery({ queryKey: ["profile"], queryFn: () => api<P>("/auth/profile") });
  if (isLoading) return <div className="h-64 animate-pulse rounded-3xl bg-shelf/70" />;
  if (error || !p) return <p className="text-rust">{(error as Error)?.message}</p>;
  const since = new Date(/(Z|[+-]\d\d:?\d\d)$/i.test(p.stats.member_since) ? p.stats.member_since : p.stats.member_since + "Z");

  return (
    <div>
      <header className="flex flex-wrap items-center gap-5">
        <span className="grid size-20 place-items-center rounded-full bg-brass font-serif text-4xl font-semibold text-ink">{p.username[0]?.toUpperCase()}</span>
        <div className="min-w-0 flex-1">
          <h1 className="font-serif text-4xl font-semibold tracking-tight">{p.username}</h1>
          <p className="mt-1 text-dust">
            {p.stats.requested} {p.stats.requested === 1 ? "book" : "books"} requested, {p.stats.sent} sent to Kindle. Reading here since {since.toLocaleDateString(undefined, { month: "long", year: "numeric" })}.
          </p>
        </div>
        <button onClick={onLogout} className="inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-medium text-dust ring-1 ring-paper/15 hover:bg-paper/10 hover:text-paper">
          <LogOut size={16} /> Sign out
        </button>
      </header>

      <div className="mt-10 grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] xl:items-start">
        <KindleSetup p={p} />
        <div className="space-y-6">
          <PasswordCard />
          <Card title="Your CWA account" hint="Readder signs you in with Calibre-Web-Automated. Reading in the browser and other settings live there.">
            <a href={p.cwa_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 rounded-xl px-5 py-3 font-medium ring-1 ring-paper/20 hover:bg-paper/10">
              Open CWA <ExternalLink size={16} />
            </a>
          </Card>
        </div>
      </div>
      <p className="mt-10 text-center text-xs text-dust/70">Readder v{__APP_VERSION__}</p>
    </div>
  );
}
