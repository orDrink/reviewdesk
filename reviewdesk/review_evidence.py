"""Local arithmetic, bounded visual cross-checks and claim-level review safeguards."""
from collections import defaultdict
from decimal import Decimal
from statistics import stdev
import re
from time import monotonic

from . import local_ocr

ABSENCE = re.compile(r"未(?:提供|给出|列|报告|交代|标|呈现|说明|指明)|缺[失少乏]|没有|未见|"
                     r"\b(?:missing|omitted|lacks?|absent|without|no |not (?:show|specif|report|provid|stat)|does not (?:give|show|provide|report))", re.I)
FIGURE = re.compile(r"(?:\bfig(?:ure)?s?\.?|图)\s*([A-Z]?\d{1,3})", re.I)
IDENT = re.compile(r"\b[A-Za-z]{2,12}-\d{1,6}\b")
NUMBER = re.compile(r"^[−+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")


def table_facts(source):
    """Compare printed values only. The model must confirm units, definitions and membership."""
    rows, facts, series = defaultdict(list), [], defaultdict(list)
    for n, text in source.items():
        for line in text.splitlines():
            if len(line) > 600:
                continue
            ids = list(IDENT.finditer(line))
            for j, match in enumerate(ids):
                part = line[match.start():ids[j+1].start() if j+1 < len(ids) else None].strip()
                cells = re.split(r"[ \t]{2,}|\t", part)
                vals = [x for x in cells[1:] if NUMBER.fullmatch(x) and re.search(r"\.\d{3,}$", x)]
                if len(cells) < 4 or len(part) >= 180 or not vals:
                    continue
                precision = max(len(x.split(".")[-1]) for x in vals)
                values = [x for x in vals if len(x.split(".")[-1]) == precision]
                if len(values) == 1:
                    val = values[0].replace(",", "").replace("−", "-")
                    rows[match[0]].append((n, part, val))
                    series[n, match[0].rsplit("-", 1)[0], len(cells), cells.index(values[0]), precision].append(
                        (match[0], Decimal(val)))
        for part in re.split(r"(?im)^(?:Table|表)\s*[A-Z]?\d+\s*[:：.]", text)[1:]:
            if not part.strip():
                continue
            groups = defaultdict(list)
            for line in part.splitlines()[1:120]:
                cells = re.split(r" {2,}|\t+", line.strip())
                if len(cells) < 2 or len(cells[0]) > 64 or not NUMBER.fullmatch(cells[1]):
                    continue
                label = re.split(r"\s+[\[(@（]|(?<=\s)\d", cells[0])[0].strip()
                if len(label) >= 2 and re.search(r"[^\W\d_]", label):
                    groups[label].append(Decimal(cells[1].replace(",", "").replace("−", "-")))
            for label, values in groups.items():
                if (not 3 <= len(values) <= 60 or len(set(values)) < 2
                        or re.search(r"et al\b|等人", label, re.I)):
                    continue
                total = sum(values)
                facts.append({"type": "group", "page": n, "heading": part.splitlines()[0][:110],
                              "row_prefix": label, "column": 2, "n": len(values), "sum": str(total),
                              "mean": str(round(total / len(values), 5)),
                              "if_including_one_other_row": [
                                  {"prefix": key, "value": str(v[0]), "mean": str(round((total+v[0])/(len(values)+1), 5))}
                                  for key, v in groups.items() if len(v) == 1][:4]})
                if len(facts) >= 10:
                    break
    for (page, prefix, size, index, precision), records in series.items():
        if len(records) < 4 or len(set(code for code, _ in records)) != len(records):
            continue
        vals = [v for _, v in records]
        facts.append({"type":"id_series", "page":page, "prefix":prefix, "column":index+1,
                      "row_width":size, "n":len(vals), "mean":str(round(sum(vals)/len(vals), precision+3)),
                      "sample_sd":str(round(stdev(vals), precision+4)),
                      "scope":"Only matching rows on this page. Confirm group completeness and units."})
    comparisons = []
    for code, items in rows.items():
        if len(items) == 2 and items[0][0] != items[1][0] and Decimal(items[0][2].replace(",", "").replace("−","-")) != Decimal(items[1][2].replace(",", "").replace("−","-")):
            comparisons.append({"type": "join", "id": code, "rows": [{"page": p, "row": t} for p,t,_ in items]})
    return facts[:10]+comparisons[:12]


