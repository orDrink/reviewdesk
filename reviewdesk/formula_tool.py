"""Local substitution and unit checks. No evaluation of Python code or external calls."""
import ast
import re
from decimal import Decimal, DecimalException, localcontext
from typing import NamedTuple

# SI basis: kg, m, s, A, K, mol. Absolute temperatures only.
ZERO = (0, 0, 0, 0, 0, 0)
UNITS = {"1": ("1", ZERO), "%": ("0.01", ZERO), "kg": ("1", (1,0,0,0,0,0)),
         "g": ("0.001", (1,0,0,0,0,0)), "m": ("1", (0,1,0,0,0,0)),
         "L": ("0.001", (0,3,0,0,0,0)), "s": ("1", (0,0,1,0,0,0)),
         "min": ("60", (0,0,1,0,0,0)), "h": ("3600", (0,0,1,0,0,0)),
         "A": ("1", (0,0,0,1,0,0)), "K": ("1", (0,0,0,0,1,0)),
         "mol": ("1", (0,0,0,0,0,1)), "C": ("1", (0,0,1,1,0,0)),
         "Ah": ("3600", (0,0,1,1,0,0)), "Wh": ("3600", (1,2,-2,0,0,0)),
         "V": ("1", (1,2,-3,-1,0,0)), "W": ("1", (1,2,-3,0,0,0)),
         "Hz": ("1", (0,0,-1,0,0,0)), "J": ("1", (1,2,-2,0,0,0)),
         "N": ("1", (1,1,-2,0,0,0)), "Pa": ("1", (1,-1,-2,0,0,0)),
         "F": ("1", (-1,-2,4,2,0,0)), "Ω": ("1", (1,2,-3,-2,0,0)),
         "S": ("1", (-1,-2,3,2,0,0)),
         "eV": ("1.602176634e-19", (1,2,-2,0,0,0))}
_PREFIX = {"G":9, "M":6, "k":3, "c":-2, "m":-3, "u":-6, "n":-9, "p":-12}
_SCALAR = re.compile(r"[+-]?(?:\d{1,18}(?:\.\d{0,16})?|\.\d{1,16})(?:[eE][+-]?\d{1,2})?")
_BINDING = re.compile(r"([a-zA-Z][a-zA-Z0-9_]{0,16})\s*=\s*(.+)")


class Quantity(NamedTuple):
    number: Decimal
    dims: tuple


def _combine(a, b, sign):
    return tuple(x+sign*y for x, y in zip(a,b))


def _unit(unit):
    raw = unit.strip().replace("·", "*").replace("⁻²", "^-2").replace("⁻³", "^-3")
    raw = raw.replace("²", "^2").replace("³", "^3").replace("⁻¹","^-1")
    raw = raw.replace("−","-").replace("μ","u").replace("µ","u").replace("ohm","Ω")
    raw = re.sub(r"\s*([*/])\s*", r"\1", raw)
    raw = re.sub(r"\s+", "*", raw or "1")
    if len(raw) > 48:
        raise ValueError("单位表达式过长。")
    scale, dims = Decimal(1), ZERO
    for i, piece in enumerate(re.split(r"([*/])",raw)):
        if i % 2:
            sign = -1 if piece == "/" else 1
            continue
        m = re.fullmatch(r"([A-Za-zΩ]+|%|1)(?:\^?(-?[1-6]))?",piece)
        if not m:
            raise ValueError("请核对单位，复合单位可写作 mA/cm^2 或 Wh/kg。")
        symbol, power = m[1], int(m[2] or 1) * (sign if i else 1)
        factor = 0
        if symbol not in UNITS and symbol[0] in _PREFIX and symbol[1:] not in ("kg","h","min"):
            factor, symbol = _PREFIX[symbol[0]], symbol[1:]
        if symbol not in UNITS:
            raise ValueError("不支持该单位。请使用规定的单位，温度用 K，倍率请先换算为电流。")
        multiplier, dimension = UNITS[symbol]
        scale *= (Decimal(multiplier) * (Decimal(10)**factor)) ** power
        dims = _combine(dims, dimension, power)
    return Quantity(scale, dims)


def _quantity(raw):
    raw = raw.strip().replace("−","-")
    match = _SCALAR.match(raw)
    if not match:
        raise ValueError("请输入数值和单位，例如 3000 mAh。")
    unit = raw[match.end():].strip()
    if unit and unit[0].isdigit():
        raise ValueError("数值过长或格式不正确。")
    scale, dims = _unit(unit)
    return Quantity(Decimal(match[0]) * scale, dims)


