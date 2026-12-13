import type { Status } from "../api";

const STEPS = [
  { key: "requested", label: "Requested" },
  { key: "searching", label: "Searching" },
  { key: "downloading", label: "Downloading" },
  { key: "available", label: "Available" },
  { key: "sent", label: "Sent to Kindle" },
] as const;

const rank: Record<Status, number> = { requested: 0, searching: 1, downloading: 2, imported: 3, in_library: 3, sent: 4, failed: -1 };

export const statusLabel: Record<Status, string> = {
  requested: "Requested", searching: "Searching", downloading: "Downloading", imported: "Available",
  in_library: "Available", sent: "Sent to Kindle", failed: "Failed",
};

export function StatusPill({ status, small }: { status: Status; small?: boolean }) {
  const avail = status === "imported" || status === "in_library";
  const tone = status === "sent" ? "bg-brass text-ink" : status === "failed" ? "bg-rust/20 text-rust ring-1 ring-rust/40"
    : avail ? "bg-paper/90 text-ink" : "bg-ink/80 text-paper ring-1 ring-paper/15 backdrop-blur";
  return <span className={`inline-flex items-center gap-1.5 rounded-full font-semibold ${small ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-0.5 text-xs"} ${tone}`}>
    {status !== "sent" && status !== "failed" && !avail && <span className="size-1.5 rounded-full bg-brass-hi animate-pulse" />}
    {statusLabel[status]}
  </span>;
}

/** The pipeline a request travels through, drawn as a bookmark ribbon. */
export default function StatusTrail({ status, progress }: { status: Status; progress: number }) {
  const at = rank[status];
  return (
    <ol className="flex items-start" aria-label={`Status: ${statusLabel[status]}`}>
      {STEPS.map((s, i) => {
        const done = at > i || status === "sent";
        const current = at === i && status !== "sent";
        return (
          <li key={s.key} className="relative flex min-w-0 flex-1 flex-col items-center text-center">
            {i > 0 && (
              <span className="absolute top-[9px] right-1/2 h-[3px] w-full -translate-y-1/2 rounded-full bg-paper/10" aria-hidden>
                <span className="block h-full rounded-full bg-brass transition-[width] duration-700"
                  style={{ width: at >= i ? "100%" : at === i - 1 && STEPS[i - 1].key === "downloading" ? `${progress * 100}%` : "0%" }} />
              </span>
            )}
            <span className={`relative z-10 grid size-[18px] place-items-center rounded-full border-2 ${
              done ? "border-brass bg-brass" : current ? "border-brass bg-ink" : "border-paper/20 bg-ink"}`}>
              {current && <span className="size-1.5 rounded-full bg-brass-hi animate-pulse" />}
            </span>
            <span className={`mt-2 text-[11px] leading-tight ${current ? "" : "hidden sm:block"} ${done || current ? "text-paper" : "text-dust/60"}`}>
              {s.label}{current && s.key === "downloading" && progress > 0 ? ` ${Math.round(progress * 100)}%` : ""}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