def guidance(genre):
    if genre == "review":
        return ("This is a review article. Evaluate the novelty and boundaries of its synthesis, selection of studies, "
                "comparability across architectures, operating conditions and denominators, transferability, trade-offs, "
                "and the design criteria that follow. Distinguish an intervention from a test platform. Prioritize "
                "cross-study issues over local reporting. Do not demand new experiments or systematic-review formalities.")
    return ("Check controls, time-matched alternatives, exposure and selection, paired uncertainty, sensitivity to "
            "measurement and model assumptions, and whether claims exceed the design. Separate an illustrative case "
            "from evidence for the population. Do not impose experimental conventions on theory.")


RULES = (" Verify compared references and conditions before calling qualitative terms contradictory. "
         "Resolve subjects from preceding sentences. For absence claims, inspect relevant figures and tables. "
         "Treat partial figure labels as a reason to withhold, not to allege missing data. "
         "Local calculations use printed rows only. Match column headings, units, IDs and populations first. "
         "Keep a confirmed local calculation exactly. Never infer an implementation error from a printed discrepancy. "
         "Do not treat an observational association as proof of a mechanism.")


def figure_pages(source, issues, limit=4):
    figures = defaultdict(list)
    for n, text in source.items():
        for match in re.finditer(r"(?im)^\s*(?:fig(?:ure)?\.?|图)\s*([A-Z]?\d{1,3})[.:： \t]", text):
            figures[match[1].lower()].append(n)
    priority = []
    for i in issues:
        n = i.get("page")
        if n not in source or not i.get("verified"):
            continue
        comment = i.get("comment_zh", "")+" "+i.get("comment_en","")
        refs = FIGURE.findall(comment)
        if ABSENCE.search(comment):
            refs += FIGURE.findall(source[n])
        links = [p for ref in refs for p in figures[ref.lower()] if abs(p-n) < 12]
        if links:
            i["figure_pages"] = list(dict.fromkeys(links))[:4]
            priority.append((not bool(ABSENCE.search(comment)), i["figure_pages"]))
    return list(dict.fromkeys(p for _, pages in sorted(priority, key=lambda x: x[0]) for p in pages))[:limit]


def read_figures(numbers, render, profile, cancel):
    python = local_ocr.interpreter(profile)
    if not python:
        return []
    deadline = monotonic() + 50
    reader = local_ocr.Reader(python)
    result = []
    try:
        for n in numbers:
            cancel()
            texts = []
            for tile in render(n):
                texts.extend(reader.recognize("scan", tile, cancel, deadline).splitlines())
            tags = [s for s in dict.fromkeys(texts) if 2 < len(s) < 180 and not s.isdigit()]
            if tags:
                result.append({"page": n, "ocr_labels_untrusted": " | ".join(tags)[:1600]})
    except (TimeoutError, OSError, ValueError, KeyError):
        pass
    finally:
        reader.close()
    return result


_MEASURE = re.compile(
    r"(?<![\w.+−–-])([0-9]{1,8}(?:\.[0-9]{1,8})?)\s*"
    r"(mV|V|T|°C|K|kPa|MPa|mA|A|MHz|kHz|Hz|nm|mm|μm|cm|mg|mL|μL)(?![a-zA-Z0-9/⁻−-])",
    re.ASCII)
_VALUE = re.compile(r"(?<![\w.−-])\d+(?:\.\d+)?(?!\w)", re.ASCII)


def hold_inconsistent_wording(items, source):
    """Flag unsupported bilingual measurements and claims of a swap with identical assignments."""
    def numbers(text, opinion=False):
        return {(Decimal(m[1]), m[2]) for m in _MEASURE.finditer(text.replace("µ", "μ"))
                if not opinion or not re.search(r"(?:如|例如|比如|e\.g\.,?|such as)\s*$",
                                                 text[max(0, m.start()-14):m.start()], re.I)}

    observed = set()
    for text in source.values():
        observed.update(numbers(text))
    for item in items:
        if item.get("manual_check") or not item.get("recommended"):
            continue
        zh, en = item.get("comment_zh", ""), item.get("comment_en", "")
        a, b = numbers(zh, True), numbers(en, True)
        common = {unit for _, unit in a} & {unit for _, unit in b}
        missing = sorted((n, unit) for n, unit in (a ^ b) - observed if unit in common and
                         not any(u == unit and val.quantize(n) == n for val, u in a & b))
        if missing and not re.search(r"估算|换算|复算|推算|recomput|calculat|estimat", zh + en, re.I):
            n, unit = missing[0]
            item.update(manual_check=f"中英文数值不一致，正文未匹配到 {n} {unit}，请核对两种表述。",
                        audit_status="uncertain")
            continue
        if not re.search(r"inconsisten|revers|swapp|interchang|mismatch", en, re.I):
            continue
        sides = re.split(r"\b(?:whereas|while|but)\b", en, maxsplit=1, flags=re.I)
        if len(sides) != 2:
            continue
        def assignments(side):
            # Both values must recur with the same explicit descriptive labels, in either order.
            found = set()
            matches = list(_VALUE.finditer(side))
            for j, m in enumerate(matches):
                gap = side[m.end():matches[j+1].start() if j+1 < len(matches) else len(side)]
                label = re.search(r"\b(?:as|to|for)\s+(?:the\s+)?([a-z]{3,})[- ]([a-z]{3,})\b",
                                  gap[:68], re.I)
                if label:
                    found.add((Decimal(m.group()), label[1].lower(), label[2].lower()))
            return found
        same = assignments(sides[0]) & assignments(sides[1])
        if len({x[0] for x in same}) >= 2 and len({x[1:] for x in same}) >= 2:
            item.update(manual_check="意见声称对应关系有冲突，但两边列出的数值与标签相同。请对照原图和方法。",
                        audit_status="uncertain")


