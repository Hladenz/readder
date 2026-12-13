import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, Search, Send, Star, X } from "lucide-react";
import { api, authorPath, type Author, type Book, type Discover as D, type Req, type SearchResult } from "../api";
import { useMe } from "../auth";
import Cover from "../components/Cover";
import BookSheet from "../components/BookSheet";
import { StatusPill } from "../components/StatusTrail";
import { AuthorPhoto, AuthorRow, BookGrid, BookRow, RowSkeleton, Section } from "../components/Shelf";

function Featured({ b, onOpen }: { b: Book; onOpen: (b: Book) => void }) {
  const blurb = b.overview.replace(/<[^>]+>/g, " ").trim();
  return (
    <section className="relative -mx-5 overflow-hidden sm:-mx-8 lg:-mx-12">
      <div className="absolute inset-0" aria-hidden>
        {b.cover_url && <img src={b.cover_url} alt="" className="size-full scale-110 object-cover opacity-35 blur-3xl" />}
        <div className="absolute inset-0 bg-gradient-to-r from-ink via-ink/70 to-ink/30" />
        <div className="absolute inset-0 bg-gradient-to-t from-ink via-transparent to-transparent" />
      </div>
      <div className="relative flex flex-col gap-7 px-5 py-10 sm:flex-row sm:items-end sm:gap-10 sm:px-8 lg:px-12 lg:py-14">
        <button onClick={() => onOpen(b)} className="tile tile-lg mx-auto shrink-0 sm:mx-0" aria-label={`Open ${b.title}`}>
          <span className="ledge-seg" aria-hidden />
          <Cover src={b.cover_url} title={b.title} author={b.author} />
        </button>
        <div className="max-w-2xl pb-4">
          <p className="text-sm font-medium text-brass">Recommended for you</p>
          <h2 className="mt-2 font-serif text-4xl leading-[1.05] font-semibold text-balance sm:text-5xl lg:text-6xl">{b.title}</h2>
          <p className="mt-3 text-lg text-dust">
            by <Link to={authorPath(b)} className="text-paper underline decoration-brass/50 underline-offset-4 hover:decoration-brass">{b.author}</Link>
            {b.year ? `, ${b.year}` : ""}
            {b.rating ? <span className="ml-3 inline-flex items-center gap-1 text-base"><Star size={15} className="fill-brass text-brass" />{b.rating.toFixed(1)}</span> : null}
          </p>
          {blurb && <p className="mt-4 line-clamp-3 max-w-xl font-serif text-[16px] leading-relaxed text-paper/80">{blurb}</p>}
          <div className="mt-6 flex flex-wrap gap-3">
            {b.request ? <StatusPill status={b.request.status} /> : (
              <button onClick={() => onOpen(b)} className="inline-flex items-center gap-2 rounded-xl bg-brass px-5 py-3 font-semibold text-ink hover:bg-brass-hi">
                <BookOpen size={18} /> Request book
              </button>
            )}
            <Link to={authorPath(b)} className="rounded-xl px-5 py-3 font-medium text-paper ring-1 ring-paper/20 hover:bg-paper/10">More by {b.author.split(" ").slice(-1)[0]}</Link>
          </div>
        </div>
      </div>
    </section>
  );
}

function OnTheWay({ reqs }: { reqs: Req[] }) {
  return (
    <div className="scroll-row -mx-5 flex gap-4 overflow-x-auto px-5 pb-2 sm:-mx-8 sm:px-8 lg:-mx-12 lg:px-12">
      {reqs.map((r) => (
        <Link key={r.id} to="/requests" className="flex w-80 shrink-0 snap-start items-center gap-4 rounded-2xl bg-moss/50 p-3 ring-1 ring-paper/5 hover:bg-moss">
          <Cover src={r.cover_url} title={r.title} author={r.author} className="w-14 shrink-0" />
          <div className="min-w-0 flex-1">
            <p className="truncate font-serif font-medium">{r.title}</p>
            <p className="mb-2 truncate text-xs text-dust">{r.author}</p>
            <div className="flex items-center gap-3">
              <StatusPill status={r.status} small />
              {r.status === "downloading" && (
                <span className="h-1 flex-1 overflow-hidden rounded-full bg-paper/10"><span className="block h-full bg-brass" style={{ width: `${r.progress * 100}%` }} /></span>
              )}
            </div>
          </div>
        </Link>
      ))}
    </div>
  );
}

