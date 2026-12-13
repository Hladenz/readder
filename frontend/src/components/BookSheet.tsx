import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Check, Loader2, Send, Star, X } from "lucide-react";
import { Link } from "react-router-dom";
import { api, authorPath, requestBody, seriesLabel, type Book, type Req } from "../api";
import { useMe } from "../auth";
import Cover from "./Cover";
import { askToNotify } from "../notify";
import { StatusPill } from "./StatusTrail";

export default function BookSheet({ book, onClose }: { book: Book; onClose: () => void }) {
  const me = useMe();
  const qc = useQueryClient();
  const [toKindle, setToKindle] = useState(true);
  const [done, setDone] = useState<Req | null>(null);

  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", k); document.body.style.overflow = ""; };
  }, [onClose]);

  const req = useMutation({
    mutationFn: () => api<Req>("/requests", { method: "POST", json: requestBody(book, toKindle) }),
    onSuccess: (r) => {
      setDone(r);
      askToNotify();
      for (const k of ["requests", "search", "discover", "author"]) qc.invalidateQueries({ queryKey: [k] });
    },
  });

  const existing = done ? { status: done.status } : book.request;
  const overview = book.overview.replace(/<[^>]+>/g, " ").trim();

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-6" role="dialog" aria-modal aria-label={book.title}>
      <button className="absolute inset-0 bg-ink/80 backdrop-blur-sm" onClick={onClose} aria-label="Close" />
      <div className="sheet-in relative max-h-[92dvh] w-full max-w-3xl overflow-y-auto rounded-t-3xl bg-shelf ring-1 ring-paper/10 sm:rounded-3xl">
        <div className="absolute inset-x-0 top-0 h-56 overflow-hidden opacity-40" aria-hidden>
          {book.cover_url && <img src={book.cover_url} alt="" className="size-full scale-125 object-cover blur-3xl" />}
          <div className="absolute inset-0 bg-gradient-to-b from-transparent to-shelf" />
        </div>
        <button onClick={onClose} className="absolute top-4 right-4 z-10 grid size-9 place-items-center rounded-full bg-ink/60 text-paper hover:bg-ink" aria-label="Close">
          <X size={18} />
        </button>

        <div className="relative grid gap-6 p-6 pt-10 sm:grid-cols-[200px_1fr] sm:gap-8 sm:p-8">
          <Cover src={book.cover_url} title={book.title} author={book.author} className="mx-auto w-40 sm:w-full" />
          <div className="min-w-0">
            {book.series && <p className="mb-2 text-sm font-medium text-brass">{seriesLabel(book)}</p>}
            {book.series && <p className="mb-2 text-sm font-medium text-brass">{seriesLabel(book)}</p>}
            <h2 className="font-serif text-3xl leading-[1.1] font-semibold text-balance sm:text-4xl">{book.title}</h2>
            <p className="mt-2 text-lg text-dust">by{" "}
              <Link to={authorPath(book)} onClick={onClose} className="text-paper underline decoration-brass/50 underline-offset-4 hover:decoration-brass">{book.author}</Link>
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-dust">
              {book.year && <span>{book.year}</span>}
              {book.pages ? <span>{book.pages} pages</span> : null}
              {book.rating ? <span className="inline-flex items-center gap-1"><Star size={14} className="fill-brass text-brass" />{book.rating.toFixed(1)}</span> : null}
            </div>
            {book.genres.length > 0 && (
              <div className="mt-4 flex flex-wrap gap-1.5">
                {book.genres.slice(0, 5).map((g) => <span key={g} className="rounded-full bg-moss px-2.5 py-1 text-xs text-dust">{g}</span>)}
              </div>
            )}

            <div className="mt-6 rounded-2xl bg-ink/50 p-4 ring-1 ring-paper/5">
              {existing ? (
                <div className="flex flex-wrap items-center gap-3">
                  <Check className="text-brass" size={20} />
                  <span className="font-medium">{done ? (book.has_file ? "On its way to your Kindle." : "Requested. You can follow it on the Requests page.")
                    : book.request?.mine ? "You requested this" : "Someone already requested this"}</span>
                  <StatusPill status={existing.status} />
                </div>
              ) : book.has_file ? (
                <>
                  <p className="mb-3 flex items-center gap-2 text-sm text-dust"><BookOpen className="text-brass" size={16} /> Available in the library</p>
                  <button disabled={req.isPending || !me?.kindle_email} onClick={() => req.mutate()}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-brass px-5 py-3.5 font-semibold text-ink hover:bg-brass-hi disabled:opacity-60">
                    {req.isPending ? <Loader2 className="animate-spin" size={18} /> : <Send size={18} />}
                    Send to my Kindle
                  </button>
                  {!me?.kindle_email && <p className="mt-3 text-sm text-dust">Add a Kindle email in your CWA profile to send books.</p>}
                  {req.error && <p className="mt-3 text-sm text-rust">{req.error.message}</p>}
                </>
              ) : (
                <>
                  <button disabled={req.isPending} onClick={() => req.mutate()}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-brass px-5 py-3.5 font-semibold text-ink shadow-[0_8px_24px_-8px_#c9a35c88] hover:bg-brass-hi disabled:opacity-60">
                    {req.isPending ? <Loader2 className="animate-spin" size={18} /> : <BookOpen size={18} />}
                    Request book
                  </button>
                  <label className="mt-3 flex cursor-pointer items-center gap-3 text-sm text-dust">
                    <input type="checkbox" checked={toKindle} onChange={(e) => setToKindle(e.target.checked)} className="size-4 shrink-0 accent-[#c9a35c]" />
                    <Send size={14} className="shrink-0" />
                    <span className="min-w-0">{me?.kindle_email ? <>Send to <span className="break-all text-paper">{me.kindle_email}</span> when it arrives</>
                      : "Send to my Kindle (add a Kindle email in your CWA profile first)"}</span>
                  </label>
                  {req.error && <p className="mt-3 text-sm text-rust">{req.error.message}</p>}
                </>
              )}
            </div>

            {overview && <p className="mt-6 max-w-prose font-serif text-[15.5px] leading-[1.7] text-paper/85">{overview}</p>}
          </div>
        </div>
      </div>
    </div>
  );
}
