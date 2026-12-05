"""Browser end-to-end test + accessibility audit (axe-core). Drives the real UI against the demo server.

Usage (from the repo root): python scripts/ui_e2e.py [--shots DIR]
Needs: playwright with chromium, and `npm ci` done in frontend/ (for axe-core).
"""
import re
import argparse
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
AXE = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
failures: list[str] = []


def server_python() -> str:
    """The app's own virtualenv (the browser driver may live in a different Python)."""
    for rel in (".venv/bin/python", ".venv/Scripts/python.exe"):
        if (ROOT / rel).exists():
            return str(ROOT / rel)
    return sys.executable


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def audit(page, name):
    page.add_script_tag(path=str(AXE))
    res = page.evaluate("""async () => {
      const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}});
      return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0,3).map(n => n.target.join(' '))}));
    }""")
    bad = [v for v in res if v["impact"] in ("serious", "critical")]
    minor = [v for v in res if v["impact"] not in ("serious", "critical")]
    print(f"  a11y {name}: {len(bad)} serious/critical, {len(minor)} minor")
    for v in bad + minor:
        print(f"     [{v['impact']}] {v['id']}: {v['help']} -> {v['nodes']}")
    if bad:
        failures.append(f"a11y {name}: " + ", ".join(v["id"] for v in bad))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots")
    args = ap.parse_args()
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as data:
        srv = subprocess.Popen([server_python(), "-m", "tests.demo_server", str(port), data], cwd=ROOT / "backend",
                               env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "backend")})
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + "/api/health", timeout=1)
                    break
                except Exception:
                    time.sleep(0.2)
            with sync_playwright() as p:
                br = p.chromium.launch()
                ctx = br.new_context(bypass_csp=True, viewport={"width": 1280, "height": 900}, device_scale_factor=1)
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

                def shot(n):
                    if shots:
                        page.screenshot(path=str(shots / f"{n}.png"))

                print("1. first-run setup")
                page.goto(base)
                expect(page.get_by_role("heading", name="Create your account")).to_be_visible()
                audit(page, "setup")
                page.get_by_label("Username").fill("alice")
                page.get_by_label("Password").fill("correct-horse-1")
                page.get_by_role("button", name="Create account").click()
                page.get_by_role("heading", name="Recent checks").wait_for()
                shot("desk")

                print("2. add a model and run the model check")
                page.get_by_role("link", name="Models", exact=True).click()
                page.get_by_role("button", name="Add a model provider").click()
                page.get_by_label("Kind").select_option("groq")
                expect(page.get_by_label("Base URL")).to_have_value("https://api.groq.com/openai/v1")
                expect(page.get_by_text("Get a key")).to_be_visible()
                page.get_by_label("Kind").select_option("omniroute")
                expect(page.get_by_text("relays your prompts to other companies")).to_be_visible()
                audit(page, "models-form")
                page.get_by_label("Kind").select_option("ollama")
                page.get_by_label("Model", exact=True).fill("fake-llm:1")
                page.get_by_role("button", name="Add provider").click()
                expect(page.get_by_role("button", name="Load list from provider")).to_be_visible()   # opens in edit mode
                page.get_by_role("button", name="Load list from provider").click()
                page.get_by_role("button", name="Save changes").click()
                expect(page.get_by_role("button", name="Check this model")).to_be_visible()
                page.get_by_role("button", name="Check this model").click()
                expect(page.get_by_text("Model check result")).to_be_visible(timeout=30000)
                audit(page, "models"); shot("models")

                print("3. project, idea, claims, novelty check, report")
                page.get_by_role("link", name="Projects", exact=True).click()
                page.get_by_label("Name").fill("Radar depth study")
                page.get_by_role("button", name="Create project").click()
                expect(page.get_by_role("heading", name="Radar depth study")).to_be_visible()
                page.get_by_label("Short title").fill("Radar guided depth")
                page.get_by_label("Describe the idea").fill("Estimate dense depth from a camera image guided by sparse radar returns, in heavy rain.")
                page.get_by_role("button", name="Save idea").click()
                expect(page.get_by_role("heading", name="Radar guided depth")).to_be_visible()
                page.get_by_role("button", name="Suggest claims with the model").click()
                expect(page.get_by_label("Claim 1 text")).to_have_value("radar guided depth estimation")
                expect(page.get_by_role("button", name="Save claims")).to_be_disabled()   # suggestions are already saved
                page.get_by_label("Claim 2 text").fill("evaluated in heavy rain at night")  # the user edits one
                page.get_by_role("button", name="Save claims").click()
                expect(page.get_by_role("button", name="Save claims")).to_be_disabled()
                audit(page, "idea"); shot("idea")
                page.get_by_role("button", name="Check novelty").click()
                expect(page.get_by_text("not proof of novelty")).to_be_visible(timeout=60000)
                expect(page.get_by_text("Verified in the abstract").first).to_be_visible()
                expect(page.get_by_text("could not be found in the paper text").first).to_be_visible()
                expect(page.get_by_text("Quotes dropped.")).to_be_visible()
                page.get_by_role("button", name="C1 · Method").click() if page.get_by_role("button", name="C1 · Method").count() else None
                audit(page, "report"); shot("report")

                print("3a. map view, who to cite, more export formats")
                page.get_by_role("button", name="Map", exact=True).click()
                expect(page.get_by_role("heading", name="Map of claims and closest papers")).to_be_visible()
                page.locator(".emap").scroll_into_view_if_needed()
                audit(page, "report-map"); shots and page.locator(".emap").screenshot(path=str(shots / "map.png"))
                page.get_by_role("button", name=re.compile("^Paper 1:")).click()
                page.get_by_role("button", name="Matrix", exact=True).click()
                expect(page.get_by_role("heading", name="Who to cite")).to_be_visible()
                expect(page.get_by_role("link", name=re.compile("Download .bib"))).to_be_visible()
                page.get_by_text("More formats").click()
                href = page.get_by_role("link", name=re.compile("Shareable web page")).get_attribute("href")
                html = page.request.get(base + href)
                if html.status != 200 or b"not proof of novelty" not in html.body():
                    failures.append("HTML export failed")
                page.keyboard.press("Escape")
                bib = page.request.get(base + page.get_by_role("link", name=re.compile("Download .bib")).get_attribute("href"))
                if bib.status != 200 or b"@" not in bib.body():
                    failures.append("BibTeX download failed")
                audit(page, "report-cite")

                print("3b. PDF link, version compare, re-check that reuses judgements")
                expect(page.get_by_role("link", name="Export PDF")).to_be_visible()
                href = page.get_by_role("link", name="Export PDF").get_attribute("href")
                pdf = page.request.get(base + href)
                if pdf.status != 200 or not pdf.body().startswith(b"%PDF-"):
                    failures.append(f"PDF export did not return a PDF (status {pdf.status})")
                page.get_by_role("link", name="Back to idea").click()
                page.get_by_role("textbox", name="Idea text").fill("Estimate dense depth from a camera image guided by sparse radar returns, in heavy rain and fog at night.")
                page.get_by_role("button", name="Save as new version").click()
                expect(page.get_by_role("heading", name="Compare versions")).to_be_visible()
                page.get_by_role("button", name="Show changes").click()
                expect(page.get_by_text("words added")).to_be_visible()
                expect(page.locator(".difftext ins").first).to_be_visible()
                audit(page, "diff"); shot("diff")
                page.get_by_label("Version", exact=True).select_option("1")
                expect(page.get_by_role("button", name="Re-check, only judge new papers")).to_be_visible()

                print("3c. onboarding wizard")
                page.goto(base + "/")
                expect(page.get_by_role("link", name="Take the 5-minute setup")).to_be_visible()
                page.get_by_role("link", name="Take the 5-minute setup").click()
                expect(page.get_by_role("heading", name="This computer")).to_be_visible()
                audit(page, "wizard1")
                page.get_by_role("button", name="Next").click()
                expect(page.get_by_text("Model added")).to_be_visible()
                page.get_by_role("button", name="Next").click()
                page.get_by_role("button", name="Run the model check").click()
                expect(page.get_by_text("Model check result")).to_be_visible(timeout=30000)
                audit(page, "wizard3"); shot("wizard")
                page.get_by_role("button", name="Next").click()
                page.get_by_role("button", name="Create the sample and open it").click()
                expect(page.get_by_role("heading", name="Sample: thermal cameras for crack detection")).to_be_visible()
                page.goto(base + "/")
                expect(page.get_by_role("heading", name=re.compile("already out there"))).to_be_visible()
                page.get_by_role("heading", name="Recent checks").wait_for()
                if page.get_by_role("link", name="Take the 5-minute setup").count():
                    failures.append("onboarding banner still shown after finishing the wizard")

                print("4. guided solver run")
                page.goto(base + "/projects")
                page.get_by_role("link", name="Radar depth study").click()
                page.get_by_role("link", name="Runs").click()
                page.get_by_label("Describe the problem").fill("Estimate depth from radar and a camera in bad weather.")
                page.get_by_role("button", name="Start", exact=True).click()
                expect(page.get_by_text("Next step: Break the problem")).to_be_visible()
                for _ in range(3):
                    page.get_by_role("button", name="Approve and run this step").click()
                    expect(page.get_by_role("heading", name="Results so far")).to_be_visible()
                    page.wait_for_function("() => !document.body.innerText.includes('Running')", timeout=30000)
                expect(page.get_by_text("Next step: Write a baseline")).to_be_visible(timeout=30000)
                expect(page.get_by_text("Verified in the abstract of").first).to_be_visible()
                audit(page, "run"); shot("run")

                print("4a. merge ideas")
                page.get_by_role("link", name="Ideas", exact=True).first.click()
                page.get_by_label("Short title").fill("Second idea")
                page.get_by_label("Describe the idea").fill("Use event cameras with radar to estimate depth in the dark.")
                page.get_by_role("button", name="Save idea").click()
                page.get_by_role("link", name="Ideas", exact=True).first.click()
                page.get_by_text("Tick two or more ideas").wait_for()
                for cb in page.locator("input[type=checkbox]").all()[:2]:
                    cb.check()
                page.get_by_role("button", name="Merge ideas").click()
                expect(page.get_by_text("Open the merged idea")).to_be_visible()
                audit(page, "merge"); shot("merge")

                print("4b. build-your-own pipeline")
                page.go_back() if False else None
                page.get_by_role("link", name="Runs", exact=True).first.click()
                page.get_by_text("Build your own").click()
                page.get_by_role("button", name="Run in sandbox").click()          # needs a notebook: planner adds what it needs
                expect(page.locator("ol.flow li", has_text="Baseline notebook")).to_be_visible()
                page.get_by_role("button", name="Rank known approaches").click()   # removing a stage removes dependants
                expect(page.locator("ol.flow li", has_text="Baseline notebook")).to_have_count(0)
                audit(page, "planner"); shot("planner")
                page.get_by_text("Full pipeline").click()
                page.get_by_label("Describe the problem, field or goal").fill("Estimate depth from radar and a camera in bad weather.")
                page.get_by_role("button", name="Start", exact=True).click()
                expect(page.get_by_text("Next step: Break the problem")).to_be_visible()
                expect(page.get_by_role("link", name="Export run as Markdown")).to_have_count(0)

                print("4c. paper finder")
                page.goto(base + "/finder")
                page.get_by_label("Topic").fill("radar guided depth estimation")
                page.get_by_role("button", name="Find papers").click()
                expect(page.get_by_text("Radar Guided Depth").first).to_be_visible(timeout=60000)
                expect(page.get_by_text("not an official ranking").first).to_be_visible()
                page.get_by_role("button", name="Select shown").click()
                expect(page.get_by_role("link", name="Download .bib")).to_be_visible()
                audit(page, "finder"); shot("finder")

                print("4d. command palette")
                page.keyboard.press("Control+k")
                expect(page.get_by_role("dialog", name="Command palette")).to_be_visible()
                page.get_by_role("combobox", name="Search commands").fill("health")
                audit(page, "palette"); shot("palette")
                page.keyboard.press("Enter")
                expect(page.get_by_role("heading", name="Health check", exact=True)).to_be_visible()

                print("5. other pages")
                for path, heading in [("/sources", "Paper sources"), ("/settings", "Settings"), ("/health", "Health check")]:
                    page.goto(base + path)
                    expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
                    page.wait_for_timeout(400)
                    audit(page, path)
                shot("settings")

                print("6. dark mode and keyboard")
                page.goto(base + "/settings")
                page.get_by_label("Dark").check()
                expect(page.locator("html")).to_have_attribute("data-theme", "dark")
                page.wait_for_timeout(500)
                audit(page, "settings-dark"); shot("settings-dark")
                page.goto(base + "/")
                expect(page.get_by_role("heading", name=re.compile("already out there"))).to_be_visible()
                audit(page, "desk-dark"); shot("desk-dark")
                page.keyboard.press("Tab")
                focused = page.evaluate("document.activeElement.className")
                if "skip" not in focused:
                    failures.append(f"first Tab stop is not the skip link (got class={focused!r})")
                page.set_viewport_size({"width": 390, "height": 800})
                page.goto(base + "/")
                if page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
                    failures.append("horizontal scroll on a 390px-wide screen")
                shot("mobile")

                print("7. sign out and back in")
                page.set_viewport_size({"width": 1280, "height": 900})
                page.get_by_role("button", name="Sign out").click()
                expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
                expect(page.get_by_role("button", name="Create account")).to_have_count(0)      # closed after the first account
                page.get_by_text("No account, or forgot your password?").click()
                expect(page.get_by_text("priorscope reset-password")).to_be_visible()
                audit(page, "signin-help"); shot("signin")
                page.get_by_label("Username").fill("alice")
                page.get_by_label("Password").fill("wrong-password-1")
                page.get_by_role("button", name="Sign in").click()
                expect(page.get_by_text("Wrong username or password.")).to_be_visible()
                if errors:
                    real = [e for e in errors if "401" not in e and "409" not in e]
                    if real:
                        failures.append("browser console errors: " + "; ".join(real[:3]))
                br.close()
        finally:
            srv.terminate()
            srv.wait(timeout=10)
    print("\nFAILED:\n  " + "\n  ".join(failures) if failures else "\nUI end-to-end: all steps passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
