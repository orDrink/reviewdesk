"""Local source retrieval, deterministic arithmetic and evidence-first editorial order."""
import math
import re
import unicodedata
from collections import Counter
from decimal import Decimal

from . import formula_tool, review_physics

# Search the actual manuscript. Synonyms improve recall only and never prove a claim.
_ALIASES = (
    r"pristine|uncycled|as[- ]prepared|before cycl\w*|fresh|未循环|原始态",
    r"normaliz\w*|normalis\w*|denominator|mass basis|based on the mass|归一化|分母",
    r"reference|baseline|control(?:led)?|comparator|blank|对照|空白",
    r"replicates?|reproducib\w*|repetition\w*|repeat\w*|independent cells|重复|平行",
    r"fixture\w*|clamp\w*|confin\w*|constraint\w*|夹具|约束",
    r"conductiv\w*|conductance|电导率",
    r"impedance|eis|nyquist|阻抗",
    r"proportion|ratio|weight fraction|wt\s*%|配比|质量分数",
    r"uncertaint\w*|error bars?|standard deviation|误差|标准差",
    r"loading|areal mass|面载量|负载量",
)
_ALIASES = [re.compile(r"(?<![a-z])(?:" + p + r")(?![a-z])") for p in _ALIASES]
_STOP = set(("this that results these those from after over above with which when without review "
             "they only data were their than more could does have been would should under using "
             "also between reported method methods show shown suggests manuscript paper material "
             "study missing evidence cannot whether because however provide different").split())
_TOKEN = re.compile(r"[a-z][a-z0-9]{2,}|[0-9]+(?:\.[0-9]+)?|[\u3400-\u9fff]{2,}")
_REFERENCE = re.compile(r"(?im)^\s*(?:\d{1,2}\.?\s+)?(?:references|bibliography|参考文献)\s*$")
_RISK = re.compile(r"\b(?:no|never|only|missing|identical|absent|none|without|lack\w*|unreported|"
                   r"not (?:report|provid|giv|includ|measur|mention|specif)\w*)\b|未(?:给|列|说明|报告|提供)|相同|缺少", re.I)
AUDIT = (
    " Check source_hits before asserting an absence or equal conditions. These are verbatim search "
    "results, not verdicts. Distinguish the paper's own inconsistency from a false review premise. "
    "For missing controls identify the actual groups and what comparison is still missing. For "
    "numbers check denominators and units using local_math only as conditional calculations. "
    "A rounded match is not evidence of incorrect reporting. Do not infer equal cross-linking, "
    "loading or treatment from a similar recipe. Keep genuine scientific tests even if one premise "
    "needs narrowing. Avoid claims that a detail is absent beyond the supplied evidence."
)
CHECK = (
    " Test the weakest factual premise of EACH finding, in BOTH languages. The existence of an "
    "anchor does not imply support. Add premise = grounded (all material assertions supported), "
    "open (valid question but unverified premise), or false (an exact passage contradicts it). "
    "For false quote the contrary text, not the original anchor. Treat missing controls, asserted "
    "equivalence, composition, conversion and interpretive plot readings as open unless verified. "
    "Check each denominator and group independently. local_math is conditional on its stated "
    "assumption. Do not dismiss real inconsistencies between two manuscript values. Prioritize "
    "concrete tests that distinguish competing explanations and could change the conclusion."
)


