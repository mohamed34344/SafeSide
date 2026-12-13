"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Loading, ReviewBadge } from "@/components/ui";

export default function Awareness() {
  const [shared, setShared] = useState<any>(null);
  const [types, setTypes] = useState<any[]>([]);
  useEffect(() => {
    api.get("/api/library/shared").then(setShared).catch(() => {});
    api.get("/api/library/cancers").then(setTypes).catch(() => {});
  }, []);
  if (!shared) return <Loading />;
  const groups = shared.age_groups?.groups || {};
  return (
    <div className="narrow stack">
      <h1>التوعية والوقاية</h1>
      <section className="card">
        <div className="row"><h2 style={{ margin: 0 }}>ما هو السرطان؟</h2><span className="spacer" /><ReviewBadge status={shared.what_is_cancer?.review_status} label={shared.what_is_cancer?.label_ar} /></div>
        <p>{shared.what_is_cancer?.text_ar}</p>
        <h3>كيف يحدث وينتشر؟</h3>
        <p>{shared.how_cancer_develops?.text_ar}</p>
      </section>
      <section className="card">
        <h2>الوقاية حسب المرحلة العمرية</h2>
        {Object.entries(groups).map(([k, v]: any) => (
          <div className="sym" key={k}><strong>{k === "42+" ? "42 سنة فأكثر" : `${k} سنة`}</strong><p style={{ margin: 0 }}>{v}</p></div>
        ))}
        <p className="small muted" style={{ marginTop: 10 }}>{shared.age_groups?.text_ar}</p>
      </section>
      <section className="card">
        <h2>عادات يومية تقلل الخطر</h2>
        <ul>
          <li>الإقلاع عن التدخين بكل أشكاله، بما فيها الشيشة.</li>
          <li>الحفاظ على وزن صحي، ونشاط بدني 150 دقيقة أسبوعيًا.</li>
          <li>الخضروات والفاكهة يوميًا، وتقليل اللحوم المصنعة والأطعمة المملحة والمدخنة.</li>
          <li>تجنب الكحول، والحماية من الشمس.</li>
          <li>التطعيمات المتاحة (الالتهاب الكبدي بي، وفيروس HPV حيث يتوفر)، وفحص وعلاج فيروس سي.</li>
        </ul>
        <p className="small muted">التفاصيل والمصادر لكل نوع داخل صفحته في المكتبة.</p>
      </section>
      <section className="card">
        <h2>اختر نوعًا لتعرف أكثر</h2>
        <div className="row">{types.map((t) => <Link key={t.slug} className="btn btn-ghost btn-sm" href={`/library/${t.slug}`}>{t.name_ar}</Link>)}</div>
      </section>
    </div>
  );
}
