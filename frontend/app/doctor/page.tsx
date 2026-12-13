"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, Loading, SourceLink } from "@/components/ui";

const KIND_AR: Record<string, string> = {
  symptom_link: "ربط عرض بنوع سرطان", risk_factor_link: "عامل خطورة", guideline_rule: "قاعدة إرشادات سريرية", red_flag: "علامة إنذار",
  case_report_aggregate: "إحصاء تقارير حالات", library_section: "نص المكتبة", agent_finding: "نتيجة المساعد الذكي",
};
const STATUS_CLS: Record<string, string> = { Pending: "badge-warn", Reviewed: "badge-info", Verified: "badge-ok", Rejected: "badge-danger" };
const TABS = [["evidence", "مراجعة الأدلة"], ["concepts", "الأعراض"], ["cases", "حالات مشتركة"], ["findings", "نتائج المساعد"], ["add", "إضافة مرجع"]];

export default function Doctor() {
  const [tab, setTab] = useState("evidence");
  const [summary, setSummary] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const loadSummary = useCallback(() => api.get("/api/doctor/summary").then(setSummary).catch((e) => setError(e.message)), []);
  useEffect(() => { loadSummary(); }, [loadSummary]);
  if (error) return <div className="narrow"><ErrorBox error={error} /><p><a href="/account">تسجيل الدخول</a></p></div>;
  if (!summary) return <Loading />;
  return (
    <div className="container stack">
      <h1>لوحة الطبيب</h1>
      <div className="grid grid-3">
        {Object.entries(summary.evidence).map(([k, v]: any) => (
          <div className="card small" key={k}><strong>{KIND_AR[k] || k}</strong>
            <div className="row" style={{ marginTop: 6 }}>{Object.entries(v).map(([s, n]: any) => <span key={s} className={`badge ${STATUS_CLS[s]}`}>{s}: {n}</span>)}</div></div>
        ))}
      </div>
      <div className="tabs" role="tablist">{TABS.map(([k, l]) => <button key={k} className="tab" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "evidence" && <Evidence onChange={loadSummary} />}
      {tab === "concepts" && <Concepts />}
      {tab === "cases" && <Cases />}
      {tab === "findings" && <Findings />}
      {tab === "add" && <AddEvidence />}
    </div>
  );
}

function Evidence({ onChange }: { onChange: () => void }) {
  const [filters, setFilters] = useState({ status: "Pending", kind: "", q: "" });
  const [data, setData] = useState<any>(null);
  const [sel, setSel] = useState<number[]>([]);
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    const p = new URLSearchParams({ page: String(page), page_size: "50" });
    Object.entries(filters).forEach(([k, v]) => v && p.set(k, v));
    api.get(`/api/doctor/evidence?${p}`).then(setData).catch((e) => setError(e.message));
  }, [filters, page]);
  useEffect(() => { load(); }, [load]);

  async function review(ids: number[], to: string) {
    const note = to === "Rejected" ? prompt("سبب الرفض (إلزامي):") : prompt("ملاحظة طبية (اختياري):") ?? undefined;
    if (to === "Rejected" && !note) return;
    try {
      if (ids.length === 1) await api.post(`/api/doctor/evidence/${ids[0]}/review`, { to_status: to, note: note || null });
      else await api.post("/api/doctor/evidence/bulk-review", { ids, to_status: to, note: note || null });
      setSel([]); load(); onChange();
    } catch (e: any) { setError(e.message); }
  }

  return (
    <div className="card stack">
      <div className="row">
        <select value={filters.status} onChange={(e) => { setPage(1); setFilters({ ...filters, status: e.target.value }); }} aria-label="الحالة" style={{ width: 160 }}>
          {["", "Pending", "Reviewed", "Verified", "Rejected"].map((s) => <option key={s} value={s}>{s || "كل الحالات"}</option>)}
        </select>
        <select value={filters.kind} onChange={(e) => { setPage(1); setFilters({ ...filters, kind: e.target.value }); }} aria-label="النوع" style={{ width: 220 }}>
          <option value="">كل الأنواع</option>{Object.entries(KIND_AR).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <input type="text" placeholder="بحث في النص أو المصدر" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} style={{ width: 240 }} />
        <span className="spacer" />
        {sel.length > 0 && <>
          <span className="small">{sel.length} محدد</span>
          <button className="btn btn-primary btn-sm" onClick={() => review(sel, "Verified")}>اعتماد المحدد</button>
          <button className="btn btn-ghost btn-sm" onClick={() => review(sel, "Reviewed")}>تمت المراجعة</button>
          <button className="btn btn-ghost btn-sm" onClick={() => review(sel, "Rejected")}>رفض</button>
        </>}
      </div>
      <ErrorBox error={error} />
      {!data ? <Loading /> : (
        <div className="table-wrap">
          <table>
            <thead><tr>
              <th><input type="checkbox" aria-label="تحديد الكل" checked={sel.length > 0 && sel.length === data.items.length}
                         onChange={(e) => setSel(e.target.checked ? data.items.map((i: any) => i.id) : [])} /></th>
              <th>النوع</th><th>النص</th><th>السرطان</th><th>المصدر</th><th>الحالة</th><th>إجراء</th></tr></thead>
            <tbody>
              {data.items.map((i: any) => (
                <tr key={i.id}>
                  <td><input type="checkbox" checked={sel.includes(i.id)} onChange={(e) => setSel(e.target.checked ? [...sel, i.id] : sel.filter((x) => x !== i.id))} aria-label={`تحديد ${i.id}`} /></td>
                  <td className="small">{KIND_AR[i.kind]}</td>
                  <td>{i.text_ar || i.text_en}{i.rule?.id && <div className="small muted">{i.rule.id}{i.rule.action ? ` • ${i.rule.action}` : ""}</div>}</td>
                  <td className="small">{i.cancer_ar || "—"}</td>
                  <td className="small"><SourceLink url={i.source_url} name={i.source_name} /> <span className="muted">({i.source_reliability})</span></td>
                  <td><span className={`badge ${STATUS_CLS[i.review_status]}`}>{i.review_status}</span>{i.reviewer_name && <div className="small muted">{i.reviewer_name}</div>}</td>
                  <td className="row">
                    <button className="btn btn-primary btn-sm" onClick={() => review([i.id], "Verified")}>اعتماد</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => review([i.id], "Rejected")}>رفض</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row" style={{ marginTop: 10 }}>
            <span className="small muted">الإجمالي: {data.total}</span><span className="spacer" />
            <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>السابق</button>
            <span className="small">صفحة {page}</span>
            <button className="btn btn-ghost btn-sm" disabled={page * 50 >= data.total} onClick={() => setPage(page + 1)}>التالي</button>
          </div>
        </div>
      )}
    </div>
  );
}

function Concepts() {
  const [rows, setRows] = useState<any[] | null>(null);
  const load = () => api.get("/api/doctor/concepts").then(setRows);
  useEffect(() => { load(); }, []);
  if (!rows) return <Loading />;
  return (
    <div className="card table-wrap">
      <p className="small muted">نصوص الأعراض التي يراها المستخدم (الوصف، الأسباب الأخرى، متى يحتاج تقييمًا، الفحوص).</p>
      <table><thead><tr><th>العرض</th><th>الأسباب الأخرى</th><th>الفحوص</th><th>الحالة</th><th></th></tr></thead>
        <tbody>{rows.map((c) => (
          <tr key={c.code}><td><strong>{c.name_ar}</strong><div className="small muted">{c.code} • {c.specificity}</div></td>
            <td className="small">{c.other_causes_ar}</td><td className="small">{c.tests_ar}</td>
            <td><span className={`badge ${STATUS_CLS[c.review_status]}`}>{c.review_status}</span></td>
            <td><button className="btn btn-primary btn-sm" onClick={async () => { await api.post(`/api/doctor/concepts/${c.code}/review`, { to_status: "Verified" }); load(); }}>اعتماد</button></td></tr>
        ))}</tbody></table>
    </div>
  );
}

function Cases() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [open, setOpen] = useState<any>(null);
  useEffect(() => { api.get("/api/doctor/cases").then(setRows); }, []);
  if (!rows) return <Loading />;
  if (open) return (
    <div className="card stack">
      <button className="btn btn-ghost btn-sm" onClick={() => setOpen(null)}>→ رجوع</button>
      <h2>{open.result.headline_ar}</h2>
      <p className="small muted">العمر {open.state.profile.age} • {open.state.profile.sex === "male" ? "ذكر" : "أنثى"} • المسار الداخلي {open.result.path}</p>
      <ul>{open.result.symptoms.map((s: any) => <li key={s.code}>{s.name_ar} — {s.summary_ar} ({s.category})</li>)}</ul>
      <h3>الملاحظات</h3>
      {open.notes.map((n: any, i: number) => <div key={i} className="sym small"><strong>{n.doctor}</strong>: {n.note}</div>)}
      <button className="btn btn-primary btn-sm" onClick={async () => {
        const note = prompt("ملاحظة طبية للمستخدم:"); if (!note) return;
        await api.post(`/api/doctor/cases/${open.id}/notes`, { note }); setOpen(await api.get(`/api/doctor/cases/${open.id}`));
      }}>إضافة ملاحظة</button>
    </div>
  );
  return (
    <div className="card table-wrap">
      {rows.length === 0 && <p className="muted">لا توجد حالات وافق أصحابها على مشاركتها بعد.</p>}
      <table><tbody>{rows.map((r) => (
        <tr key={r.id}><td>{new Date(r.completed_at).toLocaleDateString("ar-EG")}</td><td>{r.attention}</td><td>{r.age} • {r.sex === "male" ? "ذكر" : "أنثى"}</td>
          <td>{r.n_notes} ملاحظة</td><td><button className="btn btn-ghost btn-sm" onClick={async () => setOpen(await api.get(`/api/doctor/cases/${r.id}`))}>فتح</button></td></tr>
      ))}</tbody></table>
    </div>
  );
}

