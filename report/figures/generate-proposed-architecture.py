from html import escape
from pathlib import Path
import shutil
import subprocess
import tempfile

OUT = Path(__file__).resolve().parent
W, H = 1900, 1420
parts = [
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n'
    '<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto">'
    '<path d="M0,0 L10,5 L0,10" fill="none" stroke="#39424e" stroke-width="1.6"/></marker></defs>\n'
    f'<rect width="{W}" height="{H}" fill="white"/>\n'
    '<g font-family="Times New Roman, Times, serif" fill="#171717">'
]


def text(x, y, lines, size=23, bold=False, gap=28, color="#171717"):
    weight = "bold" if bold else "normal"
    for i, line in enumerate(lines):
        yy = y + (i - (len(lines) - 1) / 2) * gap
        parts.append(
            f'<text x="{x}" y="{yy}" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="{size}" font-weight="{weight}" fill="{color}">{escape(line)}</text>'
        )


def label_pill(x, y, txt, size=19, color="#1f2937"):
    w = max(48, int(len(txt) * size * 0.56) + 16)
    h = size + 10
    parts.append(
        f'<rect x="{x - w / 2}" y="{y - h / 2}" width="{w}" height="{h}" rx="4" '
        'fill="white" fill-opacity="0.92" stroke="none"/>'
    )
    text(x, y, [txt], size=size, color=color)


def box(x, y, w, h, lines, kind="normal", size=23, bold_first=True):
    palette = {
        "normal": ("#f0f5fc", "#405e85", ""),
        "trusted": ("#fff2f2", "#a92c2c", ""),
        "llm": ("#fff9e8", "#bd8429", "9 6"),
        "decision": ("#f4eafa", "#83519c", ""),
        "result": ("#edf8ef", "#378044", ""),
        "unknown": ("#f5f2fa", "#80628e", ""),
    }
    fill, stroke, dash = palette[kind]
    rx = 16 if kind == "decision" else 10
    sw = 2.8 if kind == "decision" else 2.3
    parts.append(
        f'<rect x="{x - w / 2}" y="{y - h / 2}" width="{w}" height="{h}" rx="{rx}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-dasharray="{dash}"/>'
    )
    if bold_first and len(lines) > 1:
        gap = 28
        for i, line in enumerate(lines):
            yy = y + (i - (len(lines) - 1) / 2) * gap
            wgt = "bold" if i == 0 else "normal"
            sz = size if i == 0 else size - 2
            parts.append(
                f'<text x="{x}" y="{yy}" text-anchor="middle" dominant-baseline="middle" '
                f'font-size="{sz}" font-weight="{wgt}" fill="#171717">{escape(line)}</text>'
            )
    else:
        text(x, y, lines, size, bold=bold_first)


def arrow(points, label=None, lx=0, ly=0, dashed=False, size=19):
    coords = " ".join(f"{x},{y}" for x, y in points)
    dash = "7 5" if dashed else "none"
    parts.append(
        f'<polyline points="{coords}" fill="none" stroke="#39424e" stroke-width="2" '
        f'stroke-dasharray="{dash}" marker-end="url(#arrow)"/>'
    )
    if label:
        label_pill(lx, ly, label, size=size)


def group(x, y, w, h, title, title_x=None):
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="none" '
        'stroke="#a9b5c5" stroke-width="1.7" stroke-dasharray="9 6"/>'
    )
    if title:
        tx = title_x if title_x is not None else x + w / 2
        text(tx, y + 25, [title], 22, True, color="#40546f")


# Title & Inputs
text(950, 32, ["PROPOSED VERIFICATION PIPELINE"], 32, True)
box(320, 108, 500, 74, ["Mã nguồn Python", "Kèm tiền điều kiện A (nếu có)"], "normal", 23)
box(1205, 108, 760, 74, ["Câu CoT + biểu thức logic ứng viên", "Câu mô tả trạng thái · vị trí dòng L · biểu thức C"], "normal", 23)

