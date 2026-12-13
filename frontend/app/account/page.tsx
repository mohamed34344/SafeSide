"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, Loading } from "@/components/ui";

export default function Account() {
  const [me, setMe] = useState<any>(undefined);
  const [items, setItems] = useState<any[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const r = await api.get("/api/auth/me");
    setMe(r.user);
    if (r.user) setItems(await api.get("/api/account/assessments"));
  }
  useEffect(() => { load().catch(() => setMe(null)); }, []);

  if (me === undefined) return <Loading />;
  if (!me) return (
    <div className="narrow">
      <h1>تسجيل الدخول</h1>
      <form className="card" onSubmit={async (e) => {
        e.preventDefault(); setError(null);
        try { const u = await api.post("/api/auth/login", { email, password }); if (u.role === "doctor") location.href = "/doctor"; else if (u.role === "admin") location.href = "/admin"; else await load(); }
        catch (err: any) { setError(err.message); }
      }}>
        <label className="field"><span>البريد الإلكتروني</span><input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label className="field"><span>كلمة المرور</span><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        <ErrorBox error={error} />
        <button className="btn btn-primary btn-block">دخول</button>
        <p className="small muted center" style={{ marginTop: 10 }}>يُنشأ الحساب فقط عند اختيارك حفظ نتيجة تقييم.</p>
      </form>
    </div>
  );

  return (
    <div className="narrow stack">
      <div className="row"><h1 style={{ margin: 0 }}>حسابي وسجلي</h1><span className="spacer" />
        <button className="btn btn-ghost btn-sm" onClick={async () => { await api.post("/api/auth/logout"); location.href = "/"; }}>تسجيل الخروج</button></div>
      <p className="muted">{me.email}</p>
      {items.length === 0 && <div className="card muted">لا توجد تقييمات محفوظة. <Link href="/start">ابدأ تقييمًا جديدًا</Link></div>}
      {items.map((a) => (
        <div className="card" key={a.id}>
          <div className="row"><strong>{new Date(a.completed_at).toLocaleDateString("ar-EG", { dateStyle: "long" })}</strong>
            <span className="badge badge-info">{a.attention}</span><span className="spacer" />
            <Link className="btn btn-ghost btn-sm" href={`/assessment/${a.id}/result`}>عرض</Link></div>
          <p className="small" style={{ margin: "8px 0" }}>{a.headline}</p>
          <div className="row small">
            <label className="check" style={{ padding: 0 }}><input type="checkbox" checked={a.shared_with_doctors} onChange={async (e) => {
              await api.patch(`/api/account/assessments/${a.id}/share?share=${e.target.checked}`); await load();
            }} /><span>مشاركة مع أطباء المنصة</span></label>
            <span className="spacer" />
            <button className="btn btn-ghost btn-sm" onClick={async () => { if (confirm("حذف هذا التقييم نهائيًا؟")) { await api.del(`/api/account/assessments/${a.id}`); await load(); } }}>حذف</button>
          </div>
        </div>
      ))}
      <section className="card">
        <h2>بياناتك ملكك</h2>
        <div className="row">
          <a className="btn btn-ghost" href="/api/account/export" download="safeside-data.json">تنزيل نسخة من بياناتي</a>
          {me.role === "user" && <button className="btn btn-danger" onClick={async () => {
            if (confirm("سيُحذف حسابك وكل تقييماتك نهائيًا. هل أنت متأكد؟")) { await api.del("/api/account"); location.href = "/"; }
          }}>حذف حسابي وكل بياناتي</button>}
        </div>
      </section>
    </div>
  );
}
