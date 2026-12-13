import "./globals.css";
import type { Metadata, Viewport } from "next";
import Header from "@/components/Header";

export const metadata: Metadata = {
  title: "SafeSide — التقييم الصحي المبدئي والتوعية بالسرطان",
  description: "افهم أعراضك واعرف الخطوة الطبية المناسبة، مع مكتبة توعية ووقاية من السرطان مبنية على مصادر طبية موثوقة.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0e5a5f" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ar" dir="rtl">
      <body>
        <Header />
        <main id="main">{children}</main>
        <footer className="footer">
          <div className="container">
            SafeSide أداة توعية وتوجيه مبدئي وليست تشخيصًا طبيًا ولا بديلًا عن الطبيب. في الحالات الطارئة اتصل بالإسعاف <strong>123</strong>.
          </div>
        </footer>
      </body>
    </html>
  );
}
