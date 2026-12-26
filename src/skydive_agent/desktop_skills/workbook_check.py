"""Inspect a saved workbook locally. No Excel automation, formulas or external links."""
import ctypes
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PureWindowsPath
import re
from zipfile import ZipFile

from . import InputError


def roots():
    from ..windows_skills import home
    desktop = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 16, None, 0, desktop) == 0:
        yield Path(desktop.value)
    yield home() / "workbooks"


def locate(name):
    p = PureWindowsPath(name)
    if (p.name != name or p.is_reserved() or p.suffix.lower() != ".xlsx"
            or any(c in name for c in '/\\:*?"<>|\x00\r\n')):
        raise InputError("只接受桌面或应用工作簿目录中的 .xlsx 文件名。")
    found = []
    for root in roots():
        path = root / name
        if path.is_file() and not path.is_symlink() and path.resolve().parent == root.resolve():
            found.append(path)
    if len(found) != 1:
        raise InputError("未找到唯一工作簿，请检查文件名及桌面与应用工作簿目录中的重名文件。")
    return found[0]


def audit(data, count=None, budget=None, pictures=False):
    from openpyxl import load_workbook
    with ZipFile(BytesIO(data)) as archive:
        if len(archive.filelist) > 2000 or sum(i.file_size for i in archive.filelist) > 48 * 1024**2:
            raise InputError("工作簿过大，请拆分后核验。")
    book = load_workbook(BytesIO(data), data_only=True, keep_links=False)
    try:
        sheet = book.worksheets[0]
        if sheet.max_row > 5001 or sheet.max_column > 128:
            raise InputError("仅支持 5000 行数据、128 列以内的表格。")
        header, *body = sheet.values
        columns = [str(h or "").strip() for h in header]
        price = next((i for i, h in enumerate(columns) if re.search(r"价格|单价|售价|到手价|price", h, re.I)), None)
        reason = next((i for i, h in enumerate(columns) if re.search(r"理由|原因|reason", h, re.I)), None)
        rows = {n: row for n, row in enumerate(body, 2)
                if any(v is not None and str(v).strip() for v in row)}
        errors = []
        if not rows:
            errors.append("没有数据行")
        if count and len(rows) != count:
            errors.append(f"应有{count}行，实际{len(rows)}行")
        if budget is not None and price is None:
            errors.append("缺少价格列")
        link = next((i for i, h in enumerate(columns) if re.search(r"来源|链接|网址|url", h, re.I)), None)
        anchors, seen, proofs = set(), {}, []
        # openpyxl exposes existing drawings through Worksheet._images.
        for image in sheet._images:
            marker = getattr(image.anchor, "_from", None)
            if marker is None or marker.row + 1 not in rows:
                continue
            n = marker.row + 1
            anchors.add(n)
            if pictures:
                digest = sha256(image._data()).hexdigest()
                if len(proofs) < 20:
                    cell = sheet.cell(n, link + 1) if link is not None else None
                    url = (cell.hyperlink.target if cell.hyperlink else cell.value) if cell else ""
                    proofs.append({"行": n, "sha256": digest,
                                   "来源": sha256(str(url).strip().encode()).hexdigest() if url else ""})
                if digest in seen and seen[digest] != n:
                    errors.append(f"第{seen[digest]}、{n}行图片重复")
                seen[digest] = n
        amounts = {}
        for n, row in rows.items():
            if budget is not None and price is not None:
                value = str(row[price]).strip()
                m = re.fullmatch(r"[¥￥]?\s*(\d{1,10}(?:\.\d{1,2})?|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?)\s*元?", value)
                if not m or not 0 < Decimal(m[1].replace(",", "")) <= budget:
                    errors.append(f"第{n}行价格超限或无法核实")
                else:
                    amounts[n] = format(Decimal(m[1].replace(",", "")), ".2f")
            if pictures and n not in anchors:
                errors.append(f"第{n}行缺少嵌入图片")
        return {"通过": not errors, "数据行": len(rows), "配图行": len(anchors),
                "理由完整": reason is not None and all(str(r[reason] or "").strip() for r in rows.values()),
                "逐行证据": [dict(p, 价格=amounts.get(p["行"])) for p in proofs],
                "问题总数": len(errors), "问题": errors[:15], "文件摘要": sha256(data).hexdigest()[:16],
                "范围": "首表，图片按左上角锚点定位。未验证网页价格真实性或图片内容。"}
    finally:
        book.close()


