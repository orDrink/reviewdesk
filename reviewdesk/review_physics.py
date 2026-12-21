"""Conditional physical estimates using bound quantities, never model-supplied code."""
import re
from decimal import Decimal

from . import formula_tool

PLAN = (
    " Optionally propose up to two physical_tests tied to a finding. Return index, op, a, b, "
    "assumption_zh as for calculations. Copy exact printed numbers (scientific notation allowed) "
    "and units from original excerpts only. Use diffusion_time (path length, diffusivity), "
    "thermal_factor (activation energy per particle in eV, temperature in K), "
    "areal_capacity (active mass loading, specific capacity), ohmic_drop (current density, "
    "area specific resistance), or discharge_time (capacity, current with identical mass/area basis). "
    "Require a defensible common sample and regime. Do not invent a room temperature or use "
    "a diameter as a radius. Leave empty when inapplicable."
)

# expression, target, first and second input dimensions, explicit assumptions
_RULES = {
    "diffusion_time": ("a^2/b", "s", "m", "m^2/s",
                       "L²/D 仅估算扩散时间尺度，须核对扩散路径、方向、边界条件与有效扩散系数。"),
    "thermal_factor": ("exp(-a/(kB*b))", "1", "eV", "K",
                       "单粒子势垒的玻尔兹曼因子，未含尝试频率和熵项，不能直接当作速率。"),
    "areal_capacity": ("a*b", "mAh/cm^2", "g/m^2", "Ah/g",
                       "按相同活性物质质量基准、同一侧面积和同一工况估计面容量。"),
    "ohmic_drop": ("a*b", "mV", "A/m^2", "Ω*m^2",
                   "假设同温同荷电状态、线性欧姆响应，面积比电阻须与电流密度口径一致。"),
    "discharge_time": ("a/b", "h", "Ah", "A",
                       "仅适用相同归一化基准下的恒流段，须核对截止电压和可用容量。"),
}
_POWER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺−", "0123456789-+-")
_NUM = re.compile(r"(?:\d{1,15}(?:\.\d{1,12})?|\.\d{1,12})(?:[eE][+-]?\d{1,2})?")
_SUP = re.compile(r"10([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,2})")
_UNSAFE = re.compile(r"(?:[<>=≤≥±−–~-]|(?:over|under|at least|up to|less than|more than|between|to)\b)\s*$", re.I)


def _number(value):
    t = re.sub(r"\s+", "", value.replace("−", "-"))
    t = _SUP.sub(lambda m: "10^"+m[1].translate(_POWER), t)
    t = re.sub(r"^10(?:\^([+-]?\d{1,2})|(-\d{1,2}))$", lambda m: "1e"+(m[1] or m[2]), t)
    t = re.sub(r"[×·*]10\^?([+-]?\d{1,2})$", r"e\1", t)
    return t if _NUM.fullmatch(t) and Decimal(t) > 0 else ""


def _operand(row, source):
    from .review_iteration import _passage, _plain
    ref = _passage(row, source)
    if not ref:
        return
    raw, unit = _plain(row.get("value")), _plain(row.get("unit"))
    if not raw or not unit or len(raw)>36 or len(unit)>24 or re.search(r"\d \d",raw):
        return
    value = _number(raw)
    if not value:
        return
    pattern = re.compile(r"(?<![\w.+×^-])"+re.escape(raw)+r"\s*"+re.escape(unit)+
                         r"(?![\w/·⁻−^-]|\s*(?:/|·|\*|(?:[cmkμµnu]?[gm]|s|h)\s*[⁻−-]?\d))")
    hits = list(pattern.finditer(ref["quote"]))
    text = _plain(source[ref["page"]])
    if len(hits) != 1:
        return
    start = text.index(ref["quote"])+hits[0].start()
    before = text[max(0,start-32):start]
    if not pattern.match(text,start) or _UNSAFE.search(before.rstrip("= ")) or re.search(r"[×^]\s*$",before):
        return
    unit = re.sub(r"([−-])\s+(\d)",r"\1\2",unit)
    return dict(**ref, value=value, unit=unit)


