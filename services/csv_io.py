import csv
import io
from urllib.parse import quote

from flask import Response


def read_csv_upload(upload):
    if upload is None or not (upload.filename or "").strip():
        return None, None, "请选择要导入的 CSV 文件"
    filename = upload.filename.strip()
    if not filename.lower().endswith(".csv"):
        return None, filename, "请上传 .csv 格式的文件"
    raw = upload.read()
    if not raw:
        return None, filename, "CSV 文件为空"
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        encodings = ("utf-16", "utf-8-sig", "gb18030")
    else:
        encodings = ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            return raw.decode(encoding), filename, None
        except UnicodeDecodeError:
            continue
    return None, filename, "CSV 文件编码无法识别，请使用 UTF-8 或 GBK 编码"


def csv_text(headers, rows):
    buffer = io.StringIO(newline="")
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def csv_response(headers, rows, filename, fallback):
    response = Response(
        csv_text(headers, rows).encode("utf-8"),
        mimetype="text/csv; charset=utf-8",
    )
    clean_name = (filename or "").replace("\r", " ").replace("\n", " ").strip()
    response.headers["Content-Disposition"] = (
        'attachment; filename="%s"; ' % fallback
        + "filename*=UTF-8''" + quote(clean_name or fallback)
    )
    return response