def workbook_check(query):
    fields = [s.strip() for s in query.split("|")]
    if len(fields) > 4:
        raise InputError("格式：文件名.xlsx|数据行数|价格上限|配图")
    name, count, budget, pictures = fields + [""] * (4 - len(fields))
    if ((count and not re.fullmatch(r"[1-9]\d{0,3}", count)) or
            (budget and not re.fullmatch(r"\d{1,10}(?:\.\d{1,2})?", budget)) or pictures not in ("", "配图")):
        raise InputError("格式：文件名.xlsx|数据行数|价格上限|配图")
    path = locate(name)
    with path.open("rb") as f:
        data = f.read(24 * 1024**2 + 1)
    if len(data) > 24 * 1024**2:
        raise InputError("只支持不超过 24 MB 的工作簿。")
    report = audit(data, int(count) if count else None, Decimal(budget) if budget else None, bool(pictures))
    from ..windows_skills import home
    report["位置"] = "应用工作簿目录" if path.parent == home() / "workbooks" else "桌面"
    return report


def _picture_request(text):
    required = False
    for match in re.finditer(r"(?P<negative>(?:无需|不用|不要|不需要|取消|去掉)\s*)?(?:配图|截图|插图|图片)", text):
        required = not match["negative"]
    return required


def requirements(goal, updates=()):
    text = "\n".join([goal, *updates])
    if re.match(r"^(请问|如何|怎么|教我|解释)", goal):
        return {}
    if not re.search(r"保存|创建|生成|制作|填入|写入|导出|汇总|整理|做一|交付|另存", text):
        return {}
    if not re.search(r"excel|xlsx|工作簿", text, re.I):
        return {}
    count = re.findall(r"(?<![一二三四五六七八九十两\d])([一二三四五六七八九十两]|[0-9]{1,4})\s*(?:款|行数据|条记录|个产品|种商品)", text)
    amount = r"((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)"
    prices = re.findall(
        rf"(?:预算(?:改为|为)?|不超过|最高(?:单价)?|上限为?)\s*[:：]?\s*[￥¥]?\s*{amount}(?!\d|[,.]\d)"
        rf"|(?<![\d,.]){amount}\s*元以内", text)
    number = count[-1] if count else ""
    if number and not number.isdecimal():
        number = 2 if number == "两" else "一二三四五六七八九十".index(number) + 1
    # Only lock a filename when explicitly delimited. Do not guess where Chinese prose ends.
    filename = re.findall(r'(?:[“「"/\\]|文件名为)([^/\\:*?"<>|“”\n]{1,100}\.xlsx)', text, re.I)
    return {"filename": filename[-1].strip() if filename else "", "rows": int(number or 0),
            "budget": "".join(prices[-1]).replace(",", "") if prices else "",
            "pictures": _picture_request(text),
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


guidance = ("按用户指定的字段制作工作簿，保存后用 workbook_check 核验。"
            "只有要求逐行配图时才插入图片。使用独立浏览器截图时插入原始 PNG 并在来源列填写完整网址。")


def replaces(criteria, previous, query):
    return (previous.partition("|")[0].strip().casefold() == query.partition("|")[0].strip().casefold()
            and (not criteria or matches(criteria, query)))


def summary(report):
    return {k: v for k, v in report.items() if k != "逐行证据"}


def observe(before, after):
    def amounts(view):
        return {format(Decimal(amount.replace(",", "")), ".2f")
                for amount in re.findall(r"(?:[￥¥]|价格[：:]?)\s*(\d{1,10}(?:,\d{3})*(?:\.\d{1,2})?)(?![\d,.])", view)}
    return {"prices": sorted(amounts(before) & amounts(after))}