# Groups
group(50, 180, 540, 360, "A. MÔ HÌNH HÓA CHƯƠNG TRÌNH")
group(640, 180, 1130, 360, "B. ĐỐI CHIẾU NGHĨA BẢN DỊCH")
group(50, 605, 1720, 140, "C. CỔNG NEO AST (AST ANCHOR GATE)", title_x=1415)
group(50, 815, 1720, 430, "D. KIỂM CHỨNG HÌNH THỨC & CHỨNG CỨ", title_x=310)

# Block A
box(320, 275, 480, 92, ["1. Safe Subset & AST Canonicalization", "Lọc cú pháp · NodeId (hàm · dòng · cột · loại)"], "trusted", 22)
box(320, 445, 480, 106, ["2. Trusted Symbolic Executor", "Trạng thái SSA · điều kiện đường đi", "Quan hệ chuyển trạng thái Rπ"], "trusted", 22)

# Block B
box(920, 275, 490, 92, ["Lọc câu & kiểm tra cú pháp biểu thức", "Phạm vi trạng thái · cú pháp hỗ trợ"], "trusted", 22)
box(1510, 275, 430, 92, ["LLM sửa cú pháp (≤ 1 lượt)", "Giữ nguyên nghĩa câu nguồn"], "llm", 22)
box(920, 445, 490, 112, ["Đối chiếu nghĩa đạt?", "Dịch ngược · kéo theo 2 chiều", "Mẫu phủ định guard: AST + Z3"], "decision", 22)
box(1510, 445, 430, 112, ["Dịch độc lập từ câu CoT", "Dịch ngược & đối chiếu lại", "(không xem biểu thức cũ)"], "llm", 22)

# Block C
box(520, 692, 860, 72, ["1. Định danh duy nhất 1 nút AST tại dòng L   ·   2. Kiểm tra biến chắc chắn đã khởi tạo trước L"], "trusted", 21, bold_first=False)
box(1415, 692, 570, 72, ["Claim đã neo: NodeId + biểu thức C(s)"], "normal", 22, bold_first=True)

# Block D - Top row
box(245, 940, 340, 112, ["Hỗ trợ vòng lặp (khi cần)", "Bất biến quy nạp · Spacer / CHC", "Kiểm tra độ bao phủ đường đi"], "trusted", 21)
box(675, 940, 350, 112, ["Query 1: Khả đạt?", "Rπ ∧ A có nghiệm (SAT)?", "Tách nhánh chết (vacuous truth)"], "decision", 21)
box(1125, 940, 360, 112, ["Query 2: Tìm vi phạm?", "Rπ ∧ A ∧ ¬C có nghiệm (SAT)?", "Tìm mô hình phản ví dụ"], "decision", 21)
box(1565, 940, 340, 112, ["CPython Replay", "Chạy lại đầu vào từ Z3", "Xác nhận vi phạm tại vị trí neo"], "trusted", 21)

# Block D - Bottom row
box(825, 1170, 870, 92, ["Tổng hợp kết quả từng claim", "Đủ bao phủ / bất biến → VERIFIED  ·  Replay đúng → CE  ·  Mọi đường UNSAT → UNREACHABLE"], "trusted", 20)
box(1565, 1170, 340, 92, ["UNKNOWN", "Lỗi / trượt đối chiếu / timeout /", "replay chưa xác nhận"], "unknown", 21)

# Final Output
box(950, 1320, 1120, 74, ["Phán quyết theo câu:   TRUE  /  FALSE  /  UNKNOWN", "Câu nguồn · biểu thức đã kiểm chứng · vị trí neo · chứng minh / phản ví dụ"], "result", 24)

# --- ARROWS ---
arrow([(320, 145), (320, 229)])
arrow([(920, 145), (920, 229)])

# Block A
arrow([(320, 321), (320, 392)])
arrow([(320, 498), (320, 656)], "AST + NodeId + Scope", 445, 572)
arrow([(80, 445), (22, 445), (22, 782), (675, 782), (675, 884)], "Rπ + A", 350, 782)

