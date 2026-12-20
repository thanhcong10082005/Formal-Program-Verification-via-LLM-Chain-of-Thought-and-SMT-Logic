"""Render the two-stage workflow in Figure 4.1 as vector artwork."""

import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent
W, H = 1120, 920
INK = "#182f49"
EDGE = "#466079"
parts = [
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
    f'viewBox="0 0 {W} {H}" role="img" aria-labelledby="title">',
    '<title id="title">Kiểm chứng mô tả hành vi với cổng đối chiếu 2/3</title>',
    f'<rect width="{W}" height="{H}" fill="white"/>',
    '<g font-family="Arial, Helvetica, sans-serif">',
]


def text(x, y, line, size=23, *, color=INK, bold=False):
    weight = "bold" if bold else "normal"
    parts.append(
        f'<text x="{x}" y="{y}" text-anchor="middle" font-size="{size}" '
        f'font-weight="{weight}" fill="{color}">{escape(line)}</text>'
    )


def rect(x, y, width, height, fill, stroke):
    parts.append(
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" '
        f'rx="13" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    )


def down(x, y, end):
    parts.append(
        f'<path d="M{x} {y} V{end - 12}" stroke="{EDGE}" stroke-width="3"/>'
        f'<path d="M{x - 8} {end - 15} h16 l-8 15 Z" fill="{EDGE}"/>'
    )


def stage(y, title, accent, tint, left, right):
    rect(6, y, 1108, 169, tint, accent)
    text(560, y + 38, title, 27, color=accent, bold=True)
    parts.append(
        f'<path d="M32 {y + 56} h1056 M560 {y + 74} v75" fill="none" '
        f'stroke="{accent}" stroke-opacity=".45" stroke-width="1.6"/>'
    )
    for x, column in ((284, left), (836, right)):
        for i, line in enumerate(column):
            text(x, y + 89 + 30 * i, line, bold=i == 0)


def verdict(x, label, color, tint, detail):
    rect(x - 176, 770, 352, 143, tint, color)
    text(x, 807, label, 27, color=color, bold=True)
    for i, line in enumerate(detail):
        text(x, 847 + 31 * i, line, 22)


rect(6, 5, 1108, 59, INK, INK)
text(
    560,
    44,
    "Mã Python và miền đầu vào [−12, 12] cho từng tham số",
    26,
    color="white",
    bold=True,
)
down(560, 65, 105)
stage(
    106,
    "Tầng 1   ·   Sinh câu và đối chiếu nghĩa",
    "#835014",
    "#fffbf0",
    [
        "MiniCPM sinh câu và biểu thức",
        "Giữ câu gốc, sửa cú pháp nếu cần",
        "và dịch ngược biểu thức sang tiếng Anh.",
    ],
    [
        "Ít nhất 2 trong 3 mô hình đồng ý",
        "Nếu chưa đạt, dịch lại độc lập",
        "và đối chiếu bản thay thế.",
    ],
)
down(560, 276, 318)
stage(
    319,
    "Tầng 2   ·   Neo biểu thức được duyệt và kiểm chứng",
    "#1c5489",
    "#f3f8ff",
    [
        "Xác định nút AST và phạm vi biến",
        "Dựng điều kiện đường đi và trạng thái",
        "trước mỗi lần ghé dòng đích.",
    ],
    [
        "Z3 kiểm tra khả đạt và tìm vi phạm",
        "Với vòng lặp, có thể dùng bất biến",
        "quy nạp hoặc Z3/Spacer.",
    ],
)
down(560, 489, 531)
stage(
    532,
    "Kiểm tra bằng chứng trên CPython",
    "#106461",
    "#effaf8",
    [
        "Chạy lại phản ví dụ từ Z3",
        "Dùng đầu vào từ mô hình để xác nhận",
        "vi phạm tại đúng vị trí neo.",
    ],
    [
        "Thử thêm tối đa 40 bộ đầu vào",
        "Nếu có vi phạm, bác bỏ câu kể cả khi",
        "kết quả ban đầu là VERIFIED.",
    ],
)
parts.append(
    f'<path d="M560 702 V735 M184 735 H936" stroke="{EDGE}" stroke-width="3" fill="none"/>'
)
for center in (184, 560, 936):
    down(center, 734, 769)
verdict(
    184, "TRUE", "#18623e", "#eff9f2", ["VERIFIED và không có", "phản ví dụ bổ sung"]
)
verdict(
    560, "FALSE", "#943b35", "#fff4f2", ["Có vi phạm đã xác nhận", "hoặc UNREACHABLE"]
)
verdict(
    936,
    "UNKNOWN",
    "#54487d",
    "#f7f5fc",
    ["Chưa xác nhận bản dịch", "hoặc thiếu bằng chứng"],
)
parts.append("</g></svg>")

svg = "\n".join(parts)
svg_path = OUT / "proposed-architecture.svg"
pdf_path = OUT / "proposed-architecture.pdf"
svg_path.write_text(svg, encoding="utf-8")

try:
    import cairosvg

    cairosvg.svg2pdf(bytestring=svg.encode("utf-8"), write_to=str(pdf_path))
except ImportError:
    chrome = (
        shutil.which("google-chrome")
        or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    )
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory) / "architecture.html"
        tmp_path.write_text(
            "<!doctype html><html><head><meta charset='utf-8'><style>"
            f"@page {{ size: {W}px {H}px; margin: 0; }}"
            f"html, body {{ margin: 0; padding: 0; width: {W}px; height: {H}px; overflow: hidden; print-color-adjust: exact; }}"
            f"svg {{ display: block; width: {W}px; height: {H}px; }}"
            f"</style></head><body>{svg}</body></html>",
            encoding="utf-8",
        )
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--disable-background-networking",
                f"--user-data-dir={directory}/profile",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                tmp_path.as_uri(),
            ],
            check=True,
        )

print(pdf_path)