function TopAuthor({ a, books, onOpen }: { a: Author; books: Book[]; onOpen: (b: Book) => void }) {
  const theirs = books.filter((b) => b.author === a.name).slice(0, 6);
  return (
    <div className="mb-12 grid gap-6 rounded-3xl bg-shelf/80 p-5 ring-1 ring-paper/5 sm:p-7 lg:grid-cols-[auto_1fr] lg:items-center">
      <Link to={authorPath(a)} className="group flex items-center gap-5">
        <span className="grid size-24 shrink-0 place-items-center overflow-hidden rounded-full bg-moss ring-2 ring-brass/40 group-hover:ring-brass sm:size-28">
          <AuthorPhoto src={a.image_url} size={40} />
        </span>
        <span>
          <span className="block text-sm text-dust">Author</span>
          <span className="block font-serif text-3xl font-semibold group-hover:text-brass-hi">{a.name}</span>
          <span className="mt-2 inline-block rounded-lg px-3 py-1.5 text-sm font-medium ring-1 ring-paper/20 group-hover:bg-paper/10">See all their books</span>
        </span>
      </Link>
      {theirs.length > 0 && (
        <div className="scroll-row flex gap-3 overflow-x-auto lg:justify-end">
          {theirs.map((b) => (
            <button key={b.foreign_book_id} onClick={() => onOpen(b)} className="w-20 shrink-0 transition-transform hover:-translate-y-1" aria-label={b.title}>
              <Cover src={b.cover_url} title={b.title} author={b.author} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function SearchResults({ term, onOpen }: { term: string; onOpen: (b: Book) => void }) {
  const q = useQuery({
    queryKey: ["search", term.toLowerCase()],
    queryFn: () => api<SearchResult>(`/books/search?q=${encodeURIComponent(term)}`),
    staleTime: 10 * 60_000, gcTime: 30 * 60_000, retry: false, // each search costs the metadata provider a call
  });
  if (q.isLoading) return <div className="mt-10"><RowSkeleton /></div>;
  if (q.error) return (
    <div className="mt-10 rounded-2xl bg-ink/50 p-6 ring-1 ring-paper/10">
      <p className="font-medium">{(q.error as Error).message}</p>
      <button onClick={() => q.refetch()} className="mt-4 rounded-xl px-4 py-2 text-sm font-medium ring-1 ring-paper/20 hover:bg-paper/10">Try again</button>
    </div>
  );
  const { books = [], authors = [], top_author, notice } = q.data ?? ({} as SearchResult);
  const others = authors.filter((a) => a.foreign_author_id !== top_author?.foreign_author_id);
  if (!books.length && !authors.length)
    return <p className="mt-10 text-dust">Nothing matches “{term}”. Check the spelling, or try just the title or the author's surname.</p>;
  return (
    <section className="mt-8">
      {notice && <p className="mb-6 rounded-xl bg-brass/10 px-4 py-3 text-sm text-paper/90 ring-1 ring-brass/25">{notice}</p>}
      {top_author && <TopAuthor a={top_author} books={books} onOpen={onOpen} />}
      {books.length > 0 && (
        <Section title="Books" hint={`${books.length} ${books.length === 1 ? "match" : "matches"}, best first`}>
          <BookGrid books={books} onOpen={onOpen} />
        </Section>
      )}
      {others.length > 0 && <Section title={top_author ? "Other authors" : "Authors"}><AuthorRow authors={others} /></Section>}
    </section>
  );
}

export default function Discover() {
  const me = useMe();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [open, setOpen] = useState<Book | null>(null);
  // Search only on Enter: every search costs a call against the metadata provider's rate limit.
  const [term, setTerm] = useState(q.trim());
  useEffect(() => { if (!q.trim()) setTerm(""); }, [q]);
  useEffect(() => { setParams(term ? { q: term } : {}, { replace: true }); }, [term, setParams]);

  const disc = useQuery({ queryKey: ["discover"], queryFn: () => api<D>("/discover"), enabled: term.length < 3 });
  const reqs = useQuery({ queryKey: ["requests", "mine"], queryFn: () => api<Req[]>("/requests"), refetchInterval: 20_000 });
  const active = (reqs.data ?? []).filter((r) => ["requested", "searching", "downloading"].includes(r.status));
  const hour = new Date().getHours();
  const greeting = hour < 5 ? "Up late" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const d = disc.data;

  return (
    <div>
      <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="font-serif text-3xl font-semibold tracking-tight sm:text-4xl">{greeting}, {me?.username}.</h1>
          {d && <p className="mt-1 text-dust">{d.stats.books.toLocaleString()} books from {d.stats.authors.toLocaleString()} authors on the shelves.</p>}
        </div>
        <form className="relative w-full lg:max-w-md" role="search" onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()); (document.activeElement as HTMLElement | null)?.blur(); }}>
          <Search className="pointer-events-none absolute top-1/2 left-4 -translate-y-1/2 text-dust" size={19} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search books and authors"
            className="w-full rounded-2xl bg-moss/60 py-3.5 pr-11 pl-11 text-paper ring-1 ring-paper/10 placeholder:text-dust/60 focus:bg-moss focus:ring-2 focus:ring-brass focus:outline-none"
            aria-label="Search books and authors" enterKeyHint="search" />
          {q && <button type="button" onClick={() => setQ("")} className="absolute top-1/2 right-4 -translate-y-1/2 text-dust hover:text-paper" aria-label="Clear search"><X size={18} /></button>}
          {q.trim().length >= 3 && q.trim() !== term && <p className="absolute top-full left-4 mt-1.5 text-xs text-dust">Press Enter to search</p>}
        </form>
      </div>

      {me && !me.kindle_email && (
        <Link to="/profile" className="mt-6 flex items-center gap-4 rounded-2xl bg-brass/10 p-4 ring-1 ring-brass/30 hover:bg-brass/15">
          <Send size={20} className="shrink-0 text-brass" />
          <span className="flex-1"><span className="font-medium">Get books on your Kindle automatically.</span>{" "}
            <span className="text-dust">It takes about two minutes to set up.</span></span>
          <span className="text-sm font-semibold text-brass">Set up</span>
        </Link>
      )}

      {term.length >= 3 ? <SearchResults term={term} onOpen={setOpen} /> : (
        <div className="mt-6">
          {disc.isLoading ? <div className="mt-10"><RowSkeleton /></div>
            : disc.error ? <p className="mt-10 rounded-xl bg-rust/10 p-4 text-rust ring-1 ring-rust/25">Couldn't reach Chaptarr: {(disc.error as Error).message}</p>
            : d && <>
              {d.featured && <Featured b={d.featured} onOpen={setOpen} />}
              <div className="mt-10">
                {active.length > 0 && <Section title="On the way to you"><OnTheWay reqs={active} /></Section>}
                {d.recommended.length > 0 && (
                  <Section title="Recommended for you" hint="More from authors you and the library already read">
                    <BookRow books={d.recommended.filter((b) => b.foreign_book_id !== d.featured?.foreign_book_id)} onOpen={setOpen} />
                  </Section>
                )}
                {d.authors.length > 0 && <Section title="Authors on the shelves"><AuthorRow authors={d.authors} /></Section>}
                <Section title="Recently added" hint="Ready to send to your Kindle">
                  {d.recent.length ? <BookRow books={d.recent} onOpen={setOpen} />
                    : <p className="text-dust">Nothing has arrived yet. Search above to request the first book.</p>}
                </Section>
              </div>
            </>}
        </div>
      )}
      {open && <BookSheet book={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
