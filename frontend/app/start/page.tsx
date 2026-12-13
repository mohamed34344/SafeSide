"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox } from "@/components/ui";

export default function Entry() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [age, setAge] = useState("");
  const [sex, setSex] = useState<"" | "male" | "female">("");
  const [accept, setAccept] = useState(false);
  const [guardian, setGuardian] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const n = Number(age);
  const minor = age !== "" && n >= 13 && n < 18;
  const tooYoung = age !== "" && n <= 12;
  const valid = /\S+@\S+\.\S+/.test(email) && n >= 13 && n <= 120 && sex && accept && (!minor || guardian);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.post("/api/session/start", { email, age: n, sex, accept_processing: accept, guardian_consent: guardian });
      router.push("/home");
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="narrow">
      <div className="center" style={{ marginBottom: 20 }}>
        <span className="kicker" style={{ color: "var(--gold)" }}>الخطوة الأولى</span>
        <h1 style={{ marginTop: 8 }}>مرحبًا بك في SafeSide</h1>
        <p className="muted">ثلاث معلومات بسيطة لنخصص لك الأسئلة والمحتوى.</p>
      </div>
      <form className="card" onSubmit={submit} noValidate>
        <label className="field">
          <span>البريد الإلكتروني</span>
          <input type="email" inputMode="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <div className="grid grid-2">
          <label className="field">
            <span>العمر</span>
            <input type="number" inputMode="numeric" min={13} max={120} value={age} onChange={(e) => setAge(e.target.value)} required
                   aria-describedby="age-help" />
          </label>
          <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend style={{ fontWeight: 600, marginBottom: 6 }}>الجنس</legend>
            <div className="row">
              {([["female", "أنثى"], ["male", "ذكر"]] as const).map(([v, l]) => (
                <button type="button" key={v} className="opt" style={{ flex: 1 }} aria-pressed={sex === v} onClick={() => setSex(v)}>
                  <span className="box round">{sex === v ? "✓" : ""}</span>{l}
                </button>
              ))}
            </div>
          </fieldset>
        </div>
        <p id="age-help" className="small muted">
          يجب أن يكون عمرك أكبر من 12 عامًا. سنسألك داخل التقييم عن الأعضاء التشريحية الموجودة لديك، حتى لا نستبعد أمراضًا قد تخصك.
        </p>
        {tooYoung && <div className="callout callout-warn">عذرًا، استخدام SafeSide متاح لمن هم أكبر من 12 عامًا.</div>}

        <div className="callout callout-info" style={{ margin: "14px 0" }}>
          <h3>كيف نتعامل مع بياناتك؟</h3>
          <ul style={{ margin: 0, paddingInlineStart: 20 }}>
            <li><strong>داخل الجلسة فقط (الافتراضي):</strong> نستخدم إجاباتك لإجراء التقييم الآن، وتُحذف تلقائيًا بعد ساعتين أو فور اختيارك عدم الحفظ.</li>
            <li><strong>الحفظ بعد موافقتك:</strong> في نهاية التقييم نسألك إن كنت تريد حفظ النتيجة. لا نحفظ شيئًا بدون «نعم» صريحة منك.</li>
            <li><strong>حساب دائم:</strong> يُنشأ فقط إذا اخترت الحفظ، ويمكنك حذفه وكل بياناته في أي وقت.</li>
          </ul>
          <p className="small" style={{ margin: "8px 0 0" }}>كتابة بريدك الإلكتروني هنا ليست موافقة على حفظ بياناتك الطبية.</p>
        </div>

        <label className="check">
          <input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
          <span>أوافق على استخدام إجاباتي داخل هذه الجلسة فقط لإجراء التقييم المبدئي. <a href="/privacy" target="_blank">سياسة الخصوصية</a></span>
        </label>
        {minor && (
          <label className="check">
            <input type="checkbox" checked={guardian} onChange={(e) => setGuardian(e.target.checked)} />
            <span>عمري أقل من 18 عامًا، وولي أمري موافق على استخدامي للتقييم ومطّلع عليه.</span>
          </label>
        )}
        <ErrorBox error={error} />
        <button className="btn btn-coral btn-block" style={{ marginTop: 12 }} disabled={!valid || busy}>
          {busy ? "جارٍ الدخول..." : "دخول"}
        </button>
        <p className="small muted center" style={{ marginTop: 12 }}>
          لديك حساب؟ <a href="/account">سجّل الدخول لعرض سجلك</a>
        </p>
      </form>
    </div>
  );
}