# Block B
arrow([(1165, 275), (1295, 275)], "Lỗi", 1230, 255)
arrow([(1510, 321), (1510, 358), (1055, 358), (1055, 389)], "Parse đạt", 1295, 358)
arrow([(920, 321), (920, 389)], "Đạt", 952, 355)
arrow([(1165, 445), (1295, 445)], "Chưa đạt", 1230, 425)

# Merge B3 and B4 into ONE single arrow dropping into Block C at x=580
parts.append('<polyline points="1510,501 1510,572 920,572" fill="none" stroke="#39424e" stroke-width="2"/>')
label_pill(1220, 572, "Bản thay thế đạt", size=19)
parts.append('<polyline points="920,501 920,572" fill="none" stroke="#39424e" stroke-width="2"/>')
arrow([(920, 572), (580, 572), (580, 656)], "Đạt đối chiếu", 755, 572)

# Right UNKNOWN bus
arrow([(1725, 275), (1845, 275), (1845, 1170), (1735, 1170)], "Lỗi", 1785, 255, dashed=True)
arrow([(1725, 445), (1845, 445)], "Chưa đạt", 1785, 425, dashed=True)

# Block C
arrow([(950, 692), (1130, 692)], "Đạt", 1040, 672)
arrow([(950, 712), (1010, 712), (1010, 782), (1845, 782)], "Vị trí / biến không hợp lệ (UNSUPPORTED)", 1515, 782, dashed=True)
arrow([(1415, 728), (1415, 762), (735, 762), (735, 884)], "Claim đã neo", 1130, 762)

# Block D
arrow([(415, 940), (500, 940)], "Vòng lặp", 458, 920, size=18)
arrow([(850, 940), (945, 940)], "SAT", 898, 920)
arrow([(1305, 940), (1395, 940)], "SAT", 1350, 920)
arrow([(245, 996), (245, 1170), (390, 1170)], "Đủ bao phủ", 245, 1082)
arrow([(675, 996), (675, 1124)], "Mọi đường UNSAT", 675, 1060, dashed=True)
arrow([(1125, 996), (1125, 1124)], "UNSAT", 1125, 1060)
arrow([(1485, 996), (1485, 1060), (1220, 1060), (1220, 1124)], "Replay xác nhận", 1355, 1060)
arrow([(1595, 996), (1595, 1124)], "Chưa xác nhận", 1630, 1060, dashed=True)
arrow([(1125, 884), (1125, 862), (1845, 862)], "Timeout", 1785, 845, dashed=True)

# To Final Output
arrow([(825, 1216), (825, 1283)])
arrow([(1565, 1216), (1565, 1320), (1510, 1320)])

# Legend
text(950, 1392, ["Khung đỏ: xử lý xác định / công cụ hình thức.   Khung cam nét đứt: bước dùng LLM.   Khung tím: điểm quyết định.   A: tiền điều kiện; C: claim."], 20, color="#475569")
parts.append("</g></svg>")

svg = "\n".join(parts)
svg_path = OUT / "proposed-architecture.svg"
pdf_path = OUT / "proposed-architecture.pdf"
svg_path.write_text(svg, encoding="utf-8")

try:
    import cairosvg

    cairosvg.svg2pdf(bytestring=svg.encode("utf-8"), write_to=str(pdf_path))
except ImportError:
    chrome = shutil.which("google-chrome") or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(
            f"<!doctype html><html><head><meta charset='utf-8'><style>"
            f"@page {{ size: {W}px {H}px; margin: 0; }}"
            f"html, body {{ margin: 0; padding: 0; width: {W}px; height: {H}px; overflow: hidden; }}"
            f"svg {{ display: block; width: {W}px; height: {H}px; }}"
            f"</style></head><body>{svg}</body></html>"
        )
        tmp_path = Path(tmp.name)
    try:
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                tmp_path.as_uri(),
            ],
            check=True,
        )
    finally:
        tmp_path.unlink(missing_ok=True)

print(pdf_path)
