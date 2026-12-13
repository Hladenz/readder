import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Loader2, Search, X } from "lucide-react";
import { api, type Book, type Req } from "../api";
import { useMe } from "../auth";
import Cover from "../components/Cover";
import BookSheet from "../components/BookSheet";
import { StatusPill } from "../components/StatusTrail";

function useDebounced(v: string, ms = 350) {
  const [d, setD] = useState(v);
  useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return d;
}

/** Books standing on a brass ledge. The ledges of neighbours join into one shelf. */
function Shelf({ books, onOpen }: { books: Book[]; onOpen: (b: Book) => void }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(118px,1fr))] gap-x-5 gap-y-9 sm:grid-cols-[repeat(auto-fill,minmax(150px,1fr))]">
      {books.map((b) => (
        <button key={b.foreign_book_id} onClick={() => onOpen(b)} className="group text-left">
          <div className="ledge px-1.5">
            <div className="transition-transform duration-200 group-hover:-translate-y-1.5 group-focus-visible:-translate-y-1.5">
              <Cover src={b.cover_url} title={b.title} author={b.author} />
            </div>
            {b.request && <div className="absolute top-2 left-3"><StatusPill status={b.request.status} /></div>}
          </div>
          <p className="mt-3 line-clamp-2 font-serif text-[15px] leading-snug font-medium">{b.title}</p>
          <p className="mt-0.5 truncate text-[13px] text-dust">{b.author}{b.year ? `, ${b.year}` : ""}</p>
        </button>
      ))}
    </div>
  );
}

function OnTheWay({ reqs }: { reqs: Req[] }) {
  return (
    <div className="scroll-row -mx-5 flex gap-4 overflow-x-auto px-5 pb-2 sm:-mx-8 sm:px-8 lg:mx-0 lg:px-0">
      {reqs.map((r) => (
        <a key={r.id} href="/requests" className="flex w-72 shrink-0 snap-start items-center gap-4 rounded-2xl bg-moss/50 p-3 ring-1 ring-paper/5 hover:bg-moss">
          <Cover src={r.cover_url} title={r.title} author={r.author} className="w-12 shrink-0" />
          <div className="min-w-0">
            <p className="truncate font-serif font-medium">{r.title}</p>
            <p className="mb-2 truncate text-xs text-dust">{r.author}</p>
            <StatusPill status={r.status} />
          </div>
        </a>
      ))}
    </div>
  );
}

export default function Discover() {
  const me = useMe();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Book | null>(null);
  const term = useDebounced(q.trim());

  const search = useQuery({ queryKey: ["search", term], queryFn: () => api<Book[]>(`/books/search?q=${encodeURIComponent(term)}`), enabled: term.length >= 2 });
  const shelf = useQuery({ queryKey: ["shelf"], queryFn: () => api<Book[]>("/books/library"), enabled: !term });
  const reqs = useQuery({ queryKey: ["requests", "mine"], queryFn: () => api<Req[]>("/requests"), refetchInterval: 20_000 });
  const active = (reqs.data ?? []).filter((r) => !["sent", "failed"].includes(r.status));
  const hour = new Date().getHours();
  const greeting = hour < 5 ? "Up late" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <div className="mx-auto max-w-7xl">
      <h1 className="font-serif text-4xl font-semibold tracking-tight sm:text-5xl">{greeting}, {me?.username}.</h1>
      <p className="mt-2 text-dust">What do you want to read next?</p>

      <div className="relative mt-7 max-w-2xl">
        <Search className="pointer-events-none absolute top-1/2 left-4 -translate-y-1/2 text-dust" size={20} />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by title, author or ISBN"
          className="w-full rounded-2xl bg-moss/60 py-4 pr-12 pl-12 text-lg text-paper ring-1 ring-paper/10 placeholder:text-dust/60 focus:bg-moss focus:ring-2 focus:ring-brass focus:outline-none"
          aria-label="Search books" enterKeyHint="search" />
        {search.isFetching ? <Loader2 className="absolute top-1/2 right-4 -translate-y-1/2 animate-spin text-brass" size={20} />
          : q && <button onClick={() => setQ("")} className="absolute top-1/2 right-4 -translate-y-1/2 text-dust hover:text-paper" aria-label="Clear search"><X size={20} /></button>}
      </div>

      {term.length >= 2 ? (
        <section className="mt-10">
          {search.error ? <p className="text-rust">{(search.error as Error).message}</p>
            : search.data && search.data.length === 0 ? <p className="text-dust">No books match “{term}”. Try the author's surname or fewer words.</p>
            : search.data && <>
                <h2 className="mb-6 text-sm text-dust">{search.data.length} results for “{term}”</h2>
                <Shelf books={search.data} onOpen={setOpen} />
              </>}
        </section>
      ) : (
        <>
          {active.length > 0 && (
            <section className="mt-12">
              <h2 className="mb-4 font-serif text-2xl font-medium">On the way to you</h2>
              <OnTheWay reqs={active} />
            </section>
          )}
          <section className="mt-12">
            <h2 className="mb-6 font-serif text-2xl font-medium">Recently added to the library</h2>
            {shelf.isLoading ? <ShelfSkeleton />
              : shelf.error ? <p className="text-dust">The library shelf couldn't load: {(shelf.error as Error).message}</p>
              : shelf.data?.length ? <Shelf books={shelf.data} onOpen={setOpen} />
              : <p className="text-dust">The shelf is empty. Search above to request the first book.</p>}
          </section>
        </>
      )}
      {open && <BookSheet book={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function ShelfSkeleton() {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(118px,1fr))] gap-x-5 sm:grid-cols-[repeat(auto-fill,minmax(150px,1fr))]">
      {Array.from({ length: 6 }).map((_, i) => <div key={i} className="ledge px-1.5"><div className="aspect-[2/3] animate-pulse rounded bg-moss/60" /></div>)}
    </div>
  );
}
