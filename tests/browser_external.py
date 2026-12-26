"""Capture a local, synthetic external-review workflow with Playwright and Edge."""
import json
from pathlib import Path
import socket
import sys
import tempfile
from threading import Thread

import pymupdf
import uvicorn
from playwright.sync_api import expect, sync_playwright

from browser_workflow import create_app, document


def sample():
    # This sentence is unique to page 2. Deliberately mislabel it in the report.
    quote = "Cells were cycled under three levels of stack pressure."
    with pymupdf.open(stream=document(), filetype="pdf") as pdf:
        page = pdf[1]
        page.insert_text((54, 536), "Cycling protocol", fontname="tibo", fontsize=15)
        page.insert_textbox((54, 555, 539, 720), quote + " Each cell was charged to the same cut-off "
                            "voltage. The resulting capacity was normalized to that of the first cycle.",
                            fontname="tiro", fontsize=13, lineheight=1.45)
        data = pdf.tobytes()

    report = {
        "summary_zh": "稿件研究堆叠压力对多孔电极循环表现的影响。建议补充压力控制细节与重复测量的统计方法，便于复现实验。",
        "summary_en": "The study examines how stack pressure affects cycling. Details on pressure control and replicate statistics would improve reproducibility.",
        "overview": [
            {"title": "研究设计", "zh": "同批次取样有助于控制材料差异。", "pages": [1]},
            {"title": "结果与证据", "zh": "请结合组内离散程度讨论不同压力下的差异。", "pages": [2, 3]},
        ],
        "recommendation": "major_revision",
        "decision_reason_zh": "建议核对压力控制记录后再评估结论。",
        "issues": [
            {"page": 3, "quote": quote, "severity": "major", "category": "实验设计",
             "comment_zh": "三个压力水平的设定值及控制精度尚不清楚。",
             "comment_en": "The three pressure levels and their tolerances are unclear.",
             "request_zh": "请列出各组压力值并说明循环中的压力监测方法。",
             "request_en": "Report the pressure in each group and explain how it was monitored."},
            {"page": 3, "quote": "The data shown represent the mean value of five replicate measurements.",
             "severity": "major", "category": "统计分析",
             "comment_zh": "五次重复测量是否来自独立电芯？请说明统计单位。"},
            {"page": 4, "severity": "minor", "category": "讨论",
             "comment_zh": "建议在讨论中说明结果适用的压力范围。"},
        ],
    }
    return data, report


def exercise(page, base, paper, out, report):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
    page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>window.copyTest=text}})")
    page.set_default_timeout(8000)
    find = page.locator

    def capture(name):
        page.mouse.move(1, 1)
        find("#toast").wait_for(state="hidden")
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1
        assert not errors, errors
        page.screenshot(path=out / (name + ".png"))
        print(name, flush=True)

    url = base + "#manuscript/" + paper["id"] + "/report"
    page.goto(url)
    find('[data-action="external-review"]').first.click()
    find("#ext-prompt-tab").click()
    expect(find("#ext-copy")).to_be_enabled()
    capture("38-external-prompt")
    find("#ext-copy").click()
    prompt = find("#ext-prompt").input_value()
    assert "summary_zh" in prompt and paper["title"] not in prompt
    assert page.evaluate("window.copyTest") == prompt

    find("#ext-input-tab").click()
    expect(find("#ext-mode")).to_have_value("local")
    expect(find("#ext-file")).to_have_value(paper["files"][0]["id"])
    find("#ext-source").fill("示例模型")
    find("#ext-text").fill(json.dumps(report, ensure_ascii=False, indent=2))
    find("#ext-preview").click()
    expect(find("#ext-stats")).to_contain_text("原句匹配 2 条 · 页内标记 2 条 · 待核查 1 条")
    first = find(".ext-issue").first
    expect(first.locator(".status")).to_contain_text("原标第 3 页")
    expect(first.locator("[name=page]")).to_have_value("2")
    expect(find("#ext-overview-count")).to_have_text("2")
    expect(find("#ext-private [name=decision_reason_zh]")).to_have_value(report["decision_reason_zh"])
    capture("39-external-check")
    first.locator("[data-ext-page]").click()
    expect(first.locator(".ext-page img")).to_be_visible()
    expect(first.locator(".ext-page span").first).to_be_visible()
    find("#ext-save").click()

    evidence = find(".external-evidence")
    expect(evidence).to_contain_text("已定位 2 / 3 条")
    expect(evidence).to_contain_text(report["summary_zh"])
    expect(evidence).not_to_contain_text(report["decision_reason_zh"])
    assert report["issues"][0]["comment_zh"] in find("#report-markdown").input_value()
    page.set_viewport_size({"width": 1440, "height": 1210})
    capture("40-external-review")
    page.set_viewport_size({"width": 1440, "height": 980})
    with page.expect_download() as download:
        evidence.locator('a[href$="/annotated.pdf"]').click()
    with pymupdf.open(download.value.path(), filetype="pdf") as pdf:
        marks = [(p.number + 1, a.type[1], a.info["content"]) for p in pdf for a in p.annots()]
    assert [(n, kind) for n, kind, text in marks] == [(2, "Highlight"), (3, "Highlight")]
    assert all(report["decision_reason_zh"] not in text for _, _, text in marks)
    evidence.locator("[data-action=open-pdf]").click()
    expect(find("#page-number")).to_have_value("2")
    sheet = find('.reader-sheet[data-page="2"]')
    expect(sheet.locator(".reader-image")).to_be_visible()
    expect(sheet.locator(".overlay").first).to_be_in_viewport()
    capture("41-external-pdf")

    page.goto(url)
    evidence.locator("[data-action=external-relink]").click()
    seeded = json.loads(find("#ext-text").input_value())
    assert seeded["issues"][0]["quote"] == report["issues"][0]["quote"]
    assert "rects" not in seeded["issues"][0]
    find("#ext-preview").click()
    number = first.locator("[name=page]")
    expect(number).to_have_value("2")
    number.fill("1")
    expect(find("#ext-save")).to_be_disabled()
    find("#ext-recheck").click()
    expect(number).to_have_value("2")
    expect(find("#ext-save")).to_be_enabled()
    find("#ext-save").click()
    expect(find("#artifact-select option")).to_have_count(2)
    assert not errors, errors
    print("Re-linked as a separate version", flush=True)


def run(out):
    out.mkdir(exist_ok=True, parents=True)
    data, report = sample()
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock, sync_playwright() as pw:
        sock.bind(("127.0.0.1", 0))
        app = create_app(Path(folder) / "db", workspace_profile=Path(folder) / "profile", start_mail=False)
        fields = dict(title="Pressure mapping in porous electrodes", journal="Cell Science",
                      manuscript_number="DEMO-021", status="reviewing")
        paper = app.state.desk.library.create_manuscript(fields, [("Manuscript.pdf", data)])
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(channel="msedge", headless=True, args=["--disable-background-networking"])
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 980}, locale="zh-CN", color_scheme="light")
                exercise(page, base, paper, out, report)
            finally:
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
