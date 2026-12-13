"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox } from "@/components/ui";

export default function Contact() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (sent) return <div className="narrow card callout callout-ok">وصلتنا رسالتك، شكرًا لك.</div>;
  return (
    <div className="narrow">
      <h1>تواصل معنا</h1>
      <form className="card" onSubmit={async (e) => {
        e.preventDefault(); setError(null);
        try { await api.post("/api/contact", { name: name || null, email: email || null, message }); setSent(true); } catch (err: any) { setError(err.message); }
      }}>
        <label className="field"><span>الاسم (اختياري)</span><input type="text" value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field"><span>البريد الإلكتروني (اختياري، للرد عليك)</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label className="field"><span>رسالتك</span><textarea value={message} onChange={(e) => setMessage(e.target.value)} required minLength={5} /></label>
        <p className="small muted">لا تكتب بيانات طبية حساسة هنا. للاستشارات الطبية راجع طبيبًا، وفي الطوارئ اتصل بـ 123.</p>
        <ErrorBox error={error} />
        <button className="btn btn-primary" disabled={message.length < 5}>إرسال</button>
      </form>
    </div>
  );
}
