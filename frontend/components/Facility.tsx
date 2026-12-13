import { SourceLink } from "@/components/ui";

export default function Facility({ f }: { f: any }) {
  return (
    <div className="sym">
      <div className="sym-head"><strong>{f.name_ar}</strong>{f.review_status !== "Verified" && <span className="badge badge-muted">تحقق قبل الزيارة</span>}</div>
      <p className="small" style={{ margin: "6px 0" }}>{f.audience_ar}</p>
      <dl className="kv small">
        {f.phone && <><dt>الهاتف</dt><dd><a href={`tel:${f.phone}`}>{f.phone}</a></dd></>}
        {f.address_ar && <><dt>العنوان</dt><dd>{f.address_ar}</dd></>}
        {f.governorate && <><dt>المحافظة</dt><dd>{f.governorate}</dd></>}
        {f.website && <><dt>الموقع</dt><dd><a href={f.website} target="_blank" rel="noopener noreferrer">{f.website}</a></dd></>}
        {f.notes_ar && <><dt>ملاحظة</dt><dd>{f.notes_ar}</dd></>}
      </dl>
      <p className="sources">آخر تحقق: {f.last_checked} — <SourceLink url={f.source_url} name="المصدر" /></p>
    </div>
  );
}

