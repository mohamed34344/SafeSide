"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

const MAIN = [
  ["/home", "الرئيسية"],
  ["/assessment", "تقييم حالتي"],
  ["/awareness", "التوعية والوقاية"],
  ["/library", "أنواع السرطان"],
  ["/references", "المراجع الطبية"],
  ["/privacy", "سياسة الخصوصية"],
  ["/contact", "تواصل معنا"],
];
const EXTRA = [
  ["/", "عن المشروع"],
  ["/egypt", "أماكن الرعاية في مصر"],
  ["/assistant", "المساعد الذكي"],
  ["/account", "حسابي وسجلي"],
];

export default function Header() {
  const [open, setOpen] = useState(false);
  const [role, setRole] = useState<string | null>(null);
  const [demo, setDemo] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.get("/api/auth/me").then((r) => setRole(r.user?.role ?? null)).catch(() => {});
    api.get("/api/health").then((r) => setDemo(!!r.demo_mode)).catch(() => {});
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, []);

  return (
    <>
      {demo && (
        <div className="demo-banner" role="status">
          وضع العرض التجريبي: بعض المعلومات الطبية لم يعتمدها المراجع الطبي للمنصة بعد، وتظهر عليها علامة توضح ذلك.
        </div>
      )}
      <header className="topbar">
        <a href="#main" className="skip">تخطَّ إلى المحتوى</a>
        <div className="container">
          <Link href="/home" className="logo" aria-label="SafeSide — الرئيسية">
            <svg viewBox="0 0 40 40" aria-hidden><circle cx="20" cy="20" r="18.5" fill="none" stroke="#c6a26a" strokeWidth="1" />
              <circle cx="20" cy="20" r="11" fill="none" stroke="#f5efe4" strokeWidth="1.4" /><circle cx="23.5" cy="17" r="4" fill="#e2725b" /></svg>
            <span>SafeSide<small>التقييم الصحي المبدئي والتوعية</small></span>
          </Link>
          <div className="kebab" ref={ref}>
            <button className="kebab-btn" aria-label="القائمة" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>⋮</button>
            {open && (
              <nav className="menu" role="menu" onClick={() => setOpen(false)}>
                {MAIN.map(([href, label]) => <Link key={href} href={href} role="menuitem">{label}</Link>)}
                <hr />
                {EXTRA.map(([href, label]) => <Link key={href} href={href} role="menuitem">{label}</Link>)}
                {(role === "doctor" || role === "admin") && <Link href="/doctor" role="menuitem">لوحة الطبيب</Link>}
                {role === "admin" && <Link href="/admin" role="menuitem">لوحة الإدارة</Link>}
              </nav>
            )}
          </div>
        </div>
      </header>
    </>
  );
}
