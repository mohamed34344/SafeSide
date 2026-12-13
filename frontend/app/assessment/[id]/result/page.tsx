"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, Loading, ReviewBadge, SourceLink } from "@/components/ui";
import Facility from "@/components/Facility";

const GROUPS: Record<string, { title: string; cls: string; hint: string }> = {
  urgent: { title: "أعراض تحتاج رعاية عاجلة", cls: "callout-danger", hint: "لا تؤجل طلب الرعاية لهذه الأعراض." },
  cancer_link: { title: "أعراض ترتبط في الأبحاث والإرشادات بنوع محدد من السرطان", cls: "callout-warn",
    hint: "ارتباط يستدعي التحقق عند الطبيب — وليس تشخيصًا. كثير من هذه الأعراض له أسباب أبسط." },
  evaluation: { title: "أعراض تحتاج تقييمًا طبيًا لمعرفة سببها", cls: "callout-info", hint: "لا يوجد ارتباط كافٍ بنوع محدد من السرطان، لكنها تستحق الكشف." },
  lifestyle: { title: "أعراض يكفي فيها حاليًا تنظيم العادات اليومية والمتابعة", cls: "callout-ok",
    hint: "راجع الطبيب إذا استمرت أكثر من 3 أسابيع أو ساءت أو ظهرت أعراض جديدة." },
};
const ATT_CLS: Record<string, string> = { emergency: "callout-danger", urgent: "callout-danger", soon: "callout-warn", two_weeks: "callout-warn", weeks: "callout-info", self_care: "callout-ok" };

