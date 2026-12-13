"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, SourceLink } from "@/components/ui";

type Msg = { role: "user" | "assistant"; content: string; sources?: any[]; notice?: string | null; mode?: string };

const SUGGESTIONS = ["ما الفرق بين الورم الحميد والخبيث؟", "ما معنى تحليل FIT؟", "ما أعراض سرطان القولون؟", "متى أبدأ فحص الماموجرام؟"];

function Chat() {
  const params = useSearchParams();
  const assessment = params.get("assessment");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { api.get("/api/assistant/status").then(setStatus).catch(() => {}); }, []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  async function send(content: string) {
    if (!content.trim()) return;
    const next: Msg[] = [...msgs, { role: "user", content }];
    setMsgs(next); setText(""); setBusy(true); setError(null);
    try {
      const r = await api.post("/api/assistant/chat", {
        messages: next.map(({ role, content }) => ({ role, content })), assessment_id: assessment || undefined,
      });
      setMsgs([...next, { role: "assistant", content: r.answer, sources: r.sources, notice: r.web_notice_ar, mode: r.mode }]);
    } catch (e: any) { setError(e.message); }
    setBusy(false);
  }

  return (
    <div className="narrow stack">
      <h1>المساعد الذكي</h1>
      <p className="muted small">
        يشرح المصطلحات والأسئلة ونتيجة تقييمك، ويعتمد على المعلومات المعتمدة في قاعدة بيانات المنصة
        {status?.web_search ? " وعلى مواقع طبية موثوقة فقط عند الحاجة" : ""}. لا يقدم تشخيصًا.
        {status && !status.llm && " (يعمل الآن بوضع البحث في قاعدة البيانات فقط.)"}
      </p>
      {assessment && <div className="callout callout-info small">المساعد يرى ملخص نتيجة تقييمك الحالي ليشرحها لك.</div>}
      <div className="card chat" aria-live="polite">
        {msgs.length === 0 && (
          <div className="row">{SUGGESTIONS.map((s) => <button key={s} className="btn btn-ghost btn-sm" onClick={() => send(s)}>{s}</button>)}</div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={`bubble ${m.role === "user" ? "user" : "bot"}`}>
            {m.mode === "emergency" && <strong>⚠ </strong>}{m.content}
            {m.notice && <div className="callout callout-warn small" style={{ marginTop: 8 }}>{m.notice}</div>}
            {m.sources && m.sources.length > 0 && (
              <ul className="sources" style={{ marginTop: 8 }}>
                {m.sources.map((s) => (
                  <li key={s.id}>[{s.id}] {s.url ? <SourceLink url={s.url} name={s.title} /> : s.title} {!s.verified && <span className="badge badge-warn">غير معتمد بعد</span>}</li>
                ))}
              </ul>
            )}
          </div>
        ))}
        {busy && <div className="bubble bot muted">يكتب...</div>}
        <div ref={end} />
      </div>
      <ErrorBox error={error} />
      <form className="row" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <input type="text" value={text} onChange={(e) => setText(e.target.value)} placeholder="اكتب سؤالك..." aria-label="سؤالك" style={{ flex: 1 }} maxLength={2000} />
        <button className="btn btn-primary" disabled={busy || !text.trim()}>إرسال</button>
      </form>
    </div>
  );
}

export default function AssistantPage() {
  return <Suspense><Chat /></Suspense>;
}
