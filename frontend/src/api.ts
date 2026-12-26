export type User = { id: number; username: string; is_admin: boolean; kindle_email: string; auto_send: boolean };
export type Status = "requested" | "searching" | "downloading" | "imported" | "in_library" | "sent" | "failed";
export type Book = {
  foreign_book_id: string; title: string; author: string; author_id: number | null; foreign_author_id: string;
  overview: string; cover_url: string; year: number | null; release_date?: string; extra?: boolean; rating: number | null; votes: number;
  pages: number | null; genres: string[]; has_file: boolean; series: string; series_number: number | null;
  request: { id: number; status: Status; mine: boolean } | null;
};
export type Author = {
  id: number | null; foreign_author_id: string; name: string; overview: string; image_url: string;
  book_count: number; available_count: number; monitored: boolean; follows_new: boolean; genres: string[]; rating: number | null;
};
export type SearchResult = { books: Book[]; authors: Author[]; top_author: Author | null; notice?: string };
export type Profile = User & { sender_email: string; cwa_url: string; stats: { requested: number; sent: number; member_since: string } };
export const seriesLabel = (b: Pick<Book, "series" | "series_number">) =>
  b.series ? (b.series_number != null ? `${b.series} #${b.series_number}` : b.series) : "";
export type Discover = { featured: Book | null; recommended: Book[]; recent: Book[]; authors: Author[]; stats: { books: number; authors: number } };

export const authorPath = (a: { id?: number | null; author_id?: number | null; foreign_author_id: string; name?: string; author?: string }) => {
  const id = a.id ?? a.author_id;
  return id ? `/author/${id}` : `/author/new/${a.foreign_author_id}?name=${encodeURIComponent(a.name ?? a.author ?? "")}`;
};
export const requestBody = (b: Book, send_to_kindle = true) => ({
  foreign_book_id: b.foreign_book_id, title: b.title, author: b.author, cover_url: b.cover_url,
  overview: b.overview, year: b.year, send_to_kindle,
});
/** The release date if it's still in the future, nicely formatted; otherwise null. */
export const comingOn = (b: Pick<Book, "release_date">) => {
  const d = b.release_date ? new Date(b.release_date + "T00:00:00") : null;
  if (!d || isNaN(+d) || d <= new Date()) return null;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
};
export type Req = {
  id: number; user_id: number; username: string; foreign_book_id: string; title: string; author: string;
  cover_url: string; overview: string; year: number | null; status: Status; progress: number; error: string;
  created_at: string; updated_at: string; sent_at: string | null; send_to_kindle: boolean;
  searched_at: string | null; search_note: string; title_note: string;
};

export class ApiError extends Error { constructor(public status: number, msg: string) { super(msg); } }

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const r = await fetch(`/api${path}`, {
    credentials: "same-origin", ...init,
    headers: init?.json !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: init?.json !== undefined ? JSON.stringify(init.json) : init?.body,
  });
  if (r.status === 204) return undefined as T;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(r.status, typeof data.detail === "string" ? data.detail : `Request failed (${r.status})`);
  return data as T;
}
