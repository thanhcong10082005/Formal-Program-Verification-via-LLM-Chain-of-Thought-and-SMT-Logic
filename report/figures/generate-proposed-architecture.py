from pathlib import Path
from html import escape
import cairosvg

OUT = Path(__file__).resolve().parent
W, H = 1900, 2230
parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10" fill="none" stroke="#39424e" stroke-width="1.4"/></marker></defs>
<rect width="{W}" height="{H}" fill="white"/>
<g font-family="Times New Roman, Times, serif" fill="#171717">''']

def text(x,y,lines,size=28,bold=False,gap=33,color='#171717'):
    for i,line in enumerate(lines):
        yy=y+(i-(len(lines)-1)/2)*gap
        parts.append(f'<text x="{x}" y="{yy}" text-anchor="middle" dominant-baseline="middle" font-size="{size}" font-weight="{"bold" if bold else "normal"}" fill="{color}">{escape(line)}</text>')

def box(x,y,w,h,lines,kind='normal',size=28):
    fill,stroke,dash={'normal':('#f0f5fc','#405e85',''), 'trusted':('#fff2f2','#a92c2c',''), 'llm':('#fff9e8','#bd8429','9 6'), 'result':('#edf8ef','#378044',''), 'unknown':('#f5f2fa','#80628e','')}[kind]
    parts.append(f'<rect x="{x-w/2}" y="{y-h/2}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2.5" stroke-dasharray="{dash}"/>')
    text(x,y,lines,size)

def decision(x,y,w,h,lines,size=27):
    parts.append(f'<polygon points="{x},{y-h/2} {x+w/2},{y} {x},{y+h/2} {x-w/2},{y}" fill="#f4eafa" stroke="#83519c" stroke-width="2.6"/>')
    text(x,y,lines,size,bold=True)

def arrow(points,label=None,lx=0,ly=0,dashed=False):
    coords=' '.join(f'{x},{y}' for x,y in points)
    parts.append(f'<polyline points="{coords}" fill="none" stroke="#39424e" stroke-width="2" stroke-dasharray="{"8 6" if dashed else "none"}" marker-end="url(#arrow)"/>')
    if label: text(lx,ly,[label],23)

def group(x,y,w,h,title):
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="13" fill="none" stroke="#a9b5c5" stroke-width="1.7" stroke-dasharray="10 7"/>')
    text(x+w/2,y+30,[title],27,True,color='#40546f')

text(950,38,['PROPOSED VERIFICATION PIPELINE'],36,True)
box(330,130,500,105,['Mã nguồn Python','Kèm tiền điều kiện nếu có'])
box(1040,130,580,105,['CoT + biểu thức logic ứng viên','Câu mô tả · vị trí dòng · biểu thức'])

group(50,225,560,675,'A. MÔ HÌNH HÓA CHƯƠNG TRÌNH')
group(690,225,1130,675,'B. KIỂM TRA BẢN DỊCH')
group(690,950,1130,380,'')
text(1450,980,['C. NEO VÀO CODE (AST ANCHOR GATE)'],25,True,color='#40546f')
group(50,1380,1770,660,'D. KIỂM CHỨNG & CHỨNG CỨ')

box(330,335,480,110,['Safe Subset Filter','Parse AST · lọc cú pháp hỗ trợ'],'trusted')
box(330,505,480,110,['AST Canonicalization','NodeId: hàm · dòng · cột · loại nút'],'trusted',27)
box(330,695,480,150,['Trusted Symbolic Executor','Trạng thái SSA · điều kiện đường đi','Quan hệ chuyển trạng thái Rπ'],'trusted')
text(330,842,['AST + các trạng thái trước câu lệnh'],26)

box(1040,335,540,110,['Parse biểu thức thành AST','Kiểm tra cú pháp và phép toán hỗ trợ'],'trusted',27)
box(1570,335,400,110,['LLM sửa cú pháp','Tối đa một lượt'],'llm')
box(1040,505,540,105,['LLM dịch ngược biểu thức','Biểu thức → câu mô tả'],'llm')
decision(1040,690,530,190,['Đối chiếu nghĩa đạt?','Kéo theo hai chiều','Phủ định · điều kiện · phạm vi'],26)
box(1570,650,400,115,['Dịch độc lập từ câu CoT','Không xem biểu thức cũ'],'llm',26)
box(1570,815,400,105,['Dịch ngược & đối chiếu lại','Kiểm tra ứng viên thay thế'],'llm',26)
text(1020,848,['Mẫu phủ định guard nhận diện được:','kiểm tra thêm tương đương bằng Z3'],24)

box(1040,1045,565,100,['1. Chọn đúng một câu lệnh AST','Dòng phải định danh duy nhất một nút'],'trusted',27)
box(1040,1185,565,105,['2. Kiểm tra biến tại vị trí neo','Tham số / biến chắc chắn đã khởi tạo'],'trusted',27)
box(1570,1170,400,135,['Claim đã neo:','NodeId + biểu thức C(s)','Trạng thái ngay trước câu lệnh'],size=26)

box(330,1510,480,140,['Hỗ trợ vòng lặp khi cần','Bất biến · quy nạp','Spacer / CHC'],'trusted')
box(330,1760,480,135,['Tổng hợp các đường đi','Chỉ xác nhận đúng khi đủ bao phủ','hoặc có chứng minh vòng lặp'],'trusted',26)
decision(1040,1505,530,150,['Query 1: Rπ AND A','Đường đi có thể đạt tới?'],28)
box(1570,1505,400,100,['UNSAT: bỏ qua đường π','Tiếp tục các đường còn lại'],size=26)
decision(1040,1710,530,165,['Query 2: tìm vi phạm','Rπ AND A AND NOT C','Có nghiệm?'],26)
box(1570,1710,400,130,['SAT → phản ví dụ ứng viên','CPython Replay','Xác nhận đầu vào và lần vi phạm'],'trusted',26)
box(1040,1925,540,100,['Tổng hợp kết quả từng claim','Khả đạt · bao phủ · chứng cứ'],'trusted',27)
box(1570,1925,400,115,['UNKNOWN','Lỗi / thiếu bằng chứng / timeout','Replay không xác nhận'],kind='unknown',size=25)
box(950,2120,1160,105,['Kết quả theo câu: TRUE / FALSE / UNKNOWN','Câu nguồn · biểu thức đã dùng · vị trí neo · chứng minh / phản ví dụ'],'result',29)

# Luồng mã nguồn.
arrow([(330,182.5),(330,280)])
arrow([(330,390),(330,450)])
arrow([(330,560),(330,620)])
arrow([(570,505),(640,505),(640,1045),(757.5,1045)],'AST + NodeId',634,930)
arrow([(330,770),(330,808)])
arrow([(610,842),(655,842),(655,1505),(775,1505)],'Rπ + A',708,1450)
arrow([(330,866),(330,1440)])
# Luồng biểu thức và sửa cú pháp.
arrow([(1040,182.5),(1040,280)])
arrow([(1310,335),(1370,335)],'Lỗi',1340,310)
arrow([(1570,390),(1570,425),(1280,425),(1280,452.5)],'Parse lại đạt',1460,406)
arrow([(1040,390),(1040,452.5)],'Đạt',1090,421)
arrow([(1040,557.5),(1040,595)])
arrow([(1305,690),(1330,690),(1330,650),(1370,650)],'Chưa đạt',1337,602)
arrow([(1570,707.5),(1570,762.5)])
arrow([(1040,785),(1040,802)])
arrow([(1040,885),(1040,995)],'Đạt đối chiếu',1145,927)
arrow([(1570,867.5),(1570,927),(1130,927),(1130,995)],'Đạt',1460,908)
# Không đủ bằng chứng chuyển về UNKNOWN theo đường bên phải.
arrow([(1770,335),(1865,335),(1865,1925),(1770,1925)],dashed=True)
text(1803,430,['Lỗi'],22)
arrow([(1770,815),(1865,815)],'Chưa đạt',1798,786,dashed=True)
# Neo cấu trúc và biến.
arrow([(1040,1095),(1040,1132.5)])
arrow([(1322.5,1045),(1865,1045)],'Vị trí không hợp lệ',1575,1017,dashed=True)
arrow([(1322.5,1185),(1370,1185)],'Đạt',1348,1150)
arrow([(1040,1237.5),(1040,1305),(1865,1305)],'Biến / biểu thức không hỗ trợ',1570,1282,dashed=True)
arrow([(1570,1237.5),(1570,1350),(1040,1350),(1040,1430)],'Claim đã neo',1260,1350)
# Hai truy vấn và nhánh chứng cứ.
arrow([(1040,1580),(1040,1627.5)],'SAT',1102,1607)
arrow([(1305,1505),(1370,1505)],'UNSAT',1345,1475)
arrow([(1570,1555),(1570,1605),(1795,1605),(1795,1988),(1260,1988),(1260,1975)])
arrow([(570,1510),(725,1510),(725,1680),(775,1680)],'Chứng minh vòng lặp',520,1625)
arrow([(1305,1710),(1370,1710)],'SAT',1340,1680)
arrow([(1040,1792.5),(1040,1875)],'UNSAT trên các đường đạt',1225,1833)
arrow([(570,1760),(680,1760),(680,1925),(770,1925)],'Đủ bao phủ?',632,1875)
arrow([(1570,1775),(1570,1812),(1290,1812),(1290,1875)],'Replay xác nhận',1565,1800)
arrow([(1770,1710),(1865,1710)],dashed=True)
arrow([(1305,1505),(1335,1505),(1335,1396),(1865,1396)],'Timeout / chưa quyết định',1595,1415,dashed=True)
arrow([(1040,1975),(1040,2067.5)])
arrow([(1570,1982.5),(1570,2120),(1530,2120)])
text(950,2205,['Khung đỏ: xử lý bằng chương trình / công cụ hình thức. Khung cam nét đứt: bước dùng LLM. A: tiền điều kiện; C: claim.'],25)
parts.append('</g></svg>')
svg='\n'.join(parts)
(OUT/'proposed-architecture.svg').write_text(svg)
cairosvg.svg2png(bytestring=svg.encode(),write_to=str(OUT/'proposed-architecture.png'),output_width=2850,output_height=3345)
cairosvg.svg2pdf(bytestring=svg.encode(),write_to=str(OUT/'proposed-architecture.pdf'))
print(OUT/'proposed-architecture.pdf')
