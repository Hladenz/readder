import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronLeft, ChevronRight, UserRound } from "lucide-react";
import { authorPath, comingOn, seriesLabel, type Author, type Book } from "../api";
import Cover from "./Cover";
import { StatusPill } from "./StatusTrail";

export function BookTile({ b, onOpen }: { b: Book; onOpen: (b: Book) => void }) {
  return (
    <button onClick={() => onOpen(b)} className="tile group snap-start text-left">
      <span className="ledge-seg" aria-hidden />
      <div className="relative z-[1] transition-transform duration-200 group-hover:-translate-y-1.5 group-focus-visible:-translate-y-1.5">
        <Cover src={b.cover_url} title={b.title} author={b.author} />
        <div className="absolute top-2 left-2">
          {b.request?.mine ? <StatusPill status={b.request.status} small />
            : b.has_file ? <span className="rounded-full bg-paper/90 px-2 py-0.5 text-[11px] font-semibold text-ink">Available</span>
            : comingOn(b) ? <span className="rounded-full bg-brass/90 px-2 py-0.5 text-[11px] font-semibold text-ink">Coming {comingOn(b)}</span> : null}
        </div>
      </div>
      <p className="mt-6 line-clamp-2 font-serif text-[15px] leading-snug font-medium">{b.title}</p>
      {b.series && <p className="mt-0.5 truncate text-[12px] font-medium text-brass/90">{seriesLabel(b)}</p>}
      <p className="mt-0.5 truncate text-[13px] text-dust">{b.author}{b.year ? `, ${b.year}` : ""}</p>
    </button>
  );
}

export function Section({ title, hint, action, children }: { title: string; hint?: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="mt-12 first:mt-0">
      <div className="mb-5 flex items-end justify-between gap-4">
        <div>
          <h2 className="font-serif text-2xl font-medium">{title}</h2>
          {hint && <p className="mt-1 text-sm text-dust">{hint}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

/** One horizontal shelf that scrolls. */
export function BookRow({ books, onOpen }: { books: Book[]; onOpen: (b: Book) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const page = (dir: number) => ref.current?.scrollBy({ left: dir * ref.current.clientWidth * 0.85, behavior: "smooth" });
  const arrow = "absolute top-[30%] z-10 hidden size-10 place-items-center rounded-full bg-ink/85 text-paper ring-1 ring-paper/15 backdrop-blur hover:bg-moss sm:grid";
  return (
    <div className="group/row relative">
      <div ref={ref} className="scroll-row -mx-5 overflow-x-auto px-5 pb-2 sm:-mx-8 sm:px-8 lg:-mx-12 lg:px-12">
        <div className="tile-row w-max">{books.map((b) => <BookTile key={b.foreign_book_id} b={b} onOpen={onOpen} />)}</div>
      </div>
      {books.length > 5 && <>
        <button onClick={() => page(-1)} className={`${arrow} -left-3 opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100`} aria-label="Scroll left"><ChevronLeft size={20} /></button>
        <button onClick={() => page(1)} className={`${arrow} -right-3 opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100`} aria-label="Scroll right"><ChevronRight size={20} /></button>
      </>}
    </div>
  );
}

/** Wrapping shelves for search results and author pages. */
export function BookGrid({ books, onOpen }: { books: Book[]; onOpen: (b: Book) => void }) {
  return <div className="tile-row flex-wrap gap-y-10 px-3">{books.map((b) => <BookTile key={b.foreign_book_id} b={b} onOpen={onOpen} />)}</div>;
}

export function AuthorPhoto({ src, size }: { src: string; size: number }) {
  const [broken, setBroken] = useState(!src);
  return broken ? <UserRound className="text-dust" size={size} />
    : <img src={src} alt="" loading="lazy" className="size-full object-cover" onError={() => setBroken(true)}
        onLoad={(e) => e.currentTarget.naturalWidth < 10 && setBroken(true)} />;
}

export function AuthorChip({ a }: { a: Author }) {
  return (
    <Link to={authorPath(a)} className="group flex w-28 shrink-0 snap-start flex-col items-center text-center sm:w-32">
      <span className="grid size-24 place-items-center overflow-hidden rounded-full bg-moss ring-2 ring-paper/10 transition group-hover:ring-brass sm:size-28">
        <AuthorPhoto src={a.image_url} size={36} />
      </span>
      <span className="mt-3 line-clamp-2 text-sm font-medium leading-tight">{a.name}</span>
      {a.book_count > 0 && <span className="mt-0.5 text-xs text-dust">{a.available_count} of {a.book_count} books</span>}
    </Link>
  );
}

export function AuthorRow({ authors }: { authors: Author[] }) {
  return (
    <div className="scroll-row -mx-5 flex gap-4 overflow-x-auto px-5 pb-2 sm:-mx-8 sm:px-8 lg:-mx-12 lg:px-12">
      {authors.map((a) => <AuthorChip key={a.foreign_author_id} a={a} />)}
    </div>
  );
}

export function RowSkeleton() {
  return (
    <div className="tile-row overflow-hidden">
      {Array.from({ length: 8 }).map((_, i) => (
        <div key={i} className="tile"><span className="ledge-seg" /><div className="relative z-[1] aspect-[2/3] animate-pulse rounded bg-moss/70" /></div>
      ))}
    </div>
  );
}