def _expr(node, values, text):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "exp" and len(node.args) == 1 and not node.keywords):
        arg = _expr(node.args[0], values, text)
        if arg.dims != ZERO or abs(arg.number) > 600:
            raise ValueError("exp 的参数必须无量纲且绝对值不超过 600。")
        return Quantity(arg.number.exp(), ZERO)
    if isinstance(node, ast.Name) and node.id in values:
        return values[node.id]
    if isinstance(node, ast.Constant):
        literal = ast.get_source_segment(text, node)
        if _SCALAR.fullmatch(literal):
            return Quantity(Decimal(literal), ZERO)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        a = _expr(node.operand, values, text)
        return Quantity(-a.number if isinstance(node.op, ast.USub) else a.number, a.dims)
    if not isinstance(node, ast.BinOp):
        raise ValueError("请检查变量名。仅支持括号、加减乘除、整数次幂和 exp。")
    a, b = (_expr(n, values, text) for n in (node.left,node.right))
    if isinstance(node.op, (ast.Add, ast.Sub)):
        if a.dims != b.dims:
            raise ValueError("加减两项量纲不同，无法相加或相减。")
        return Quantity(a.number + b.number if isinstance(node.op, ast.Add) else a.number-b.number,a.dims)
    if isinstance(node.op, ast.Pow):
        if b.dims != ZERO or abs(b.number) > 6 or b.number != int(b.number):
            raise ValueError("幂指数必须是 −6 到 6 的无量纲整数。")
        dims = _combine(ZERO, a.dims, int(b.number))
        if max(map(abs,dims)) > 30:
            raise ValueError("量纲指数超出范围。")
        return Quantity(a.number ** int(b.number), dims)
    if isinstance(node.op, (ast.Mult, ast.Div)):
        if isinstance(node.op, ast.Div):
            if not b.number:
                raise ValueError("分母为零，无法计算。")
            return Quantity(a.number/b.number,_combine(a.dims,b.dims,-1))
        return Quantity(a.number*b.number,_combine(a.dims,b.dims,1))
    raise ValueError("只支持加减乘除与整数次幂。")


def _fmt(n):
    text = f"{n:.10g}"
    return text.rstrip("0").rstrip(".") if "." in text and "e" not in text.lower() else text


def solve(expression, bindings, unit, reported=""):
    """Evaluate one explicit physical formula and a +1% perturbation for each input."""
    if not all(isinstance(s,str) for s in (expression,bindings,unit,reported)) or \
            len(expression)>180 or len(bindings)>1200 or len(unit)>48 or len(reported)>64:
        raise ValueError("公式、变量或单位超出范围。")
    text = expression.strip().replace("×","*").replace("÷","/").replace("−","-").replace("^","**")
    if not re.fullmatch(r"[a-zA-Z0-9_+\-*/. ()]+", text) or not unit.strip():
        raise ValueError("请输入等号右侧的运算式和目标单位，无量纲用 1。")
    try:
        with localcontext() as ctx:
            ctx.prec, ctx.Emin, ctx.Emax = 32, -300, 300
            tree = ast.parse(text, mode="eval").body
            if len(list(ast.walk(tree)))>70:
                raise ValueError("请拆成较短的算式。")
            vals = {}
            for line in bindings.splitlines():
                if not line.strip():
                    continue
                m = _BINDING.fullmatch(line.strip())
                if not m or m[1] in vals or len(vals)>=12:
                    raise ValueError("每行填写一个不重复的变量，例如 Q = 3 Ah。最多 12 个变量。")
                vals[m[1]] = _quantity(m[2])
            functions = {n.func for n in ast.walk(tree) if isinstance(n,ast.Call)}
            names = {v.id for v in ast.walk(tree) if isinstance(v,ast.Name) and v not in functions}
            if names != set(vals):
                raise ValueError("变量和算式须一一对应。请检查遗漏或未使用的量。")
            target = _unit(unit)
            answer = _expr(tree, vals, text)
            if answer.dims != target.dims:
                raise ValueError("算式与目标单位量纲不一致。请核对公式和单位。")
            value = answer.number / target.number
            result = dict(value=_fmt(value), unit=unit.strip(), sensitivity={})
            if reported.strip():
                if not _SCALAR.fullmatch(reported.strip()):
                    raise ValueError("报告值请按目标单位填写数值。")
                ref = Decimal(reported.strip())
                result["difference"] = _fmt(value-ref)
                if ref:
                    result["error_percent"] = _fmt(100*(value-ref)/abs(ref))
            for k,x in vals.items():
                if not x.number:
                    continue
                inputs = {**vals,k:Quantity(x.number*Decimal("1.01"),x.dims)}
                try:
                    change = _expr(tree,inputs,text).number / target.number - value
                    result["sensitivity"][k] = _fmt(change)
                except (ValueError, DecimalException):
                    result["sensitivity"][k] = "未定义"
            return result
    except (SyntaxError, DecimalException, RecursionError, OverflowError):
        raise ValueError("算式无法计算，请检查括号、零值和指数范围。") from None


def physical(row):
    """Recalculate dimensional leads independently of the model's arithmetic."""
    if row.get("op") != "physical":
        return None
    a, b = row["a"], row["b"]
    expr = "a * b" if row["unit"] in ("Wh","mWh") else "a / b"
    def measure(r):
        return r["value"] + " " + re.sub(r"([−-])\s+([12])",r"\1\2",r["unit"])
    bindings = f"a = {measure(a)}\nb = {measure(b)}"
    try:
        return dict(expression=expr,bindings=bindings,**solve(expr, bindings, row["unit"]))
    except ValueError:
        return None


def scan(source):
    """Use identical unit algebra for offline and automatic checks before model review."""
    from . import review_iteration
    state = {"priority_review": {"estimates": []}}
    review_iteration.add_physical_checks(source, state)
    checks = []
    for row in state["priority_review"]["estimates"]:
        verified = physical(row)
        if verified:
            if row["unit"] in ("Wh", "mWh") and re.search(
                    r"\b(?:cells? of|each|series|parallel|pack|battery bank|total voltage)\b|串联|并联|电池组",
                    row["a"]["quote"], re.I):
                row["assumption_zh"] = "涉及单体与电池组，按给出的电压与容量演算，不可直接作整组能量。请核对串并联关系。"
            checks.append({**row, "calculation": verified})
    return checks

