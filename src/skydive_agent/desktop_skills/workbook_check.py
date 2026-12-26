"""Inspect a saved workbook locally. No Excel automation, formulas or external links."""
import ctypes
from decimal import Decimal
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
        if pictures and budget is not None and reason is None:
            errors.append("缺少理由列")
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
            if reason is not None and not str(row[reason] or "").strip():
                errors.append(f"第{n}行理由为空")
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