export default function ResultPage() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get(`/api/assessments/${id}/result`).then(setData).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <div className="narrow"><ErrorBox error={error} /><p><Link href="/home">العودة للرئيسية</Link></p></div>;
  if (!data) return <Loading text="نجهز النتيجة..." />;
  const r = data.result;
  const bySym = Object.fromEntries(r.symptoms.map((s: any) => [s.code, s]));

  return (
    <div className="container stack">
      <section className={`card callout ${ATT_CLS[r.attention.level]}`}>
        <div className="row"><span className="badge badge-muted">مستوى الاهتمام المطلوب</span><strong>{r.attention.label_ar}</strong></div>
        <h1 style={{ marginTop: 10 }}>{r.headline_ar}</h1>
        <p style={{ margin: 0 }}>{r.attention.text_ar}</p>
        {r.attention.level === "emergency" && <a className="btn btn-danger" href="tel:123" style={{ marginTop: 12 }}>اتصل بالإسعاف 123</a>}
      </section>
      {r.minor_note_ar && <div className="callout callout-info">{r.minor_note_ar}</div>}
      {r.demo_mode && <div className="callout callout-warn small">وضع العرض التجريبي: بعض الأدلة المستخدمة لم يعتمدها المراجع الطبي للمنصة بعد (مُعلَّمة بعلامة ⚠).</div>}

      <section className="card">
        <h2>الأعراض التي ذكرتها</h2>
        {r.symptoms.length === 0 && <p className="muted">لم تذكر أعراضًا حالية — هذا تقييم وقائي.</p>}
        {Object.entries(GROUPS).map(([key, g]) => r.groups[key]?.length ? (
          <div key={key} style={{ marginTop: 16 }}>
            <div className={`callout ${g.cls}`}><h3>{g.title}</h3><p className="small" style={{ margin: 0 }}>{g.hint}</p></div>
            <div style={{ marginTop: 10 }}>{r.groups[key].map((code: string) => <SymptomCard key={code} s={bySym[code]} />)}</div>
          </div>
        ) : null)}
      </section>

      <section className="card">
        <h2>هل توجد أدلة تربط أعراضك بنوع من السرطان؟</h2>
        <p>{r.cancer_evidence.summary_ar}</p>
        {r.cancer_evidence.types.map((t: any) => (
          <details key={t.slug} open>
            <summary>{t.name_ar} <span className="badge badge-warn">{t.strength_ar}</span></summary>
            <dl className="kv" style={{ marginTop: 10 }}>
              <dt>سبب الإدراج</dt><dd>{t.why_listed_ar}</dd>
              <dt>الأعراض المرتبطة</dt><dd>{t.symptoms.map((c: string) => bySym[c]?.name_ar || c).join("، ")}</dd>
              <dt>فحوص قد يفكر فيها الطبيب</dt><dd>{t.tests_ar.join(" • ")}</dd>
              <dt>التخصص المناسب</dt><dd>{t.specialty_ar.join("، ")}</dd>
            </dl>
            <ul className="sources">
              {t.reasons.map((rs: any, i: number) => (
                <li key={i}>{rs.text_ar} — <SourceLink url={rs.source_url} name={rs.source_name} /> {rs.demo && <ReviewBadge status="Pending" />}</li>
              ))}
            </ul>
            {t.case_context?.length > 0 && (
              <div className="callout callout-info small">
                {t.case_context.map((c: any) => <div key={c.concept}>{c.text_ar}</div>)}
                <div style={{ marginTop: 6 }}>{t.case_context_note_ar}</div>
              </div>
            )}
            <p className="small" style={{ marginTop: 8 }}><Link href={`/library/${t.slug}`}>اقرأ عن {t.name_ar} في مكتبة التوعية ←</Link></p>
          </details>
        ))}
      </section>

      <div className="grid grid-2">
        <section className="card">
          <h2>ملخص تاريخك الصحي ذي الصلة</h2>
          <dl className="kv">
            <dt>حالات صحية</dt><dd>{r.history.conditions_ar.join("، ") || "لا يوجد"}</dd>
            <dt>تاريخ عائلي</dt><dd>{r.history.family_ar.join("، ") || (r.history.family_unknown ? "غير معروف" : "لا يوجد")}</dd>
            <dt>تشخيص سرطان سابق</dt><dd>{r.history.previous_cancer ? "نعم" : "لا"}</dd>
            <dt>التدخين</dt><dd>{r.history.smoking_ar || "—"}</dd>
            {r.history.prior_episodes_ar.length > 0 && <><dt>أعراض تكررت سابقًا</dt><dd>{r.history.prior_episodes_ar.join("، ")}</dd></>}
            {r.history.risk_habits_ar.length > 0 && <><dt>عوامل خطورة ذكرتها</dt><dd>{r.history.risk_habits_ar.join("، ")}</dd></>}
          </dl>
        </section>
        <section className="card">
          <h2>الخطوة الطبية</h2>
          <h3>التخصص المناسب</h3>
          <p>{r.specialties_ar.join(" • ") || "طبيب أسرة / باطنة للمتابعة الدورية"}</p>
          <h3>فحوص قد يفكر فيها الطبيب</h3>
          {r.tests_ar.length ? <ul>{r.tests_ar.map((t: string) => <li key={t}>{t}</li>)}</ul> : <p className="muted">لا توجد فحوص محددة الآن.</p>}
          <p className="small muted">الطبيب وحده يقرر الفحوص المناسبة بعد الكشف.</p>
        </section>
      </div>

      {r.free_text && <Investigate id={data.id} text={r.free_text.text} />}

      {(r.lifestyle_ar.length > 0 || r.screening_ar.length > 0) && (
        <section className="card">
          <h2>وقاية وفحوص مبكرة تناسبك</h2>
          {r.lifestyle_ar.length > 0 && <ul>{r.lifestyle_ar.map((t: string) => <li key={t}>{t}</li>)}</ul>}
          {r.screening_ar.map((s: any) => (
            <div key={s.slug} className="sym">
              <div className="sym-head"><strong>{s.name_ar}</strong>{s.demo && <ReviewBadge status="Pending" />}</div>
              <p className="small" style={{ margin: "6px 0 0" }}>{s.start_ar} {s.how_ar} {s.egypt_ar}</p>
              <p className="sources">المصدر: <SourceLink url={s.source_url} /></p>
            </div>
          ))}
        </section>
      )}

      {data.facilities.length > 0 && (
        <section className="card">
          <h2>أين تحصل على التقييم في مصر؟</h2>
          <div className="grid grid-2">
            {data.facilities.map((f: any) => <Facility key={f.id} f={f} />)}
          </div>
          <p className="small"><Link href="/egypt">كل أماكن الرعاية الموثقة ←</Link></p>
        </section>
      )}

      <SavePanel id={data.id} persisted={data.persisted} />
      <p className="small muted">{r.disclaimer_ar} <Link href={`/assistant?assessment=${data.id}`}>اسأل المساعد الذكي عن نتيجتك</Link></p>
    </div>
  );
}

function SymptomCard({ s }: { s: any }) {
  return (
    <div className="sym">
      <div className="sym-head">
        <strong>{s.name_ar}</strong>
        {s.summary_ar && <span className="small muted">— {s.summary_ar}</span>}
        <span className="spacer" />
        {s.content_review_status !== "Verified" && <ReviewBadge status={s.content_review_status} label="محتوى قيد المراجعة الطبية" />}
      </div>
      {s.flags.map((f: any) => <div key={f.id} className="callout callout-danger small" style={{ marginTop: 8 }}>{f.message_ar}</div>)}
      <dl className="kv" style={{ marginTop: 8 }}>
        {s.linked_cancers.length > 0 && <><dt>يرتبط بحثيًا بـ</dt><dd>{s.linked_cancers.map((c: any) => c.name_ar).join("، ")}</dd></>}
        {s.other_causes_ar && <><dt>أسباب أخرى محتملة</dt><dd>{s.other_causes_ar}</dd></>}
        {s.when_eval_ar && <><dt>متى يحتاج تقييمًا</dt><dd>{s.when_eval_ar}</dd></>}
        {s.category !== "lifestyle" && s.specialty_ar && <><dt>التخصص</dt><dd>{s.specialty_ar}</dd></>}
        {s.test_reasons_ar?.length > 0 && <><dt>لماذا الفحص</dt><dd>{s.test_reasons_ar.join("؛ ")}</dd></>}
        {s.self_care_ar && <><dt>ما يمكنك فعله</dt><dd>{s.self_care_ar}</dd></>}
      </dl>
    </div>
  );
}

