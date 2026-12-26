"""Optional isolated UI smoke test. Run with Playwright and Edge, no model or inbox needed."""
from datetime import date, timedelta
from pathlib import Path
import socket
import sys
import tempfile
from threading import Thread

import pymupdf
import uvicorn
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reviewdesk.app import create_app


def document():
    with pymupdf.open() as pdf:
        for n in range(1, 5):
            page = pdf.new_page(width=595, height=805)
            page.insert_text((54, 50), "CELL SCIENCE   /   RESEARCH ARTICLE                                       LAB NOTES    0" + str(n),
                             fontsize=10, color=(.1, .23, .48))
            page.draw_line((54, 64), (541, 64), color=(.45, .53, .65))
            page.insert_text((54, 112), ["Pressure mapping in porous electrodes", "Cell preparation and cycling",
                                           "Reference measurements", "Discussion"][n-1], fontname="tibo", fontsize=23)
            page.insert_text((54, 145), "A. Vale, L. Chen and M. Taylor    /    Institute for Materials Methods",
                             fontname="tiit", fontsize=12)
            page.insert_text((54, 202), "Experimental design", fontname="tibo", fontsize=15)
            text = ("We evaluated the effect of stack pressure on the response of porous electrodes. "
                    "All specimens were cut from the same sheet. Each fixture was held at a fixed "
                    "temperature during the test. " + ("Capacity retention was evaluated after 200 cycles. " if n in (2, 4) else "") +
                    "Cells were assigned to three groups. Before starting each run, the initial "
                    "thickness was measured at three locations along the strip.")
            page.insert_textbox((54, 220, 539, 410), text, fontname="tiro", fontsize=13, lineheight=1.45)
            page.insert_text((54, 391), "Control conditions", fontname="tibo", fontsize=15)
            page.insert_textbox((54, 412, 539, 650), "The reference group was assembled from the same batch. "
                                "We used independent samples at each load. The data shown represent the "
                                "mean value of five replicate measurements.", fontname="tiro", fontsize=13, lineheight=1.45)
        return pdf.tobytes()


def seed(desk, data):
    def create(index, title, days, journal, status="reviewing", reply=None):
        fields = dict(title=title, journal=journal, manuscript_number=f"DEMO-{index:03d}", status=status)
        if days is not None:
            fields["due_date"] = (date.today() + timedelta(days=days)).isoformat()
        if reply is not None:
            fields["reply_due_date"] = (date.today() + timedelta(days=reply)).isoformat()
        doc = desk.library.create_manuscript(fields, [("Manuscript.pdf", data)] if index == 1 else
                                            [(f"Study-{index}.txt", b"Synthetic sample text.")])
        return doc
    paper = create(1, "Pressure mapping in porous electrodes", 2, "Cell Science")
    fid = paper["files"][0]["id"]
    desk.library.save_reading_page(fid, 2)
    desk.library.add_annotation(paper["id"], dict(file_id=fid, page=2, severity="major",
                               comment="请核对三组样品的分配方式，并给出每组独立重复数。"))
    a = create(2, "低温循环下锂离子电池的容量衰减与析锂行为", 0, "储能材料研究")
    desk.state.add_artifact(a["id"], None, "review", "简体中文",
                            {"markdown": "## 给作者的意见\n\n请补充每组独立电芯的数量及分组依据。\n\n"
                             "图 3 的误差线表示标准差还是标准误？请在图注中说明。\n\n"
                             "## 给编辑的保密意见\n\n**处理建议** · 大修\n\n需补充关键对照。"})
    invite = desk.library.create_manuscript(dict(title="Thermal stability of composite electrolytes",
                  journal="Materials Letters", manuscript_number="DEMO-003", status="inbox",
                  reply_due_date=str(date.today() - timedelta(days=1)), due_date=str(date.today() + timedelta(days=13))),
                  [("invite.eml", b"Subject: Invitation to review\n\nPlease respond.")])
    create(4, "Interface reconstruction in layered oxide cathodes", 5, "Electrode Research", "inbox")
    create(5, "固态电池界面接触演变的原位测量", 11, "材料与力学")
    create(6, "A long-term study of polymer networks", None, "Polymer Lab", "inbox")
    create(7, "Completed case", -6, "Closed", "submitted")
    return paper, a, invite