function Findings() {
  const [rows, setRows] = useState<any[] | null>(null);
  const load = () => api.get("/api/doctor/agent-findings").then(setRows);
  useEffect(() => { load(); }, []);
  if (!rows) return <Loading />;
  return (
    <div className="stack">
      {rows.length === 0 && <div className="card muted">لا توجد نتائج معلقة من المساعد الذكي.</div>}
      {rows.map((f) => (
        <div className="card" key={f.id}>
          <p className="small muted">السؤال: {f.query} • {f.model} • {f.latency_ms}ms</p>
          <p style={{ whiteSpace: "pre-wrap" }}>{f.answer_ar}</p>
          <ul className="sources">{f.sources.map((s: any) => <li key={s.id}>[{s.id}] <SourceLink url={s.url} name={s.title} /></li>)}</ul>
          <div className="row">
            <button className="btn btn-primary btn-sm" onClick={async () => { await api.post(`/api/doctor/agent-findings/${f.id}/review`, { to_status: "Verified" }); load(); }}>اعتماد وإضافة لقاعدة الأدلة</button>
            <button className="btn btn-ghost btn-sm" onClick={async () => { await api.post(`/api/doctor/agent-findings/${f.id}/review`, { to_status: "Rejected", note: "rejected" }); load(); }}>رفض</button>
          </div>
        </div>
      ))}
    </div>
  );
}