function Investigate({ id, text }: { id: string; text: string }) {
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <section className="card">
      <h2>أعراض كتبتها بنفسك</h2>
      <p>«{text}»</p>
      {!res && (
        <button className="btn btn-ghost" disabled={busy} onClick={async () => {
          setBusy(true); setError(null);
          try { setRes(await api.post(`/api/assessments/${id}/investigate`)); } catch (e: any) { setError(e.message); }
          setBusy(false);
        }}>{busy ? "يبحث المساعد في مصادر موثوقة..." : "حلّل هذه الأعراض بالمساعد الذكي (مصادر موثوقة فقط)"}</button>
      )}
      <ErrorBox error={error} />
      {res && (
        <div className="stack">
          <div className="callout callout-warn small">{res.status_ar}</div>
          <p style={{ whiteSpace: "pre-wrap" }}>{res.answer}</p>
          {res.sources?.length > 0 && (
            <ul className="sources">{res.sources.map((s: any) => <li key={s.id}>[{s.id}] {s.url ? <SourceLink url={s.url} name={s.title} /> : s.title}</li>)}</ul>
          )}
        </div>
      )}
    </section>
  );
}

function SavePanel({ id, persisted }: { id: string; persisted: boolean }) {
  const [state, setState] = useState<"ask" | "auth" | "saved" | "deleted">(persisted ? "saved" : "ask");
  const [me, setMe] = useState<any>(null);
  const [share, setShare] = useState(false);
  const [mode, setMode] = useState<"register" | "login">("register");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api.get("/api/auth/me").then((r) => setMe(r.user)).catch(() => {}); }, []);

  async function save() {
    setError(null);
    try {
      if (!me) {
        if (mode === "register") await api.post("/api/auth/register", { email, password, consent_save: consent });
        else await api.post("/api/auth/login", { email, password });
      }
      await api.post(`/api/assessments/${id}/save`, { consent: true, share_with_doctors: share });
      try { sessionStorage.removeItem("safeside_assessment"); } catch {}
      setState("saved");
    } catch (e: any) { setError(e.message); }
  }

  async function decline() {
    try { await api.post(`/api/assessments/${id}/discard`); } catch {}
    try { sessionStorage.removeItem("safeside_assessment"); } catch {}
    setState("deleted");
  }

  if (state === "saved") return <section className="card callout callout-ok">تم حفظ النتيجة في حسابك. يمكنك مراجعتها أو حذفها من <Link href="/account">صفحة حسابي</Link>.</section>;
  if (state === "deleted") return <section className="card callout callout-ok">تم حذف إجاباتك وجلستك المؤقتة الآن. <Link href="/start">العودة للبداية</Link></section>;
  return (
    <section className="card">
      <h2>هل ترغب في حفظ بياناتك ونتيجة التقييم للرجوع إليها لاحقًا؟</h2>
      <p className="muted small">إذا لم توافق، نحذف إجاباتك فورًا ولا نحتفظ ببريدك الإلكتروني لأي غرض آخر.</p>
      {state === "ask" && (
        <div className="row">
          <button className="btn btn-primary" onClick={() => (me ? setState("auth") : setState("auth"))}>نعم، احفظ النتيجة</button>
          <button className="btn btn-ghost" onClick={decline}>لا، احذف بياناتي الآن</button>
        </div>
      )}
      {state === "auth" && (
        <div className="stack">
          {!me && (
            <>
              <div className="tabs" role="tablist">
                <button className="tab" role="tab" aria-selected={mode === "register"} onClick={() => setMode("register")}>إنشاء حساب</button>
                <button className="tab" role="tab" aria-selected={mode === "login"} onClick={() => setMode("login")}>لدي حساب</button>
              </div>
              <label className="field"><span>البريد الإلكتروني</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
              <label className="field"><span>كلمة المرور {mode === "register" && "(10 أحرف على الأقل)"}</span>
                <input type="password" autoComplete={mode === "register" ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
              {mode === "register" && (
                <label className="check"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                  <span>أوافق على حفظ بياناتي ونتيجة التقييم في حسابي، وأعلم أنني أستطيع حذفها في أي وقت.</span></label>
              )}
            </>
          )}
          <label className="check"><input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} />
            <span>(اختياري) أوافق على مشاركة هذه النتيجة مع أطباء المنصة المعتمدين لمراجعتها وإضافة ملاحظات.</span></label>
          <ErrorBox error={error} />
          <button className="btn btn-primary" onClick={save} disabled={!me && (!email || !password || (mode === "register" && !consent))}>حفظ</button>
        </div>
      )}
    </section>
  );
}
