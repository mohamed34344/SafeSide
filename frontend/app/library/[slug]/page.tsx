"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, Loading, ReviewBadge, SourceLink } from "@/components/ui";

const AVAIL: Record<string, string> = {
  true: "يوجد فحص مبكر موصى به", false: "لا يوجد فحص مبكر دوري معتمد لعامة الناس", partial: "متابعة دورية لفئات عالية الخطورة فقط",
  shared_decision: "قرار مشترك مع الطبيب حسب العمر والتاريخ العائلي",
};

export default function CancerPage() {
  const { slug } = useParams<{ slug: string }>();
  const [p, setP] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.get(`/api/library/cancers/${slug}`).then(setP).catch((e) => setError(e.message)); }, [slug]);
  if (error) return <div className="narrow"><ErrorBox error={error} /></div>;
  if (!p) return <Loading />;
  const T = p.section_titles_ar;
  const s = p.screening || {};

  return (
    <div className="narrow stack">
      <p className="small"><Link href="/library">→ أنواع السرطان</Link></p>
      <h1>{p.name_ar}</h1>
      {p.anatomy_note_ar && <div className="callout callout-info small">{p.anatomy_note_ar}</div>}

      <Section n={1} title={T[0]} badge={p.what_is}>
        <p>{p.what_is.text_ar}</p>
        {p.what_is.general && (
          <details><summary>ما الفرق بين الورم الحميد والخبيث؟ وبين السرطانات الصلبة وسرطانات الدم؟</summary>
            <p style={{ marginTop: 8 }}>{p.what_is.general.text_ar}</p></details>
        )}
      </Section>

      <Section n={2} title={T[1]} badge={p.how}>
        <p>{p.how.text_ar}</p>
        {p.how.general && <details><summary>كيف تتحول الخلايا السليمة إلى سرطانية وكيف ينتشر؟</summary><p style={{ marginTop: 8 }}>{p.how.general.text_ar}</p></details>}
      </Section>

      <Section n={3} title={T[2]}>
        <p className="small muted">مرتبة من الارتباط الأقوى في الأدلة الطبية إلى الأقل.</p>
        {p.symptoms.length === 0 && <p className="muted">لا تتوفر أعراض موثقة لهذا النوع في قاعدة البيانات بعد.</p>}
        {p.symptoms.map((x: any) => (
          <details key={x.concept}>
            <summary>{x.names_ar[0]} <span className={`badge ${x.tier === 1 ? "badge-danger" : x.tier === 2 ? "badge-info" : "badge-muted"}`}>{x.tier_ar}</span></summary>
            <dl className="kv" style={{ marginTop: 8 }}>
              <dt>الوصف</dt><dd>{x.names_ar.join("؛ ")}. {x.description_ar}</dd>
              <dt>مدى شيوعه</dt><dd>{x.how_common_ar}{x.n_case_reports ? ` (${x.n_case_reports} تقرير حالة)` : ""}</dd>
              <dt>أسباب أخرى محتملة</dt><dd>{x.other_causes_ar}</dd>
              <dt>متى يحتاج تقييمًا</dt><dd>{x.when_eval_ar}</dd>
            </dl>
            {!x.verified && <ReviewBadge status={x.review_status} label={x.label_ar} />}
          </details>
        ))}
      </Section>

      <Section n={4} title={T[3]}>
        {p.risk_factors.map((g: any) => (
          <div key={g.category}><h3>{g.title_ar}</h3>
            <ul>{g.items.map((i: any) => <li key={i.text_ar}>{i.text_ar} {!i.verified && <ReviewBadge status={i.review_status} label={i.label_ar} />}</li>)}</ul></div>
        ))}
        <p className="small muted">{p.risk_note_ar}</p>
      </Section>

      <Section n={5} title={T[4]}>
        {p.prevention.length ? (
          <div className="table-wrap"><table><thead><tr><th>عامل الخطورة</th><th>الإجراء الوقائي</th></tr></thead>
            <tbody>{p.prevention.map((x: any) => <tr key={x.risk_ar}><td>{x.risk_ar}</td><td>{x.action_ar}</td></tr>)}</tbody></table></div>
        ) : <p className="muted">لا توجد عادات يومية معروفة يمكن تعديلها لهذا النوع وفق المصادر المتاحة؛ الأهم هو الانتباه للأعراض.</p>}
      </Section>

      <Section n={6} title={T[5]}>
        {p.age_groups.groups && Object.entries(p.age_groups.groups).map(([k, v]: any) => (
          <div key={k} className="sym"><strong>{k.replace("42+", "42 سنة فأكثر")} {k !== "42+" && "سنة"}</strong><p className="small" style={{ margin: 0 }}>{v}</p></div>
        ))}
        {p.age_groups.screening_start_ar && <p style={{ marginTop: 10 }}><strong>بالنسبة لهذا النوع:</strong> {p.age_groups.screening_start_ar}</p>}
        <p className="small muted">{p.age_groups.disclaimer_ar}</p>
      </Section>

      <Section n={7} title={T[6]} badge={s}>
        <p><span className={`badge ${s.available === true ? "badge-ok" : "badge-muted"}`}>{AVAIL[String(s.available)]}</span></p>
        <dl className="kv">
          {s.who && <><dt>من يستفيد؟</dt><dd>{s.who}</dd></>}
          {s.start && <><dt>متى يبدأ؟</dt><dd>{s.start}</dd></>}
          {s.how && <><dt>كيف يتم؟</dt><dd>{s.how}</dd></>}
          {s.at_doctor && <><dt>ماذا يحدث عند الطبيب؟</dt><dd>{s.at_doctor}</dd></>}
          {s.results && <><dt>ماذا تعني النتائج؟</dt><dd>{s.results}</dd></>}
          {s.diagnostic_instead && <><dt>متى تحتاج فحصًا تشخيصيًا بدلًا من الدوري؟</dt><dd>{s.diagnostic_instead}</dd></>}
          {s.egypt && <><dt>في مصر</dt><dd>{s.egypt}</dd></>}
        </dl>
      </Section>

      <Section n={8} title={T[7]} badge={p.advanced}><p>{p.advanced.text_ar}</p></Section>

      <Section n={9} title={T[8]}>
        <ol className="sources">{p.sources.map((x: any) => <li key={x.url}><SourceLink url={x.url} name={x.name} /></li>)}</ol>
      </Section>
    </div>
  );
}

function Section({ n, title, badge, children }: { n: number; title: string; badge?: any; children: React.ReactNode }) {
  return (
    <section className="card">
      <div className="row" style={{ marginBottom: 8 }}>
        <h2 style={{ margin: 0 }}><span className="muted">{n}.</span> {title}</h2>
        <span className="spacer" />
        {badge?.review_status && <ReviewBadge status={badge.review_status} label={badge.label_ar} />}
      </div>
      {children}
    </section>
  );
}
