"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, Loading, SourceLink } from "@/components/ui";

const TABS = [["stats", "الإحصائيات"], ["users", "المستخدمون"], ["doctors", "الأطباء"], ["types", "أنواع السرطان"], ["symptoms", "الأعراض"],
  ["sources", "الأبحاث والمراجع"], ["pending", "الأدلة المعلقة"], ["facilities", "أماكن الرعاية"], ["audit", "سجل التدقيق"], ["contact", "الرسائل"]];

export default function Admin() {
  const [tab, setTab] = useState("stats");
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => { api.get("/api/admin/stats").then(() => setOk(true)).catch(() => setOk(false)); }, []);
  if (ok === null) return <Loading />;
  if (!ok) return <div className="narrow"><ErrorBox error="هذه الصفحة للمديرين فقط." /><p><a href="/account">تسجيل الدخول</a></p></div>;
  return (
    <div className="container stack">
      <h1>لوحة الإدارة</h1>
      <div className="tabs" role="tablist">{TABS.map(([k, l]) => <button key={k} className="tab" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "stats" && <Stats />}
      {tab === "users" && <Users />}
      {tab === "doctors" && <Doctors />}
      {tab === "types" && <Types />}
      {tab === "symptoms" && <Symptoms />}
      {tab === "sources" && <Sources />}
      {tab === "pending" && <JsonTable url="/api/admin/pending" cols={[["kind", "النوع"], ["n", "عدد السجلات المعلقة"]]} note={<a href="/doctor">المراجعة تتم من لوحة الطبيب ←</a>} />}
      {tab === "facilities" && <Facilities />}
      {tab === "audit" && <JsonTable url="/api/admin/audit" cols={[["created_at", "الوقت"], ["actor_email", "المنفذ"], ["action", "الإجراء"], ["entity", "الكيان"], ["entity_id", "المعرف"]]} />}
      {tab === "contact" && <JsonTable url="/api/admin/contact" cols={[["created_at", "الوقت"], ["name", "الاسم"], ["email", "البريد"], ["message", "الرسالة"]]} />}
    </div>
  );
}

function JsonTable({ url, cols, note }: { url: string; cols: [string, string][]; note?: React.ReactNode }) {
  const [rows, setRows] = useState<any[] | null>(null);
  useEffect(() => { api.get(url).then((r) => setRows(Array.isArray(r) ? r : r.items)); }, [url]);
  if (!rows) return <Loading />;
  return (
    <div className="card table-wrap">{note}
      <table><thead><tr>{cols.map(([, l]) => <th key={l}>{l}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{cols.map(([k]) => <td key={k} className="small">{String(r[k] ?? "—")}</td>)}</tr>)}</tbody></table>
    </div>
  );
}

function Stats() {
  const [s, setS] = useState<any>(null);
  useEffect(() => { api.get("/api/admin/stats").then(setS); }, []);
  if (!s) return <Loading />;
  const T: Record<string, string> = { users: "المستخدمون", doctors: "الأطباء", saved_assessments: "تقييمات محفوظة", live_sessions: "جلسات مؤقتة نشطة",
    verified_evidence: "أدلة معتمدة", evidence_total: "إجمالي الأدلة" };
  return (
    <div className="stack">
      <div className="grid grid-3">{Object.entries(s.totals).map(([k, v]: any) => <div className="card" key={k}><div className="muted small">{T[k]}</div><h2 style={{ margin: 0 }}>{v}</h2></div>)}</div>
      <div className="grid grid-2">
        <div className="card"><h3>آخر 30 يومًا</h3><ul>{Object.entries(s.last_30_days).map(([k, v]: any) => <li key={k}>{k}: {v}</li>)}</ul></div>
        <div className="card"><h3>نتائج التقييم حسب المسار الداخلي</h3><ul>{Object.entries(s.results_by_path).map(([k, v]: any) => <li key={k}>{k}: {v}</li>)}</ul>
          <h3>سرعة المساعد الذكي</h3><ul>{s.assistant_latency.map((r: any) => <li key={r.mode}>{r.mode}: {Math.round(r.avg_ms)}ms ({r.n})</li>)}</ul></div>
      </div>
    </div>
  );
}

