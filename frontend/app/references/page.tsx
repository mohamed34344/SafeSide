"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Loading, SourceLink } from "@/components/ui";

const TYPE_AR: Record<string, string> = {
  clinical_guideline: "إرشادات سريرية", official_health_org: "جهات صحية رسمية", case_reports: "تقارير حالات منشورة",
  expert_review: "مراجعة تحريرية", ai_agent_web: "نتائج المساعد الذكي بعد اعتمادها",
};

export default function References() {
  const [d, setD] = useState<any>(null);
  useEffect(() => { api.get("/api/library/references").then(setD).catch(() => {}); }, []);
  if (!d) return <Loading />;
  return (
    <div className="container stack">
      <h1>المراجع الطبية</h1>
      <div className="callout callout-info">
        كل معلومة في SafeSide مرتبطة بسجل يحتوي على نصها ونوع الدليل والمصدر ورابطه ومستوى موثوقيته وحالة مراجعتها (قيد المراجعة، تمت المراجعة، معتمد، مرفوض).
        لا يستخدم محرك التقييم أي ارتباط بالسرطان إلا بعد اعتماده من طبيب مراجع.
      </div>
      <div className="card table-wrap">
        <table>
          <thead><tr><th>المصدر</th><th>نوع الدليل</th><th>الموثوقية</th><th>السجلات</th><th>المعتمد منها</th></tr></thead>
          <tbody>
            {d.references.map((r: any) => (
              <tr key={r.source_url + r.evidence_type}>
                <td><SourceLink url={r.source_url} name={r.source_name} /></td>
                <td>{TYPE_AR[r.evidence_type] || r.evidence_type}</td>
                <td>{{ high: "عالية", medium: "متوسطة", low: "منخفضة" }[r.source_reliability as string]}</td>
                <td>{r.n_records}</td><td>{r.n_verified}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">{d.case_report_note_ar}</p>
    </div>
  );
}
