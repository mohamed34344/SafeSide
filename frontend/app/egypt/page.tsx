"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import Facility from "@/components/Facility";
import { Loading } from "@/components/ui";

const FILTERS: [string, string][] = [["all", "الكل"], ["screening", "الفحص المبكر"], ["diagnostics", "الفحوص التشخيصية"], ["oncology", "خدمات الأورام"], ["emergency", "الطوارئ"]];

export default function Egypt() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [f, setF] = useState("all");
  useEffect(() => { api.get("/api/facilities").then(setRows).catch(() => setRows([])); }, []);
  if (!rows) return <Loading />;
  const shown = rows.filter((r) => f === "all" || r.services.includes(f));
  return (
    <div className="container stack">
      <h1>أماكن الرعاية في مصر</h1>
      <p className="muted">جهات حكومية وجامعية وخيرية تقدم الفحص المبكر والتشخيص وعلاج الأورام. كل بيان مرتبط بمصدره وتاريخ آخر تحقق؛ الأرقام والعناوين قد تتغير، لذا تأكد قبل الزيارة.</p>
      <div className="tabs" role="tablist">
        {FILTERS.map(([k, l]) => <button key={k} className="tab" role="tab" aria-selected={f === k} onClick={() => setF(k)}>{l}</button>)}
      </div>
      <div className="grid grid-2">{shown.map((r) => <Facility key={r.id} f={r} />)}</div>
      <p className="small muted">لا نضيف أي جهة دون مصدر رسمي أو موثوق. لاقتراح جهة، راسلنا من صفحة «تواصل معنا».</p>
    </div>
  );
}
