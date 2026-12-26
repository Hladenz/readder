import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, CalendarClock, Check, Loader2, Send, Star, X } from "lucide-react";
import { Link } from "react-router-dom";
import { api, authorPath, comingOn, requestBody, seriesLabel, type Book, type Req } from "../api";
import { useMe } from "../auth";
import Cover from "./Cover";
import { askToNotify } from "../notify";
import { StatusPill } from "./StatusTrail";

export default function BookSheet({ book, onClose }: { book: Book; onClose: () => void }) {
  const me = useMe();
  const qc = useQueryClient();
  const [toKindle, setToKindle] = useState(true);
  const [done, setDone] = useState<Req | null>(null);
  const [forUser, setForUser] = useState<number | null>(null); // admins: who the request is for (null = me)
  const users = useQuery({
    queryKey: ["admin-users"], enabled: !!me?.is_admin,
    queryFn: () => api<{ id: number; username: string; kindle_email: string }[]>("/admin/users"),
  });
  const target = forUser != null ? users.data?.find((u) => u.id === forUser) : undefined;
  const kindle = target ? target.kindle_email : me?.kindle_email;
  const whose = target ? `${target.username}'s` : "my";

  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", k); document.body.style.overflow = ""; };
  }, [onClose]);

  const req = useMutation({
    mutationFn: () => api<Req>("/requests", { method: "POST", json: { ...requestBody(book, toKindle), for_user_id: forUser ?? undefined } }),
    onSuccess: (r) => {
      setDone(r);
      askToNotify();
      for (const k of ["requests", "search", "discover", "author"]) qc.invalidateQueries({ queryKey: [k] });
    },
  });

  const resend = useMutation({
    mutationFn: () => api(`/requests/${book.request!.id}/retry`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["requests"] }),
  });

  // Only the viewer's own request (or the chosen person's, once made) hides the request/send buttons.
  // Someone else asking for the same book shouldn't stop anyone getting their own copy.
  const existing = done ? { status: done.status } : !target && book.request?.mine ? book.request : null;
  const othersAsked = !done && !!book.request && !book.request.mine;
  const coming = book.has_file ? null : comingOn(book);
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
              {me?.is_admin && !done && (users.data?.length ?? 0) > 1 && (
                <label className="mb-3 flex items-center gap-2 text-sm text-dust">
                  Request for
                  <select value={forUser ?? ""} onChange={(e) => setForUser(e.target.value && +e.target.value !== me.id ? +e.target.value : null)}
                    className="min-w-0 flex-1 rounded-lg bg-moss px-2 py-1.5 text-paper ring-1 ring-paper/10">
                    <option value="">Me ({me.username})</option>
                    {users.data!.filter((u) => u.id !== me.id).map((u) => <option key={u.id} value={u.id}>{u.username}</option>)}
                  </select>
                </label>
              )}
              {coming && (
                <p className="mb-3 flex items-start gap-2 rounded-lg bg-brass/10 px-3 py-2 text-sm text-brass ring-1 ring-brass/25">
                  <CalendarClock size={16} className="mt-0.5 shrink-0" />
                  <span>Not released yet: out {coming}. You can request it now and it will be fetched{toKindle ? " and sent" : ""} once it comes out.</span>
                </p>
              )}
              {othersAsked && !book.has_file && <p className="mb-3 text-sm text-dust">Someone else has asked for this too. Request it and it will come to you as well.</p>}
              {existing ? (<>
                <div className="flex flex-wrap items-center gap-3">
                  <Check className="text-brass" size={20} />
                  <span className="font-medium">{done ? (book.has_file ? `On its way to ${target ? whose : "your"} Kindle.` : "Requested. You can follow it on the Requests page.")
                    : "You requested this"}</span>
                  <StatusPill status={existing.status} />
                  {!done && book.request?.mine && book.request.status === "sent" && (
                    <button disabled={resend.isPending || resend.isSuccess} onClick={() => resend.mutate()}
                      className="ml-auto inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm text-dust ring-1 ring-paper/10 hover:bg-moss hover:text-paper disabled:opacity-60">
                      {resend.isPending ? <Loader2 className="animate-spin" size={14} /> : <Send size={14} />}
                      {resend.isSuccess ? "Sending again" : "Send again"}
                    </button>
                  )}
                </div>
                {resend.error && <p className="mt-3 text-sm text-rust">{resend.error.message}</p>}
              </>) : book.has_file ? (
                <>
                  <p className="mb-3 flex items-center gap-2 text-sm text-dust"><BookOpen className="text-brass" size={16} /> Available in the library</p>
                  <button disabled={req.isPending || !kindle} onClick={() => req.mutate()}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-brass px-5 py-3.5 font-semibold text-ink hover:bg-brass-hi disabled:opacity-60">
                    {req.isPending ? <Loader2 className="animate-spin" size={18} /> : <Send size={18} />}
                    Send to {whose} Kindle
                  </button>
                  {!kindle && <p className="mt-3 text-sm text-dust">{target ? `${target.username} has no Kindle email in CWA yet.` : "Add a Kindle email in your CWA profile to send books."}</p>}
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
                    <span className="min-w-0">{kindle ? <>Send to <span className="break-all text-paper">{kindle}</span> when it arrives</>
                      : target ? `Send to ${whose} Kindle (they have no Kindle email in CWA yet)` : "Send to my Kindle (add a Kindle email in your CWA profile first)"}</span>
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
