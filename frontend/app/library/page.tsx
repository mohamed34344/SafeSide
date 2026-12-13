"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, Loading } from "@/components/ui";

export default function Library() {
  const [types, setTypes] = useState<any[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.get("/api/library/cancers").then(setTypes).catch((e) => setError(e.message)); }, []);
  const shown = (types || []).filter((t) => !q || t.name_ar.includes(q) || t.name_en.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="container stack">
      <h1>أنواع السرطان</h1>
      <p className="muted">مكتبة مفتوحة للجميع. كل نوع يُعرض بنفس الترتيب: ما هو، كيف يحدث، الأعراض، عوامل الخطورة، الوقاية، الوقاية حسب العمر، الفحص المبكر، الحالات المتقدمة، والمصادر.</p>
      <input type="text" placeholder="ابحث عن نوع..." value={q} onChange={(e) => setQ(e.target.value)} aria-label="بحث" style={{ maxWidth: 360 }} />
      <ErrorBox error={error} />
      {!types && !error && <Loading />}
      <div className="grid grid-3">
        {shown.map((t) => (
          <Link key={t.slug} href={`/library/${t.slug}`} className="card feature">
            <h3>{t.name_ar}</h3>
            <p className="small muted" style={{ margin: 0 }}>{t.name_en}</p>
            <p className="small" style={{ margin: "8px 0 0" }}>
              {t.n_symptoms > 0 && <span className="badge badge-info">{t.n_symptoms} عرضًا من جهات رسمية</span>}{" "}
              {t.is_blood_cancer && <span className="badge badge-muted">سرطان دم / ليمفاوي</span>}
            </p>
            {t.anatomy_note_ar && <p className="small muted" style={{ margin: "6px 0 0" }}>{t.anatomy_note_ar}</p>}
          </Link>
        ))}
      </div>
    </div>
  );
}
