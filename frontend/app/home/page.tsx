import Link from "next/link";
import Cells from "@/components/Cells";

const I = {
  assess: <svg viewBox="0 0 56 56" fill="none" stroke="currentColor" strokeWidth="1.3"><circle cx="28" cy="28" r="26" stroke="#c6a26a" /><circle cx="28" cy="28" r="16" /><circle cx="28" cy="28" r="7" /><circle cx="34" cy="22" r="4" fill="#e2725b" stroke="none" /></svg>,
  library: <svg viewBox="0 0 56 56" fill="none" stroke="currentColor" strokeWidth="1.3"><path d="M28 14c-7-5-16-5-22-3v33c6-2 15-2 22 3 7-5 16-5 22-3V11c-6-2-15-2-22 3z" /><path d="M28 14v33" stroke="#c6a26a" /><circle cx="17" cy="35" r="3.5" fill="#e2725b" stroke="none" /></svg>,
  chat: <svg viewBox="0 0 44 44" fill="none" stroke="currentColor" strokeWidth="1.3"><path d="M7 10h30v20H19l-8 6v-6H7z" /><circle cx="28" cy="20" r="1.4" fill="#e2725b" stroke="none" /></svg>,
  pin: <svg viewBox="0 0 44 44" fill="none" stroke="currentColor" strokeWidth="1.3"><path d="M22 39s-12-11-12-21a12 12 0 0124 0c0 10-12 21-12 21z" /><circle cx="22" cy="18" r="4" fill="#e2725b" stroke="none" /></svg>,
  refs: <svg viewBox="0 0 44 44" fill="none" stroke="currentColor" strokeWidth="1.3"><rect x="8" y="5" width="28" height="34" rx="3" /><path d="M14 14h16M14 21h16M14 28h9" /><circle cx="31" cy="31" r="4" fill="#e2725b" stroke="none" /></svg>,
};

export default function Home() {
  return (
    <div className="container stack">
      <section className="hero">
        <Cells />
        <span className="kicker">مرحبًا بك</span>
        <h1 style={{ marginTop: 10 }}>أهلاً بك في SafeSide</h1>
        <p>هدفنا مساعدتك على فهم الأعراض ومعرفة الخطوة الطبية المناسبة، بالإضافة إلى تزويدك بمعلومات حقيقية تساعدك على الوقاية.</p>
      </section>

      <div className="grid grid-2">
        <Link href="/assessment" className="card feature">
          <div className="icon">{I.assess}</div>
          <h2>اكتشف نفسك</h2>
          <p className="muted">ابدأ تقييمًا مبدئيًا لأعراضك باستخدام أسئلة طبية مترابطة تتغير حسب إجاباتك.</p>
          <span className="btn btn-coral btn-sm">ابدأ التقييم ←</span>
        </Link>
        <Link href="/awareness" className="card feature">
          <div className="icon">{I.library}</div>
          <h2>اعرف واحمِ نفسك</h2>
          <p className="muted">اكتشف أنواع السرطان وطرق الوقاية والفحوصات الموصى بها حسب عمرك.</p>
          <span className="btn btn-ghost btn-sm">إلى التوعية والوقاية</span>
        </Link>
      </div>

      <div className="grid grid-3">
        <Link href="/assistant" className="card feature">
          <div className="icon" style={{ width: 40, height: 40 }}>{I.chat}</div>
          <h3>المساعد الذكي</h3>
          <p className="muted small">اسأل عن مصطلح أو عرض أو نتيجة تقييمك، بإجابات مدعومة بمصادر.</p>
        </Link>
        <Link href="/egypt" className="card feature">
          <div className="icon" style={{ width: 40, height: 40 }}>{I.pin}</div>
          <h3>أماكن الرعاية في مصر</h3>
          <p className="muted small">مراكز الفحص المبكر والأورام والخطوط الساخنة الموثقة.</p>
        </Link>
        <Link href="/references" className="card feature">
          <div className="icon" style={{ width: 40, height: 40 }}>{I.refs}</div>
          <h3>المراجع الطبية</h3>
          <p className="muted small">كل معلومة في المنصة مرتبطة بمصدرها وحالة مراجعتها.</p>
        </Link>
      </div>

      <div className="callout callout-danger">
        <strong>في حالة الطوارئ</strong> (ألم شديد في الصدر، صعوبة شديدة في التنفس، قيء دموي، نزيف لا يتوقف، ضعف مفاجئ في جانب من الجسم):
        اتصل بالإسعاف <strong>123</strong> فورًا.
      </div>
    </div>
  );
}
