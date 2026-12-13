# مصادر صفحة الهبوط وملف PDF

الهوية: حبر داكن (#0c2329) وعاجي دافئ، خطوط ذهبية رفيعة، ولون مرجاني واحد للخلية المكتشفة مبكرًا.
الخطوط: Amiri للعناوين و Alexandria للنصوص (من @fontsource).

```bash
FS=../../frontend/node_modules/@fontsource
python build.py $FS                                   # -> SafeSide-landing.html (ملف واحد مستقل)
python build_pdf.py $FS SafeSide-overview.pdf         # يحتاج: pip install playwright && playwright install chromium
cp SafeSide-landing.html ../../frontend/public/landing.html   # نسخة المنصة على المسار /
```
