"use client";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Alert, api, AssessmentView, Question } from "@/lib/api";
import { ErrorBox, Loading, NeedSession, SourceLink } from "@/components/ui";

const KEY = "safeside_assessment";

function store(k: string, v?: string) {
  try { if (v === undefined) return sessionStorage.getItem(k); sessionStorage.setItem(k, v); } catch { /* private mode */ }
  return null;
}

export default function Assessment() {
  const router = useRouter();
  const [view, setView] = useState<AssessmentView | null>(null);
  const [noSession, setNoSession] = useState(false);
  const [pendingAlerts, setPendingAlerts] = useState<Alert[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const s = await api.get("/api/session");
        if (!s.active) return setNoSession(true);
        const saved = store(KEY);
        if (saved) {
          try {
            const v = await api.get<AssessmentView>(`/api/assessments/${saved}`);
            if (v.status === "completed") return router.replace(`/assessment/${v.id}/result`);
            return setView(v);
          } catch { /* expired -> start a new one */ }
        }
        const v = await api.post<AssessmentView>("/api/assessments");
        store(KEY, v.id);
        setView(v);
      } catch (e: any) {
        if (e.status === 401) setNoSession(true); else setError(e.message);
      }
    })();
  }, [router]);

  async function send(value: any) {
    if (!view?.question) return;
    setBusy(true);
    setError(null);
    try {
      const v = await api.post<AssessmentView>(`/api/assessments/${view.id}/answer`, { question_id: view.question.id, value });
      if (v.alerts.length) setPendingAlerts(v.alerts);
      setView(v);
      if (v.status === "completed" && !v.alerts.length) router.push(`/assessment/${v.id}/result`);
      window.scrollTo({ top: 0 });
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function back() {
    if (!view) return;
    setBusy(true);
    try { setView(await api.post<AssessmentView>(`/api/assessments/${view.id}/back`)); } catch (e: any) { setError(e.message); }
    setBusy(false);
  }

  if (noSession) return <NeedSession />;
  if (!view) return <div className="narrow"><ErrorBox error={error} />{!error && <Loading text="نجهز أسئلتك..." />}</div>;

  if (pendingAlerts.length) {
    const emergency = pendingAlerts.some((a) => a.level === "emergency");
    return (
      <div className="narrow">
        <div className={`card callout ${emergency ? "callout-danger" : "callout-warn"}`} role="alertdialog" aria-labelledby="alert-title">
          <h2 id="alert-title">{emergency ? "تنبيه: عرض يحتاج رعاية طارئة" : "تنبيه: عرض يحتاج تقييمًا طبيًا عاجلًا"}</h2>
          {pendingAlerts.map((a) => (
            <div key={a.id} style={{ marginBottom: 12 }}>
              <p><strong>العرض:</strong> {a.symptom_ar}</p>
              <p><strong>ما يجب فعله:</strong> {a.message_ar}</p>
              <p className="sources">المصدر: <SourceLink url={a.source_url} name={a.source_name} /></p>
            </div>
          ))}
          <div className="row">
            {emergency && <a className="btn btn-danger" href="tel:123">اتصل بالإسعاف 123</a>}
            <button className="btn btn-ghost" onClick={() => {
              setPendingAlerts([]);
              if (view.status === "completed") router.push(`/assessment/${view.id}/result`);
            }}>
              {view.status === "completed" ? "فهمت — اعرض النتيجة" : "فهمت — أكمل باقي الأسئلة"}
            </button>
          </div>
          <p className="small" style={{ marginTop: 12 }}>
            يمكنك استكمال الأسئلة لاحقًا للحصول على صورة كاملة، لكن لا تؤجل طلب الرعاية من أجلها.
          </p>
        </div>
      </div>
    );
  }

  if (view.status === "completed") return <Loading text="نجهز النتيجة..." />;
  const q = view.question!;
  return (
    <div className="narrow">
      {view.active_alerts.length > 0 && (
        <div className="callout callout-warn small" style={{ marginBottom: 12 }}>
          تذكير: {view.active_alerts.map((a) => a.symptom_ar).join("، ")} — {view.active_alerts[0].message_ar}
        </div>
      )}
      <div className="row small muted" style={{ marginBottom: 6 }}>
        <span><span className="eyebrow-num">{(view.progress.answered + 1).toLocaleString("ar-EG")}</span>الخطوة</span><span className="spacer" />
        <span>{view.progress.percent}% — الأسئلة تتغير حسب إجاباتك</span>
      </div>
      <div className="progress" role="progressbar" aria-valuenow={view.progress.percent} aria-valuemin={0} aria-valuemax={100}>
        <div style={{ width: `${Math.max(4, view.progress.percent)}%` }} />
      </div>
      <QuestionCard key={q.id} q={q} busy={busy} onSubmit={send} onBack={view.can_back ? back : undefined} />
      <ErrorBox error={error} />
    </div>
  );
}

function QuestionCard({ q, busy, onSubmit, onBack }: { q: Question; busy: boolean; onSubmit: (v: any) => void; onBack?: () => void }) {
  const initial = q.previous ?? (q.kind === "multi" ? (q.default ?? []) : q.kind === "text" || q.kind === "number" ? "" : null);
  const [val, setVal] = useState<any>(initial);
  const groups = useMemo(() => {
    const g: { key: string; label?: string; options: typeof q.options }[] = [];
    for (const o of q.options) {
      const key = o.group || "_";
      let cur = g.find((x) => x.key === key);
      if (!cur) g.push((cur = { key, label: o.group_label, options: [] }));
      cur.options.push(o);
    }
    return g;
  }, [q]);

  const toggle = (v: string) => {
    if (q.kind === "single") return setVal(v);
    const arr: string[] = Array.isArray(val) ? val : [];
    if (v === "none") return setVal(arr.includes("none") ? [] : ["none"]);
    const next = arr.filter((x) => x !== "none");
    setVal(next.includes(v) ? next.filter((x) => x !== v) : [...next, v]);
  };
  const selected = (v: string) => (q.kind === "single" ? val === v : Array.isArray(val) && val.includes(v));
  const canSubmit = q.optional || (q.kind === "multi" ? Array.isArray(val) && val.length > 0 : q.kind === "number" ? val !== "" : val !== null && val !== "");

  return (
    <form className="card" style={{ marginTop: 16 }} onSubmit={(e) => { e.preventDefault(); if (canSubmit) onSubmit(q.kind === "number" ? Number(val) : val ?? ""); }}>
      <h2 id="q-title">{q.text}</h2>
      {q.help && <p className="muted small">{q.help}</p>}
      {(q.kind === "single" || q.kind === "multi") && (
        <div role={q.kind === "single" ? "radiogroup" : "group"} aria-labelledby="q-title">
          {q.kind === "multi" && <p className="small muted">يمكنك اختيار أكثر من إجابة.</p>}
          {groups.map((g) => (
            <div key={g.key}>
              {g.label && groups.length > 1 && <div className="group-title">{g.label}</div>}
              <div className="options">
                {g.options.map((o) => (
                  <button type="button" key={o.value} className="opt" role={q.kind === "single" ? "radio" : "checkbox"}
                          aria-checked={selected(o.value)} onClick={() => toggle(o.value)}>
                    <span className={`box ${q.kind === "single" ? "round" : ""}`}>{selected(o.value) ? "✓" : ""}</span>
                    <span>{o.label}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
      {q.kind === "number" && (
        <input type="number" inputMode="decimal" aria-labelledby="q-title" value={val} min={q.min ?? undefined} max={q.max ?? undefined}
               onChange={(e) => setVal(e.target.value)} style={{ maxWidth: 220 }} />
      )}
      {q.kind === "text" && (
        <textarea aria-labelledby="q-title" value={val} maxLength={500} onChange={(e) => setVal(e.target.value)}
                  placeholder="مثال: طنين في الأذن منذ شهر" />
      )}
      <div className="row sticky-actions" style={{ marginTop: 16 }}>
        {onBack && <button type="button" className="btn btn-ghost" onClick={onBack} disabled={busy}>→ السابق</button>}
        <span className="spacer" />
        {q.optional && <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => onSubmit("")}>تخطي</button>}
        <button className="btn btn-primary" disabled={!canSubmit || busy}>{busy ? "..." : "التالي ←"}</button>
      </div>
    </form>
  );
}
