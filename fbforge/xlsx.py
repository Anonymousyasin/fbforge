# fbforge/fbforge/xlsx.py
import re
import threading
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, unescape

LOCK = threading.Lock()
HEADER = ("uid", "pass", "cookies")
SHEET = "xl/worksheets/sheet1.xml"


def _cell(ref, value):
    return (
        f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">'
        f"{escape(str(value))}</t></is></c>"
    )


def _row(index, values):
    cells = "".join(
        _cell(f"{chr(65 + position)}{index}", value)
        for position, value in enumerate(values)
    )
    return f'<row r="{index}">{cells}</row>'


def _sheet(rows):
    body = "".join(_row(index + 1, row) for index, row in enumerate(rows))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<cols><col min="1" max="1" width="20" customWidth="1"/>'
        '<col min="2" max="2" width="22" customWidth="1"/>'
        '<col min="3" max="3" width="120" customWidth="1"/></cols>'
        f"<sheetData>{body}</sheetData></worksheet>"
    )


def _write(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="accounts" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>"
        ),
        SHEET: _sheet(rows),
    }
    temporary = path.with_suffix(".tmp")
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    temporary.replace(path)


def read_rows(path):
    target = Path(path)
    if not target.exists():
        return []
    try:
        with zipfile.ZipFile(target) as archive:
            raw = archive.read(SHEET).decode("utf-8", "ignore")
    except Exception:
        return []
    rows = []
    for match in re.finditer(r"<row\b[^>]*>(.*?)</row>", raw, re.S):
        values = []
        for cell in re.finditer(r"<c\b[^>]*>(.*?)</c>", match.group(1), re.S):
            text = re.search(r"<t\b[^>]*>(.*?)</t>", cell.group(1), re.S)
            values.append(unescape(text.group(1)) if text else "")
        if values:
            rows.append(values)
    return rows


def append_account(path, uid, password, cookie_header):
    uid = str(uid or "").strip()
    if not uid:
        return False
    with LOCK:
        rows = read_rows(path)
        if not rows:
            rows = [list(HEADER)]
        if any((row and str(row[0]).strip() == uid) for row in rows[1:]):
            return False
        rows.append([uid, str(password or ""), str(cookie_header or "")])
        _write(path, rows)
    return True


def count(path):
    rows = read_rows(path)
    return max(0, len(rows) - 1)
