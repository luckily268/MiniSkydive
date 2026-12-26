"""Deterministic checks for explicitly requested Excel deliverables."""
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit, urlunsplit


def public_source(url):
    try:
        p = urlsplit(url)
        if p.scheme in ("http", "https") and p.hostname and not p.username and not p.password:
            return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    except ValueError:
        pass
    return ""


def requirements(goal, updates=()):
    text = "\n".join([goal, *updates])
    if re.match(r"^(请问|如何|怎么|教我|解释)", goal):
        return {}
    if not re.search(r"保存|创建|生成|制作|填入|写入|导出|汇总|整理|做一|交付|另存", text):
        return {}
    if not re.search(r"excel|xlsx|工作簿", text, re.I):
        return {}
    count = re.findall(r"(?<![一二三四五六七八九十两\d])([一二三四五六七八九十两]|[0-9]{1,4})\s*(?:款|行数据|条记录|个产品|种商品)", text)
    prices = re.findall(r"(?:预算(?:改为|为)?|不超过|最高(?:单价)?|上限为?)\s*[￥¥]?\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*元以内", text)
    number = count[-1] if count else ""
    if number and not number.isdecimal():
        number = 2 if number == "两" else "一二三四五六七八九十".index(number) + 1
    # Only lock a filename when explicitly delimited. Do not guess where Chinese prose ends.
    filename = re.findall(r'(?:[“「"/\\]|文件名为)([^/\\:*?"<>|“”\n]{1,100}\.xlsx)', text, re.I)
    return {"filename": filename[-1].strip() if filename else "", "rows": int(number or 0),
            "budget": "".join(prices[-1]) if prices else "",
            "pictures": bool(re.search("配图|截图|插图|图片", text)) and not re.search("无需配图|不用截图|不要图片", text),
            "desktop": bool(re.search(r"(?:保存|另存|汇总|导出|写入|放|存).{0,12}桌面|桌面.{0,5}(?:excel|工作簿|\.xlsx)", text, re.I)),
            "reason": bool(re.search("理由|原因", text))}


def matches(criteria, query):
    values = [s.strip() for s in query.split("|")]
    if len(values) > 4:
        return False
    name, rows, budget, images = values + [""] * (4 - len(values))
    try:
        return (bool(name) and (not criteria["filename"] or name.casefold() == criteria["filename"].casefold())
                and (not criteria["rows"] or str(criteria["rows"]) == rows)
                and (not criteria["budget"] or Decimal(criteria["budget"]) == Decimal(budget))
                and (not criteria["pictures"] or images == "配图"))
    except InvalidOperation:
        return False


def describe(criteria):
    if not criteria:
        return ""
    return " · ".join(filter(None, [criteria["filename"] or "Excel 文件",
        "桌面" if criteria["desktop"] else "",
        f"{criteria['rows']} 行" if criteria["rows"] else "",
        f"单价 ≤ {criteria['budget']} 元" if criteria["budget"] else "",
        "逐行理由" if criteria["reason"] else "", "逐行配图" if criteria["pictures"] else ""]))


def verify(criteria, checks, evidence):
    if not criteria:
        return ""
    for query, report in reversed(list(checks.items())):
        if not matches(criteria, query):
            continue
        if report.get("stale") or report.get("通过") is not True:
            return "请按当前要求重新核验工作簿"
        if criteria["desktop"] and report.get("位置") != "桌面":
            return "尚未核实文件保存在桌面"
        if criteria["rows"] and criteria["rows"] != report.get("数据行"):
            return "数据行数未核实"
        if criteria["pictures"] and (not report.get("配图行") or report["配图行"] != report.get("数据行")):
            return "逐行配图未核实"
        if criteria["reason"] and not report.get("理由完整"):
            return "未核实每行推荐理由"
        if criteria["pictures"] and evidence:
            by_hash = {item["sha256"]: item for item in evidence}
            rows = report.get("逐行证据", [])
            if not rows or len(rows) != report.get("数据行") or len({r["行"] for r in rows}) != len(rows):
                return "逐行图片证据不完整"
            for row in rows:
                source = by_hash.get(row["sha256"])
                if not source or not row["来源"] or row["来源"] != source["url_digest"]:
                    return f"第{row['行']}行图片与采集记录不匹配"
                if criteria["budget"] and row.get("价格") not in source.get("prices", []):
                    return f"第{row['行']}行报价无法在采集的页面中核实"
        return ""
    return "缺少匹配的工作簿核验结果：" + describe(criteria) + "。请启用 Excel 交付核验并按原要求检查。"