def _terms(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    words = {f"@{i}" for i, regex in enumerate(_ALIASES) if regex.search(text)}
    for value in _TOKEN.findall(text):
        if value[0] >= "\u3400":
            words.update(value[i:i+2] for i in range(len(value)-1))
        elif value not in _STOP and (not value.isdigit() or len(value) >= 2):
            words.add(value)
    return words


def _clean(text):
    return " ".join(text.split())


def _body(text):
    return _clean(_REFERENCE.split(text, 1)[0].split("[Page OCR,")[0].split("[Formula OCR ")[0])


def _windows(source):
    for page, text in source.items():
        for m in re.finditer(r".{1,305}(?:\s|$)", text):
            start = max(0, m.start()-75)
            passage = text[start:min(len(text), m.end()+65)].strip()
            if len(passage) >= 35:
                yield page, passage, _terms(passage)


def retrieve(item, windows, weights):
    quote = _clean(item.get("quote", ""))
    anchor = _terms(quote)
    comment = item.get("comment_en") or item.get("comment", "")
    query = _terms(comment)
    # When a reviewer says "without an X control", search for X itself.
    sought = set()
    for m in _RISK.finditer(comment):
        sought.update(_terms(comment[m.end():m.end()+64].split(",")[0].split(";")[0]))
    if not query:
        return []
    focus = query - anchor
    candidates = []
    for page, text, words in windows:
        if quote and quote in text and page == item["page"]:
            continue
        shared = query & words
        if not shared or (len(shared) < 2 and not (anchor & words) and not any(k.startswith("@") for k in shared)):
            continue
        score = sum(weights[k] * (1.6 if k in focus else 1) * (1.6 if k.startswith("@") else 1)
                    for k in sorted(shared))
        score += sum(weights[k] for k in sorted((anchor - query) & words)) * .22
        score += sum(weights[k] * (7 if k.startswith("@") else 3) for k in sorted(sought & shared))
        candidates.append((score, page, text, shared))
    result = []
    ranked = sorted(candidates, key=lambda x: -x[0])
    later = [r for r in ranked if r[1] > item["page"]]
    for _, page, text, shared in ranked[:1] + later[:1] + ranked:
        if any(ref["page"] == page for ref in result):
            continue
        result.append(dict(page=page, text=text))
        if len(result) == 3:
            break
    return result


_NUM = r"(?<![\w.+−<≥≤>,~-])(\d{1,8}(?:\.\d{1,8})?)"
_MASS = re.compile(_NUM+r"\s*(mg|g|kg)(?![\w/⁻·]|\s*(?:/|[−-]\s*\d|cm))")
_QV = re.compile(_NUM+r"\s*(mAh|Ah)\s*(?:and|at|,|、|和|，)\s*"+_NUM+r"\s*(mV|V)\b")
_SPEC = re.compile(_NUM+r"\s*Wh\s*(?:/\s*kg|kg\s*(?:[−-]\s*1|⁻¹))(?!\w)")
_CAP = re.compile(_NUM+r"\s*(mAh|Ah)\s*(/\s*g|g\s*[−-]\s*1|g⁻¹)?(?![\w/·⁻]|\s*(?:cm|/|kg))")
_RATIO = re.compile(r"(?:mass|weight)\s+ratio\s+(?:of\s+)?"+_NUM+r"\s*[:/]\s*"+_NUM+r"(?![\d.:/]|[ ]*[:/])", re.I)
_SHARE = re.compile(_NUM+r"\s*(?:wt\.?\s*)?%(?!\w)", re.I)
_APPROX = re.compile(r"(?:[<>≤≥~≈]|at least|up to|more than|less than|approximately)\s*$", re.I)


def _calc(page, text, start, end, expression, bindings, unit, assumption, reported=""):
    try:
        result = formula_tool.solve(expression, bindings, unit, reported)
    except ValueError:
        return None
    return dict(page=page, quote=text[max(0,start-68):end+65], expression=expression,
                bindings=bindings, unit=unit, value=result["value"], reported=reported,
                deviation=result.get("error_percent", ""), assumption_zh=assumption)


def _usable(text, match):
    return not _APPROX.search(text[max(0,match.start()-24):match.start()])


def calculations(source):
    """Only compute bounded local hypotheses. No evaluation of model-provided expressions."""
    rows = []
    for page, text in source.items():
        masses = list(_MASS.finditer(text))
        targets = list(_SPEC.finditer(text))
        capacities = list(_CAP.finditer(text))
        for first, last in zip(capacities, capacities[1:]):
            if last.start()-first.end() > 185 or not _usable(text,first) or not _usable(text,last):
                continue
            left = text[max(0,first.start()-80):first.start()]
            middle = text[first.end():last.start()]
            right = text[last.end():last.end()+85]
            if (not re.search(r"retention|retained|保持率",left+middle+right,re.I)
                    or not re.search(r"initial|first|from|初始|首圈",left,re.I)
                    or not re.search(r"\bto\b|retai\w+|降至|升至|达到",middle,re.I)
                    or not re.search(r"after|cycles|循环",middle+right,re.I)
                    or re.match(r"\s*(?:per cycle|/cycle|每圈)",right,re.I)
                    or bool(first[3]) != bool(last[3])):
                continue
            a,b = [m[1]+" "+m[2]+("/g" if m[3] else "") for m in (first,last)]
            rows.append(_calc(page,text,first.start(),last.end(),"100*end/start",f"start = {a}\nend = {b}",
                              "1","结果为百分数。假设两值依次为同一试样、相同倍率下的初始和末次容量，须核对基准圈。"))
        for pair in _QV.finditer(text):
            if not _usable(text, pair):
                continue
            near = [m for m in masses if abs(m.start()-pair.start()) <= 480 and _usable(text,m)]
            match = [m for m in targets if abs(m.start()-pair.start()) <= 160 and _usable(text,m)]
            if len(near) != 1 or not match:
                continue
            mass = near[0]
            goal = min(match, key=lambda m:abs(m.start()-pair.start()))
            bindings = f"Q = {pair[1]} {pair[2]}\nV = {pair[3]} {pair[4]}\nm = {mass[1]} {mass[2]}"
            rows.append(_calc(page, text, min(m.start() for m in (mass,pair,goal)),
                              max(m.end() for m in (mass,pair,goal)), "Q * V / m", bindings, "Wh/kg",
                              "假定容量、平均放电电压及质量属于同一电芯，核对倍率与称重范围。",goal[1]))
        for ratio in _RATIO.finditer(text):
            section = text[ratio.end():ratio.end()+195]
            if not re.search(r"(?:relative to|based on|in the mass of|with respect to|by weight of)",section,re.I):
                continue
            for pct in list(_SHARE.finditer(section))[:4]:
                if not _usable(section,pct) or not (0 < Decimal(pct[1]) <= 100):
                    continue
                bindings = f"a = {ratio[1]}\nb = {ratio[2]}\np = {pct[1]}"
                rows.append(_calc(page, text, ratio.start(),ratio.end()+pct.end(),
                                  "100*a*p/(100*(a+b)+a*p)",bindings,"1",
                                  "结果为百分数。假设添加量 p% 以二元质量比 a:b 中的 a 为基准，且干料只含三项，须核对配方。"))
        if len(rows) >= 24:
            break
    return [r for r in rows if r][:24]


def prepare(source, issues, evidence, coverage):
    body = {n: _body(t) for n,t in source.items()}
    windows = list(_windows(body))
    freq = Counter(k for _,_,words in windows for k in words)
    weights = {k:1+math.log((1+len(windows))/(1+v)) for k,v in freq.items()}
    math_rows = calculations(body) + review_physics.scan(body)
    hits = {}
    for e in evidence:
        if e.get("kind") != "core":
            continue
        idx = e["index"]
        item = issues[idx]
        refs = retrieve(item, windows, weights)
        values = _terms(item.get("comment_en","")+" "+item.get("quote",""))
        linked = [i for i,r in enumerate(math_rows)
                  if r["page"] == item["page"] and
                  any(t[0].isdigit() for t in values & _terms(r["bindings"]+" "+r["reported"]))]
        hits[idx] = dict(index=idx, passages=refs, calculations=linked[:4])
        if refs:
            e["source_hits"] = refs
        if linked:
            e["local_math"] = [math_rows[i] for i in linked[:3]]
    coverage["grounding"] = dict(records=list(hits.values()), calculations=math_rows, order=[])


def attach(batch, idx, coverage):
    state = coverage.get("grounding")
    if not state:
        return
    for record in state["records"]:
        if record["index"] != idx:
            continue
        for ref in record["passages"]:
            if not any(ref["page"]==r["page"] and ref["text"] in r["text"] for r in batch["passages"]):
                batch["passages"].append(ref)
        if record["calculations"]:
            batch["local_math"] = [state["calculations"][i] for i in record["calculations"]]
        break


def reorder(issues, selected, coverage):
    """Use the final objections, never promote a withheld issue or rewrite a saved choice."""
    state = coverage.get("grounding")
    if not state or not selected:
        return
    objections = {r["index"]:r["outcome"] for r in coverage.get("opposition",{}).get("records",[])}
    indices = {id(x):i for i,x in enumerate(issues)}
    grades = {"central":0,"material":1,"local":2}
    order = []
    for j,item in enumerate(selected):
        idx = indices[id(item)]
        check = item.get("priority_check",{})
        reason = objections.get(idx)
        premise = check.get("premise")
        uncertainty = (reason in ("uncertain","overreach") or premise in ("open","false")
                       or check.get("basis") == "conditional")
        risk = bool(_RISK.search(item.get("comment_en") or item.get("comment","")))
        if reason == "conflict":
            tier, note = 4, "反方指出事实冲突，须人工核实"
        elif uncertainty:
            tier, note = 3, "论断范围或关键前提仍有疑问"
        elif check.get("basis") != "supported" or (risk and premise != "grounded"):
            tier, note = 2, "缺少对关键前提的明确确认"
        elif premise == "grounded" and reason == "survives":
            tier, note = 0, "原文复核支持，反方未提出有效反证"
        else:
            tier, note = 1, "有原文依据，反方或前提核查不完整"
        impact = grades.get(item.get("impact"),2)+grades.get(check.get("impact"),2)
        local = item.get("impact")=="local" or check.get("impact")=="local"
        order.append(((item["kind"]!="core",tier==4,local,tier,impact,j),idx,note))
    order.sort()
    # Avoid two near-identical questions occupying both leading positions.
    if len(order)>2:
        def terms(row):
            it=issues[row[1]]
            return _terms(it.get("comment_en") or it["comment"])
        a,b=terms(order[0]),terms(order[1])
        if len(a & b) >= max(4, .5*min(len(a),len(b))):
            for j,row in enumerate(order[2:],2):
                if row[0][:4] != order[1][0][:4]:
                    break
                c=terms(row)
                if len(c & a)<.35*min(len(c),len(a)):
                    order.insert(1,order.pop(j))
                    break
    selected[:] = [issues[i] for _,i,_ in order]
    state["order"] = [dict(index=i, previous=k[-1], rank=j, reason_zh=note)
                      for j,(k,i,note) in enumerate(order)]
    for rank,item in enumerate(selected):
        item["recommendation_rank"] = rank


_DRAFT_LIMIT = re.compile(
    r"[（(](?:研究问题\s*[0-9]{1,2}\s*[,，、]\s*)?限\s*[0-9]{1,4}\s*(?:个汉字|字)以?内[）)]"
)


def clean_draft(issues):
    """Remove accidental generation instructions only from newly generated comments."""
    for item in issues:
        if item.get("source") == "manual":
            continue
        for key in ("comment_zh", "comment"):
            text = item.get(key)
            if not isinstance(text, str) or not _DRAFT_LIMIT.search(text):
                continue
            clean = _DRAFT_LIMIT.sub("", text).strip()
            if clean:
                item[key] = clean

