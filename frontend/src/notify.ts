import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Req } from "./api";

/** Ask once, when the user first requests a book: that's when a "your book is here" notice makes sense. */
export function askToNotify() {
  if ("Notification" in window && Notification.permission === "default") Notification.requestPermission().catch(() => {});
}

function notify(title: string, body: string) {
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  const opts = { body, icon: "/icon-192.png", tag: title + body };
  // Android only shows notifications made through the service worker.
  navigator.serviceWorker?.getRegistration()
    .then((reg) => { if (reg) return reg.showNotification(title, opts); new Notification(title, opts); })
    .catch(() => { try { new Notification(title, opts); } catch { /* not supported here */ } });
}

/** While Readder is open, tell the user when one of their requests arrives or fails. */
export function useArrivalNotices() {
  const { data } = useQuery({ queryKey: ["requests", "mine"], queryFn: () => api<Req[]>("/requests"), refetchInterval: 60_000 });
  const seen = useRef<Map<number, string> | null>(null);
  useEffect(() => {
    if (!data) return;
    const prev = seen.current;
    seen.current = new Map(data.map((r) => [r.id, r.status]));
    if (!prev) return; // first load: nothing has changed yet
    for (const r of data) {
      const was = prev.get(r.id);
      if (!was || was === r.status) continue;
      if (r.status === "sent") notify("Sent to your Kindle", `${r.title} is on its way to your Kindle.`);
      else if (r.status === "imported" && !r.send_to_kindle) notify("Your book is ready", `${r.title} is in the library.`);
      else if (r.status === "failed") notify("Couldn't get a book", `${r.title}: ${r.error || "the request failed"}`);
    }
  }, [data]);
}