function Users() {
  const [rows, setRows] = useState<any[] | null>(null);
  const load = () => api.get("/api/admin/users").then(setRows);
  useEffect(() => { load(); }, []);
  if (!rows) return <Loading />;
  return (
    <div className="card table-wrap"><table>
      <thead><tr><th>البريد</th><th>الدور</th><th>تقييمات</th><th>الحالة</th><th></th></tr></thead>
      <tbody>{rows.map((u) => (
        <tr key={u.id}><td>{u.email}</td>
          <td><select value={u.role} aria-label="الدور" onChange={async (e) => { await api.patch(`/api/admin/users/${u.id}`, { role: e.target.value }); load(); }}>
            <option value="user">مستخدم</option><option value="doctor">طبيب</option><option value="admin">مدير</option></select></td>
          <td>{u.n_assessments}</td><td>{u.is_active ? "نشط" : "موقوف"}</td>
          <td><button className="btn btn-ghost btn-sm" onClick={async () => { await api.patch(`/api/admin/users/${u.id}`, { is_active: !u.is_active }); load(); }}>{u.is_active ? "إيقاف" : "تفعيل"}</button></td></tr>
      ))}</tbody></table></div>
  );
}

function Doctors() {
  const [f, setF] = useState({ email: "", password: "", display_name: "", medical_license: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  return (
    <form className="card" onSubmit={async (e) => {
      e.preventDefault(); setError(null); setMsg(null);
      try { await api.post("/api/admin/doctors", f); setMsg("تم إنشاء حساب الطبيب."); } catch (err: any) { setError(err.message); }
    }}>
      <h2>إضافة طبيب مراجع</h2>
      <div className="grid grid-2">
        <label className="field"><span>الاسم</span><input type="text" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></label>
        <label className="field"><span>رقم القيد بالنقابة / الترخيص</span><input type="text" value={f.medical_license} onChange={(e) => setF({ ...f, medical_license: e.target.value })} /></label>
        <label className="field"><span>البريد</span><input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
        <label className="field"><span>كلمة مرور مبدئية (12 حرفًا على الأقل)</span><input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></label>
      </div>
      <ErrorBox error={error} />{msg && <div className="callout callout-ok">{msg}</div>}
      <button className="btn btn-primary">إنشاء</button>
    </form>
  );
}

function Types() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [f, setF] = useState({ name_ar: "", name_en: "", slug: "" });
  const load = () => api.get("/api/admin/cancer-types").then(setRows);
  useEffect(() => { load(); }, []);
  if (!rows) return <Loading />;
  return (
    <div className="stack">
      <div className="card table-wrap"><table><thead><tr><th>#</th><th>النوع</th><th>حالات</th><th>أعراض</th><th>عادات</th><th>المصدر</th></tr></thead>
        <tbody>{rows.map((t) => <tr key={t.id}><td>{t.id}</td><td>{t.name_ar}<div className="small muted">{t.name_en}</div></td><td>{t.n_cases}</td><td>{t.n_symptoms}</td><td>{t.n_habits}</td><td className="small">{t.origin}</td></tr>)}</tbody></table></div>
      <form className="card row" onSubmit={async (e) => { e.preventDefault(); await api.post("/api/admin/cancer-types", f); setF({ name_ar: "", name_en: "", slug: "" }); load(); }}>
        <input type="text" placeholder="الاسم بالعربية" value={f.name_ar} onChange={(e) => setF({ ...f, name_ar: e.target.value })} style={{ width: 200 }} />
        <input type="text" placeholder="English name" dir="ltr" value={f.name_en} onChange={(e) => setF({ ...f, name_en: e.target.value })} style={{ width: 200 }} />
        <input type="text" placeholder="slug" dir="ltr" value={f.slug} onChange={(e) => setF({ ...f, slug: e.target.value })} style={{ width: 140 }} />
        <button className="btn btn-primary btn-sm">إضافة نوع</button>
      </form>
    </div>
  );
}

function Symptoms() {
  const [d, setD] = useState<any>(null);
  useEffect(() => { api.get("/api/admin/symptoms").then(setD); }, []);
  if (!d) return <Loading />;
  return (
    <div className="grid grid-2">
      <div className="card table-wrap"><h3>مفاهيم المحرك ({d.concepts.length})</h3><table><tbody>
        {d.concepts.map((c: any) => <tr key={c.code}><td>{c.name_ar}<div className="small muted">{c.code} • db {c.db_symptom_ids.join(",") || "—"} • src {c.source_symptom_ids.length}</div></td><td>{c.review_status}</td></tr>)}</tbody></table></div>
      <div className="card table-wrap"><h3>جدول symptoms الأصلي ({d.original.length})</h3><table><tbody>
        {d.original.map((s: any) => <tr key={s.id}><td>{s.id}</td><td>{s.name}</td><td>{s.text_ar}</td></tr>)}</tbody></table></div>
    </div>
  );
}

function Sources() {
  const [q, setQ] = useState("");
  const [d, setD] = useState<any>(null);
  const [f, setF] = useState({ title: "", url: "", pmc_id: "" });
  const load = () => api.get(`/api/admin/sources?q=${encodeURIComponent(q)}`).then(setD);
  useEffect(() => { load(); }, []);  // eslint-disable-line
  return (
    <div className="stack">
      <form className="row" onSubmit={(e) => { e.preventDefault(); load(); }}>
        <input type="text" placeholder="بحث بالعنوان أو PMC" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 300 }} />
        <button className="btn btn-ghost btn-sm">بحث</button>
      </form>
      {!d ? <Loading /> : <div className="card table-wrap"><p className="small muted">الإجمالي: {d.total}</p><table><tbody>
        {d.items.map((s: any) => <tr key={s.id}><td className="small">{s.pmc_id}</td><td className="small"><SourceLink url={s.url} name={s.title} /></td></tr>)}</tbody></table></div>}
      <form className="card row" onSubmit={async (e) => { e.preventDefault(); await api.post("/api/admin/sources", { ...f, pmc_id: f.pmc_id || null }); setF({ title: "", url: "", pmc_id: "" }); load(); }}>
        <input type="text" placeholder="عنوان البحث" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} style={{ width: 280 }} />
        <input type="text" placeholder="https://..." dir="ltr" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} style={{ width: 260 }} />
        <input type="text" placeholder="PMC id" dir="ltr" value={f.pmc_id} onChange={(e) => setF({ ...f, pmc_id: e.target.value })} style={{ width: 120 }} />
        <button className="btn btn-primary btn-sm">إضافة بحث</button>
      </form>
    </div>
  );
}

function Facilities() {
  const [rows, setRows] = useState<any[] | null>(null);
  const load = () => api.get("/api/admin/facilities").then(setRows);
  useEffect(() => { load(); }, []);
  if (!rows) return <Loading />;
  return (
    <div className="card table-wrap"><table><thead><tr><th>الجهة</th><th>الهاتف</th><th>آخر تحقق</th><th>الحالة</th><th></th></tr></thead>
      <tbody>{rows.map((f) => (
        <tr key={f.id}><td>{f.name_ar}<div className="small"><SourceLink url={f.source_url} name="المصدر" /></div></td><td>{f.phone}</td><td>{f.last_checked}</td><td>{f.review_status}</td>
          <td><button className="btn btn-primary btn-sm" onClick={async () => {
            await api.patch(`/api/admin/facilities/${f.id}`, { review_status: "Verified", last_checked: new Date().toISOString().slice(0, 10) }); load();
          }}>تم التحقق اليوم</button></td></tr>
      ))}</tbody></table></div>
  );
}
