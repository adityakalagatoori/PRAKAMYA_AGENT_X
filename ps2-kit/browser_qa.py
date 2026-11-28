"""Browser QA for the local demo. Drives the real UI with Playwright (installed Chrome), records console
errors, failed requests and screenshots at three viewports. Writes benchmarks/final_browser_qa_report.md.

Requires the demo running (run_demo.ps1). Usage: python browser_qa.py
"""
import datetime as dt
import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "benchmarks", "browser_qa_screens")
REPORT = os.path.join(ROOT, "benchmarks", "final_browser_qa_report.md")
URL = "http://127.0.0.1:5173/"
VIEWPORTS = {"desktop_1920": (1920, 1080), "presentation_1440": (1440, 900), "laptop_1280": (1280, 720)}
PAGES = [("control", "Control centre"), ("room", "Live negotiation"), ("lab", "Buyer lab"),
         ("policy", "Policy & margin"), ("audit", "Audit & export")]


def main():
    os.makedirs(SHOTS, exist_ok=True)
    findings, rows = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for vp_name, (w, h) in VIEWPORTS.items():
            page = browser.new_page(viewport={"width": w, "height": h})
            console_errors, failed = [], []
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("requestfailed", lambda r: failed.append(f"{r.url} {r.failure}"))
            page.on("response", lambda r: failed.append(f"{r.status} {r.url}") if r.status >= 400 else None)
            page.goto(URL, wait_until="networkidle")
            for key, label in PAGES:
                page.get_by_role("button", name=label).click()
                page.wait_for_timeout(400)
                # horizontal overflow check (layout)
                overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
                shot = os.path.join(SHOTS, f"{vp_name}_{key}.png")
                page.screenshot(path=shot, full_page=False)
                rows.append((vp_name, label, "overflow" if overflow else "ok", len(console_errors), len(failed)))
            # exercise the real controls on the live room
            page.get_by_role("button", name="Live negotiation").click()
            page.get_by_role("button", name="Run negotiation").click()
            page.wait_for_selector("text=Round", timeout=15000)
            page.wait_for_timeout(300)
            page.screenshot(path=os.path.join(SHOTS, f"{vp_name}_room_run.png"))
            page.get_by_role("button", name="Replay").click()
            page.get_by_role("button", name="Buyer lab").click()
            page.get_by_role("button", name="Run 20 × fair").click()
            page.wait_for_selector("text=Deal rate", timeout=20000)
            page.screenshot(path=os.path.join(SHOTS, f"{vp_name}_lab_run.png"))
            if console_errors:
                findings.append((vp_name, "console errors", console_errors[:5]))
            if failed:
                findings.append((vp_name, "failed requests", failed[:5]))
            page.close()
        browser.close()

    now = dt.datetime.now().isoformat(timespec="minutes")
    lines = ["# Final browser QA report", "", f"Generated {now} by `ps2-kit/browser_qa.py` "
             "(Playwright, installed Google Chrome, headless). Screenshots are in `benchmarks/browser_qa_screens/`.", "",
             "| Viewport | Page | Layout | Console errors (cumulative) | Failed requests (cumulative) |",
             "|---|---|---|---|---|"]
    for vp, label, layout, ce, fr in rows:
        lines.append(f"| {vp} | {label} | {layout} | {ce} | {fr} |")
    lines += ["", "## Interactions exercised", "",
              "- Navigation between all five pages at three viewports.",
              "- Live negotiation: run the default scenario, then Replay.",
              "- Buyer lab: run a 20-negotiation batch for the fair persona.", ""]
    lines += ["## Findings", ""]
    if not findings:
        lines.append("No console errors or failed requests were recorded in these runs.")
    for vp, kind, items in findings:
        lines.append(f"- {vp}: {kind}")
        for it in items:
            lines.append(f"  - {it}")
    lines.append("")
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(f"wrote {REPORT}")
    bad = [r for r in rows if r[2] != "ok"] + findings
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