def hold_unsupported(items):
    for i in items:
        if not i.get("verified") or i.get("contradicted") or i.get("audit_status") in {"duplicate","refuted"}:
            continue
        text = (i.get("comment_zh") or "")+" "+(i.get("comment_en") or "")
        if i.get("figure_pages") and ABSENCE.search(text) and re.search(
                r"未(?:标|给|提供|列|说|报告)|缺[少失乏]|没有|unreported|absent|missing|not (?:given|reported|specified)"
                r"|lacks? |without |no (?:initial|areal|value|scale)", text, re.I) and re.search(
                r"载量|负载|保持率|初始容量|倍率|标尺|温度|轴标|具体数值|图例|误差棒|"
                r"retention|loading|axis|legend|error bars?|scale bar|initial capacity", text, re.I):
            i.update(manual_check="定量缺失判断涉及图内数据，请查看标记图页再采纳。", audit_status="uncertain")


def check_selected(items, facts):
    """Route conflicting recomputations to manual review, never replace a quoted number."""
    for item in items:
        text = item.get("comment_en") or item.get("comment_zh") or ""
        for fact in facts:
            if fact.get("type") != "id_series" or item.get("page") != fact["page"]:
                continue
            if not re.search(r"(?<!\d)"+str(fact["n"])+r"(?!\d)", text):
                continue
            for m in re.finditer(r"(?:mean|average|均值|平均值)[^\d\n]{0,24}(\d+\.\d{3,})", text, re.I):
                value = Decimal(m[1])
                calc = Decimal(fact["mean"])
                half_unit = Decimal(5).scaleb(value.as_tuple().exponent - 1)
                if abs(value-calc) > half_unit and abs(value-calc) < abs(calc)*Decimal(".1"):
                    item.update(manual_check="均值与本地同页编号行的复算结果不同，请核对分组与单位。", audit_status="uncertain")
    # Keep both findings available, but prevent repeated arguments occupying two slots.
    seen = []
    for item in items:
        if item.get("manual_check"):
            continue
        words = set(re.findall(r"[a-z]{4,}", item.get("comment_en", "").lower()))
        words -= {"from","that","with","than","this","were","does","have","should","between","only","their"}
        for previous, other in seen:
            if (item.get("page") == previous.get("page") and item.get("category") == previous.get("category")
                    and len(words & other) >= 5 and len(words & other) >= .62 * min(len(words),len(other))):
                item.update(audit_status="duplicate", recommended=False)
                break
        else:
            seen.append((item, words))


def overview(reply, plan, recommended, source, genre=None):
    sections = []
    raw = reply.get("overview")
    for key, title in (("contribution","研究贡献与定位"), ("design","研究设计与证据"),
                       ("inference","结论与适用边界"), ("priorities","优先修改方向")):
        if genre in ("review", "systematic"):
            title = {"contribution": "选题前沿性与综合贡献", "design": "文献覆盖与可比性",
                     "inference": "证据分歧与结论边界"}.get(key, title)
        item = raw.get(key) if isinstance(raw, dict) else None
        if not isinstance(item, dict):
            item = {}
        zh, en = (v.strip()[:650] if isinstance(v, str) else "" for v in (item.get("zh"),item.get("en")))
        pages = item.get("pages")
        pages = list(dict.fromkeys(n for n in pages if type(n) is int and n in source))[:6] if isinstance(pages,list) else []
        if not zh and not en:
            if key == "priorities":
                zh = " ".join(i.get("comment_zh","") for i in recommended[:2])
                en = " ".join(i.get("comment_en","") for i in recommended[:2])
            else:
                zh = (plan or {}).get({"design":"design","contribution":"objective","inference":"main_claim"}[key],"")
        if zh or en:
            sections.append(dict(key=key, title=title, zh=zh, en=en, pages=pages))
    return sections

