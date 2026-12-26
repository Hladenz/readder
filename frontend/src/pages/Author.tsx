import { useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BellRing, BookCopy, Check, Loader2 } from "lucide-react";
import { api, requestBody, type Author as A, type Book } from "../api";
import { useMe } from "../auth";
import BookSheet from "../components/BookSheet";
import { AuthorPhoto, BookGrid, RowSkeleton } from "../components/Shelf";

type Filter = "all" | "available" | "missing";

export default function Author() {
  const { id, foreignId } = useParams();
  const [params] = useSearchParams();
  const me = useMe();
  const qc = useQueryClient();
  const [open, setOpen] = useState<Book | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [bio, setBio] = useState(false);

  const path = id ? `/authors/${id}` : `/authors/lookup/${foreignId}?name=${encodeURIComponent(params.get("name") ?? "")}`;
  const q = useQuery({ queryKey: ["author", path], queryFn: () => api<{ author: A; books: Book[] }>(path) });

  const follow = useMutation({
    mutationFn: (on: boolean) => api<A>(`/authors/${id}/follow?follow=${on}`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["author", path] }),
  });
  const [showExtras, setShowExtras] = useState(false);
  // Samplers, box sets, special editions and companions aren't books to go and find: hidden unless asked for
  // (or already in the library), and never part of "Request all missing".
  const all = q.data?.books ?? [];
  const extras = all.filter((b) => b.extra && !b.has_file && !b.request?.mine);
  const books = showExtras ? all : all.filter((b) => !extras.includes(b));
  const missing = useMemo(() => (q.data?.books ?? []).filter((b) => !b.has_file && !b.request && !b.extra), [q.data]);
  const requestAll = useMutation({
    mutationFn: () => api<{ requested: number; skipped: number; errors: string[] }>("/requests/bulk", { method: "POST", json: { books: missing.slice(0, 30).map((b) => requestBody(b)) } }),
    onSuccess: () => { for (const k of ["author", "requests", "discover"]) qc.invalidateQueries({ queryKey: [k] }); },
  });

  if (q.isLoading) return <RowSkeleton />;
  if (q.error) return <p className="text-rust">{(q.error as Error).message}</p>;
  const { author: a } = q.data!;
  const shown = books.filter((b) => filter === "all" || (filter === "available" ? b.has_file : !b.has_file));
  const available = books.filter((b) => b.has_file).length;
  const bioText = a.overview.replace(/<[^>]+>/g, " ").trim();
  const chip = (f: Filter, label: string, n: number) => (
    <button onClick={() => setFilter(f)} className={`rounded-lg px-4 py-1.5 text-sm font-medium ${filter === f ? "bg-brass text-ink" : "text-dust hover:text-paper"}`}>
      {label} <span className="opacity-70">{n}</span>
    </button>
  );

  const backdrop = books.find((b) => b.cover_url)?.cover_url;
  return (
    <div className="relative">
      {backdrop && (
        <div className="pointer-events-none absolute -inset-x-12 -top-10 h-96 overflow-hidden" aria-hidden>
          <img src={backdrop} alt="" className="size-full scale-110 object-cover opacity-30 blur-3xl" />
          <div className="absolute inset-0 bg-gradient-to-b from-transparent via-ink/60 to-ink" />
        </div>
      )}
      <div className="relative">
      <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-dust hover:text-paper"><ArrowLeft size={16} /> Discover</Link>

      <header className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-8 md:grid-cols-[auto_minmax(0,1fr)] md:items-start">
        <div className="grid size-40 place-items-center overflow-hidden rounded-full bg-moss ring-4 ring-brass/40 md:size-48">
          <AuthorPhoto src={a.image_url} size={56} />
        </div>
        <div className="min-w-0 max-w-3xl">
          <h1 className="font-serif text-4xl font-semibold tracking-tight sm:text-5xl">{a.name}</h1>
          <p className="mt-2 text-dust">
            {a.id ? `${available} of ${books.length} books in the library` : "Not in the library yet"}
            {a.genres.length > 0 && <>, writes {a.genres.slice(0, 3).join(", ").toLowerCase()}</>}
          </p>
          {bioText && (
            <div className="mt-4">
              <p className={`max-w-prose font-serif leading-relaxed break-words text-paper/85 ${bio ? "" : "line-clamp-3"}`}>{bioText}</p>
              {bioText.length > 260 && <button onClick={() => setBio(!bio)} className="mt-1 text-sm text-brass hover:text-brass-hi">{bio ? "Show less" : "Read more"}</button>}
            </div>
          )}

          <div className="mt-6 flex flex-wrap gap-3">
            {missing.length > 0 && (
              <button disabled={requestAll.isPending || requestAll.isSuccess} onClick={() => requestAll.mutate()}
                className="inline-flex items-center gap-2 rounded-xl bg-brass px-5 py-3 font-semibold text-ink hover:bg-brass-hi disabled:opacity-60">
                {requestAll.isPending ? <Loader2 size={18} className="animate-spin" /> : requestAll.isSuccess ? <Check size={18} /> : <BookCopy size={18} />}
                {requestAll.isSuccess ? `Requested ${requestAll.data.requested} books` : `Request all ${Math.min(missing.length, 30)} missing`}
              </button>
            )}
            {me?.is_admin && a.id && (
              <button disabled={follow.isPending} onClick={() => follow.mutate(!a.follows_new)}
                className={`inline-flex items-center gap-2 rounded-xl px-5 py-3 font-medium ring-1 disabled:opacity-60 ${a.follows_new ? "bg-moss text-paper ring-brass/50" : "text-paper ring-paper/20 hover:bg-paper/10"}`}>
                {follow.isPending ? <Loader2 size={18} className="animate-spin" /> : a.follows_new ? <Check size={18} className="text-brass" /> : <BellRing size={18} />}
                {a.follows_new ? "Following new releases" : "Follow new releases"}
              </button>
            )}
          </div>
          {requestAll.data?.errors.length ? <p className="mt-3 text-sm text-rust">{requestAll.data.errors.length} couldn't be requested: {requestAll.data.errors[0]}</p> : null}
          {follow.error && <p className="mt-3 text-sm text-rust">{(follow.error as Error).message}</p>}
        </div>
      </header>

      <section className="mt-12">
        <div className="mb-8 flex rounded-xl bg-moss/60 p-1 ring-1 ring-paper/10 w-fit">
          {chip("all", "All books", books.length)}
          {chip("available", "Available", available)}
          {chip("missing", "Not yet", books.length - available)}
        </div>
        {extras.length > 0 && (
          <label className="-mt-4 mb-6 flex w-fit cursor-pointer items-center gap-2 text-sm text-dust">
            <input type="checkbox" checked={showExtras} onChange={(e) => setShowExtras(e.target.checked)} className="size-4 accent-[#c9a35c]" />
            Show {extras.length} sampler{extras.length === 1 ? "" : "s"}, box set{extras.length === 1 ? "" : "s"} and special edition{extras.length === 1 ? "" : "s"}
          </label>
        )}
        {shown.length ? <BookGrid books={shown} onOpen={setOpen} /> : <p className="text-dust">No books here.</p>}
      </section>
      </div>
      {open && <BookSheet book={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