def run(out):
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock, sync_playwright() as pw:
        sock.bind(("127.0.0.1", 0))
        app = create_app(Path(folder) / "db", workspace_profile=Path(folder) / "profile", start_mail=False)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(channel="msedge", headless=True, args=["--disable-background-networking"])
            page = browser.new_page(viewport={"width": 1366, "height": 830}, locale="zh-CN", color_scheme="light")
            # Keep the host clipboard untouched even when testing the copy controls.
            page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>window.copyTest=text}})")
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("response", lambda r: errors.append(str(r.status) + " " + r.url) if r.status >= 400 else None)
            def snap(name):
                page.wait_for_timeout(200)
                page.screenshot(path=out / (name + ".png"))
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                print(name, "overflow:", overflow, "errors:", errors, flush=True)
                assert overflow <= 1 and not errors
            def goto(route):
                page.goto(base + "#" + route)
                page.wait_for_selector("main[data-route=" + route.split("/")[0].split("?")[0] + "][aria-busy=false]")
            goto("overview")
            snap("welcome")
            pdf = document()
            paper, report, invite = seed(app.state.desk, pdf)
            page.reload()
            page.wait_for_selector(".desk-row")
            snap("overview")
            page.locator('[data-value="overdue"]').click()
            assert page.locator(".desk-row").count() == 1
            page.locator('[data-value="open"]').click()
            page.locator('[data-action="calendar-next"]').click()
            assert page.locator(".agenda-title").is_visible()
            page.locator('[data-action="calendar-today"]').click()
            goto("library")
            page.fill("#library-search", "Cell DEMO-001")
            assert page.locator(".desk-row").count() == 1
            page.click('[data-action="reset-library"]')
            assert page.locator(".desk-row").count() == 7
            snap("library")
            goto("deadlines")
            snap("deadlines")
            goto("manuscript/" + paper["id"] + "/pdf")
            page.wait_for_selector("#page-number")
            assert page.input_value("#page-number") == "2"
            page.keyboard.press("Control+f")
            page.fill("#pdf-find input", "capacity retention")
            page.keyboard.press("Enter")
            page.wait_for_selector(".find-highlight")
            assert "2 页命中" in page.inner_text(".find-count")
            snap("find")
            page.keyboard.press("Enter")
            page.wait_for_selector('[data-page="4"] .find-highlight')
            page.click('[data-action="find-close"]')
            goto("overview")
            page.wait_for_selector(".desk-row")
            goto("manuscript/" + paper["id"] + "/pdf")
            assert page.input_value("#page-number") == "4"
            goto("manuscript/" + report["id"] + "/report")
            page.wait_for_selector("#report-form")
            assert not page.locator(".review-board").count()
            snap("editor")
            page.click(".report-tools summary")
            assert page.locator(".report-tools [data-action=create-report]").is_visible()
            page.keyboard.press("Escape")
            page.locator('[data-action="review-handoff"]').first.click()
            page.wait_for_selector("#handoff-author")
            assert "分组依据" in page.input_value("#handoff-author")
            assert "大修" not in page.input_value("#handoff-author")
            assert not page.is_visible("#handoff-editor")
            snap("handoff")
            page.click("#handoff-copy-author")
            assert page.evaluate("window.copyTest") == page.input_value("#handoff-author")
            page.click("#handoff-reveal")
            assert "大修" in page.input_value("#handoff-editor")
            page.click("#handoff-copy-editor")
            assert "大修" in page.evaluate("window.copyTest")
            page.keyboard.press("Escape")
            original = page.input_value("#report-markdown")
            page.fill("#report-markdown", original + "\n尚未确认对照组条件。")
            expect(page.locator("#report-draft-status")).to_contain_text("已在本机暂存")
            goto("overview")
            page.wait_for_selector(".recovery-link")
            page.reload()
            page.click(".recovery-link")
            page.click(".work-action")
            page.click("[data-action=report-recover]")
            page.wait_for_selector("#recovery-form [type=submit]:enabled")
            snap("recovery")
            page.click("#recovery-form [type=submit]")
            expect(page.locator("#artifact-select option")).to_have_count(2)
            assert "对照组条件" in page.input_value("#report-markdown")
            goto("overview")
            page.click("#import-top")
            page.set_input_files("#upload-input", {"name": "Renamed.pdf", "mimeType":"application/pdf", "buffer":pdf})
            page.click("#import-local")
            page.wait_for_selector("#import-target")
            snap("duplicate")
            page.locator('#import-target input[name="import_choice"]').first.check()
            page.click("#import-local")
            page.wait_for_selector("main[data-route=manuscript][aria-busy=false]")
            assert len(app.state.desk.library.list_manuscripts()) == 7
            assert len(app.state.desk.library.get_manuscript(paper["id"])["files"]) == 1
            goto("settings")
            snap("settings")
            page.emulate_media(color_scheme="dark")
            page.set_viewport_size({"width": 1024, "height": 700})
            goto("overview")
            snap("dark")
            page.set_viewport_size({"width": 390, "height": 820})
            for section in ["overview", "library", "deadlines", "settings", "manuscript/" + paper["id"] + "/pdf",
                            "manuscript/" + report["id"] + "/report"]:
                goto(section)
                snap("narrow-" + section.split("/")[-1])
            browser.close()
        finally:
            server.should_exit = True
            thread.join(6)


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist/ui-check"))