function AddEvidence() {
  const [types, setTypes] = useState<any[]>([]);
  const [f, setF] = useState({ kind: "symptom_link", cancer_type_id: "", text_ar: "", source_name: "", source_url: "", published_date: "", source_reliability: "high", evidence_type: "official_health_org" });
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.get("/api/library/cancers").then(setTypes); }, []);
  return (
    <form className="card" onSubmit={async (e) => {
      e.preventDefault(); setError(null); setMsg(null);
      try {
        const r = await api.post("/api/doctor/evidence", { ...f, cancer_type_id: f.cancer_type_id ? Number(f.cancer_type_id) : null, published_date: f.published_date || null });
        setMsg(`أُضيف السجل رقم ${r.id} بحالة Pending؛ اعتمده من تبويب المراجعة بعد التحقق.`);
      } catch (err: any) { setError(err.message); }
    }}>
      <div className="grid grid-2">
        <label className="field"><span>النوع</span><select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="symptom_link">عرض مرتبط بنوع سرطان</option><option value="risk_factor_link">عامل خطورة</option><option value="library_section">نص مكتبة</option></select></label>
        <label className="field"><span>نوع السرطان</span><select value={f.cancer_type_id} onChange={(e) => setF({ ...f, cancer_type_id: e.target.value })}>
          <option value="">—</option>{types.map((t) => <option key={t.id} value={t.id}>{t.name_ar}</option>)}</select></label>
      </div>
      <label className="field"><span>النص الطبي (بالعربية)</span><textarea value={f.text_ar} onChange={(e) => setF({ ...f, text_ar: e.target.value })} required /></label>
      <div className="grid grid-2">
        <label className="field"><span>اسم المصدر</span><input type="text" value={f.source_name} onChange={(e) => setF({ ...f, source_name: e.target.value })} required /></label>
        <label className="field"><span>رابط المصدر</span><input type="text" dir="ltr" value={f.source_url} onChange={(e) => setF({ ...f, source_url: e.target.value })} required /></label>
        <label className="field"><span>تاريخ النشر</span><input type="text" dir="ltr" placeholder="YYYY-MM-DD" value={f.published_date} onChange={(e) => setF({ ...f, published_date: e.target.value })} /></label>
        <label className="field"><span>مستوى الموثوقية</span><select value={f.source_reliability} onChange={(e) => setF({ ...f, source_reliability: e.target.value })}>
          <option value="high">عالية</option><option value="medium">متوسطة</option><option value="low">منخفضة</option></select></label>
      </div>
      <ErrorBox error={error} />{msg && <div className="callout callout-ok">{msg}</div>}
      <button className="btn btn-primary">إضافة</button>
    </form>
  );
}