def compute(op, a, b):
    expression, target, u, v, note = _RULES[op]
    if op == "discharge_time":
        for suffix in ("", "/g", "/m^2"):
            if all(formula_tool._unit(x["unit"]).dims == formula_tool._unit(y+suffix).dims
                   for x,y in ((a,u),(b,v))):
                break
        else:
            raise ValueError("容量与电流基准不一致。")
    elif any(formula_tool._unit(x["unit"]).dims != formula_tool._unit(y).dims for x,y in ((a,u),(b,v))):
        raise ValueError("物理量纲与所选模型不符。")
    bindings = f"a = {a['value']} {a['unit']}\nb = {b['value']} {b['unit']}"
    if op == "thermal_factor":
        bindings += "\nkB = 8.617333262e-5 eV/K"
    result = formula_tool.solve(expression,bindings,target)
    if Decimal(result["value"]) <= 0:
        raise ValueError("物理量须为正数。")
    return dict(page=a["page"], quote=a["quote"], second_page=b["page"], second_quote=b["quote"],
                op=op, expression=expression, bindings=bindings, unit=target, value=result["value"],
                assumption_zh=note, reported="", deviation="")


def attach(plans, original, source, coverage):
    state = coverage.get("grounding")
    if not state or not isinstance(plans,list):
        return
    for plan in plans[:2]:
        i = plan.get("index") if isinstance(plan,dict) else None
        if type(i) is not int or not 0 <= i < len(original):
            continue
        record = next((r for r in state["records"] if r["index"]==original[i]),None)
        op, assumption = plan.get("op"), plan.get("assumption_zh")
        if (not record or not isinstance(op,str) or op not in _RULES or
                not isinstance(assumption,str) or not 0 < len(assumption.strip()) <= 180):
            continue
        a,b = (_operand(plan.get(k),source) for k in ("a","b"))
        if not a or not b:
            continue
        try:
            row = compute(op,a,b)
        except (ValueError, ArithmeticError):
            continue
        row["assumption_zh"] += assumption.strip()
        record["calculations"].insert(0,len(state["calculations"]))
        state["calculations"].append(row)


def _pattern(unit):
    return re.compile(r"(?<![\w.+×^-])(\d{1,10}(?:\.\d{1,10})?(?:[eE]-?\d{1,2})?)\s*("+
                      unit+r")(?![\w/·⁻−^-]|\s*(?:/|·|\*))")


_AREA = r"\s*(?:/\s*cm(?:²|\^?2)|[·*]?\s*cm\s*(?:⁻²|[−-]\s*2))"
_MASS = r"\s*(?:/\s*g|[·*]?\s*g\s*(?:⁻¹|[−-]\s*1))"
_LOCAL = (
    ("areal_capacity",_pattern(r"mg"+_AREA),_pattern(r"mAh"+_MASS)),
    ("discharge_time",_pattern(r"mAh"+_MASS),_pattern(r"mA"+_MASS)),
    ("discharge_time",_pattern(r"mAh"+_AREA),_pattern(r"mA"+_AREA)),
)


def scan(source):
    """Require both quantities in one short statement. Reject lists and inequalities."""
    rows = []
    for page, text in source.items():
        for line in re.split(r"(?<=[.!?。！？;；])\s+", " ".join(text.split())):
            if not 20 <= len(line) <= 500 or "mAh" not in line:
                continue
            if re.search(r"respectively|between|[≥≤<>±~]|分别|\d\s*(?:[-–−]|to)\s*\d", line):
                continue
            for op, pa, pb in _LOCAL:
                pair = [list(pattern.finditer(line)) for pattern in (pa,pb)]
                if any(len(ms)!=1 for ms in pair):
                    continue
                a,b = (ms[0] for ms in pair)
                if any(_UNSAFE.search(line[max(0,m.start()-32):m.start()].rstrip("= ")) for m in (a,b)):
                    continue
                if abs(a.start()-b.start())>150:
                    continue
                def operand(m):
                    unit = re.sub(r"([−-])\s+(\d)",r"\1\2",m[2])
                    return dict(value=m[1],unit=unit,page=page,quote=line)
                try:
                    row = compute(op,operand(a),operand(b))
                except (ValueError,ArithmeticError):
                    continue
                if row not in rows:
                    rows.append(row)
                if len(rows)>=6:
                    return rows
    return rows

