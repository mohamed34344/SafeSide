import Link from "next/link";

export function ReviewBadge({ status, label }: { status?: string; label?: string | null }) {
  if (!status || status === "Verified") return <span className="badge badge-ok">✓ معتمد طبيًا</span>;
  return <span className="badge badge-warn" title={label || ""}>⚠ {label || "لم يُعتمد بعد"}</span>;
}

export function Loading({ text = "جارٍ التحميل..." }: { text?: string }) {
  return <p className="muted center" role="status" aria-live="polite">{text}</p>;
}

export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="callout callout-danger" role="alert">{error}</div>;
}

export function SourceLink({ url, name }: { url?: string | null; name?: string | null }) {
  if (!url) return null;
  return <a href={url} target="_blank" rel="noopener noreferrer">{name || new URL(url).hostname}</a>;
}

export function NeedSession() {
  return (
    <div className="narrow card center">
      <h2>ابدأ من صفحة الدخول</h2>
      <p className="muted">نحتاج بريدك الإلكتروني وعمرك وجنسك لتخصيص الأسئلة. لا نحفظ أي بيانات طبية بشكل دائم دون موافقتك.</p>
      <Link className="btn btn-primary" href="/start">إلى صفحة الدخول</Link>
    </div>
  );
}
