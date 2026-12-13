"""E2E walkthrough: entry -> assessment (breast lump scenario) -> result; library; doctor/admin panels. Desktop + mobile screenshots."""
import os
import sys, re
from playwright.sync_api import sync_playwright
BASE = os.environ.get("BASE_URL", "http://localhost:3000")
import os
OUT = os.environ.get("SHOTS_DIR", "shots"); os.makedirs(OUT, exist_ok=True)

def answer_current(page, choices):
    title = page.locator("h2#q-title").inner_text()
    return title

def run(viewport, tag):
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport=viewport, locale="ar-EG")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(BASE + "/start")
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_01_entry.png", full_page=True)
        page.fill("input[type=email]", "test@example.com")
        page.fill("input[type=number]", "42")
        page.get_by_role("button", name="أنثى").click()
        page.locator("label.check input").first.check()
        page.get_by_role("button", name="دخول").click()
        page.wait_for_url("**/home")
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_02_home.png", full_page=True)
        page.get_by_role("button", name="القائمة").click()
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_03_menu.png")
        page.keyboard.press("Escape")
        page.goto(BASE + "/assessment")
        page.wait_for_selector("h2#q-title")
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_04_q_anatomy.png", full_page=True)
        script = {"الثدي أو الحلمة": "نعم", "ما الذي لاحظته": "كتلة أو سماكة في الثدي", "ما الأعراض التي تعاني": "لا أعاني من أعراض حاليًا"}
        steps = 0
        shot_complaints = False
        while steps < 60:
            steps += 1
            if page.url.endswith("/result"):
                break
            if page.get_by_role("alertdialog").count():
                page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_06_alert.png", full_page=True)
                page.get_by_role("button", name=re.compile("فهمت")).click()
                continue
            page.wait_for_selector("h2#q-title", timeout=8000)
            t = page.locator("h2#q-title").inner_text()
            if "ما الأعراض" in t and not shot_complaints:
                page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_05_complaints.png", full_page=True); shot_complaints = True
            choice = next((v for k, v in script.items() if k in t), None)
            opts = page.locator(".opt")
            if "منذ متى" in t:
                choice = "من 3 أسابيع إلى 3 أشهر"
            if "يتغير حجمها" in t:
                choice = "تكبر"
            if opts.count():
                if choice:
                    page.locator(".opt", has_text=choice).first.click()
                else:
                    none = page.locator(".opt", has_text=re.compile("لا شيء|لا أحد|^لا$"))
                    (none.first if none.count() else opts.first).click()
            elif page.locator("textarea").count():
                pass
            else:
                page.locator("input[type=number]").fill("60")
            btn = page.get_by_role("button", name=re.compile("التالي|تخطي"))
            if page.get_by_role("button", name="تخطي").count():
                page.get_by_role("button", name="تخطي").click()
            else:
                page.get_by_role("button", name=re.compile("التالي")).click()
            page.wait_for_timeout(250)
        page.wait_for_selector("text=مستوى الاهتمام المطلوب", timeout=10000)
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_07_result.png", full_page=True)
        page.goto(BASE + "/library/breast")
        page.wait_for_selector("text=الأعراض المميزة")
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_08_library_breast.png", full_page=True)
        page.goto(BASE + "/egypt"); page.wait_for_selector(".sym")
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_09_egypt.png", full_page=True)
        page.goto(BASE + "/assistant"); page.fill("input[aria-label='سؤالك']", "ما أعراض سرطان القولون؟"); page.get_by_role("button", name="إرسال").click()
        page.wait_for_selector(".bubble.bot:not(.muted)", timeout=15000)
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_10_assistant.png", full_page=True)
        page.goto(BASE + "/account"); page.fill("input[type=email]", os.environ.get("ADMIN_EMAIL", "admin@safeside.local")); page.fill("input[type=password]", os.environ.get("ADMIN_PASSWORD", ""))
        page.get_by_role("button", name="دخول").click(); page.wait_for_url("**/admin"); page.wait_for_selector("text=إجمالي الأدلة")
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_11_admin.png", full_page=True)
        page.goto(BASE + "/doctor"); page.wait_for_selector("table")
        page.wait_for_timeout(900); page.screenshot(path=f"{OUT}/{tag}_12_doctor.png", full_page=False)
        print(tag, "steps", steps, "console errors:", errors[:5])
        b.close()

run({"width": 1280, "height": 860}, "desktop")
run({"width": 390, "height": 844}, "mobile")
