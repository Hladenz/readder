import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Library, ListChecks, Settings2, UserRound } from "lucide-react";
import { api } from "./api";
import { useMeQuery } from "./auth";
import { useArrivalNotices } from "./notify";
import Login from "./pages/Login";
import Discover from "./pages/Discover";
import Requests from "./pages/Requests";
import Admin from "./pages/Admin";
import Author from "./pages/Author";
import Profile from "./pages/Profile";

function Logo() {
  return (
    <span className="flex items-center gap-2.5">
      <img src="/icon.svg" alt="" className="size-8" />
      <span className="font-serif text-2xl font-semibold tracking-tight">Readder</span>
    </span>
  );
}

function Notices() {
  useArrivalNotices();
  return null;
}

export default function App() {
  const { data: me, isLoading } = useMeQuery();
  const qc = useQueryClient();
  if (isLoading) return <div className="grid min-h-dvh place-items-center"><img src="/icon.svg" alt="Loading" className="size-12 animate-pulse" /></div>;
  if (!me) return <Login />;

  const nav = [
    { to: "/", label: "Discover", icon: Library },
    { to: "/requests", label: "Requests", icon: ListChecks },
    { to: "/profile", label: "Profile", icon: UserRound },
    ...(me.is_admin ? [{ to: "/admin", label: "Settings", icon: Settings2 }] : []),
  ];
  const logout = async () => { await api("/auth/logout", { method: "POST" }); qc.setQueryData(["me"], null); qc.clear(); };
  const link = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 rounded-xl px-3 py-2.5 text-[15px] font-medium ${isActive ? "bg-moss text-paper ring-1 ring-brass/30" : "text-dust hover:bg-moss/50 hover:text-paper"}`;

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]">
      <Notices />
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-paper/5 bg-ink/60 p-5 lg:flex">
        <Logo />
        <nav className="mt-10 flex flex-col gap-1">
          {nav.filter((n) => n.to !== "/profile").map((n) => <NavLink key={n.to} to={n.to} end={n.to === "/"} className={link}><n.icon size={18} />{n.label}</NavLink>)}
        </nav>
        <NavLink to="/profile" className="mt-auto flex items-center gap-3 rounded-xl bg-moss/40 p-3 hover:bg-moss">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-brass font-serif text-lg font-semibold text-ink">{me.username[0]?.toUpperCase()}</span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{me.username}</p>
            <p className="truncate text-xs text-dust">{me.kindle_email || "Set up Kindle delivery"}</p>
          </div>
        </NavLink>
        <p className="mt-3 px-1 text-xs text-dust/60">Readder v{__APP_VERSION__}</p>
      </aside>

      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-paper/5 bg-ink/80 px-5 pt-[max(env(safe-area-inset-top),12px)] pb-3 backdrop-blur-lg lg:hidden">
        <Logo />

      </header>

      <main className="min-w-0 overflow-x-clip px-5 pt-6 pb-32 sm:px-8 lg:px-12 lg:pt-10 lg:pb-16">
        <Routes>
          <Route path="/" element={<Discover />} />
          <Route path="/requests" element={<Requests />} />
          <Route path="/profile" element={<Profile onLogout={logout} />} />
          <Route path="/author/:id" element={<Author />} />
          <Route path="/author/new/:foreignId" element={<Author />} />
          {me.is_admin && <Route path="/admin" element={<Admin />} />}
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>

      <nav className="fixed inset-x-0 bottom-0 z-30 flex border-t border-paper/5 bg-ink/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-lg lg:hidden">
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end className={({ isActive }) => `flex flex-1 flex-col items-center gap-1 py-2.5 text-[11px] font-medium ${isActive ? "text-brass" : "text-dust"}`}>
            <n.icon size={21} />{n.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
