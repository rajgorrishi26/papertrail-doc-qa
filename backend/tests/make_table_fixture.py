# Generates a ruled-table PDF fixture for M3-F2 (table path) testing:
# page 1 = a proper ruled financial table (grid lines + aligned text),
# page 2 = prose. Drawn with Pillow; saved as a 2-page PDF.
from PIL import Image, ImageDraw, ImageFont

W, H = 1240, 1600
WHITE = (255, 255, 255)
INK = (20, 20, 20)
LINE = (60, 60, 60)

try:
    font_l = ImageFont.truetype("arial.ttf", 34)
    font_m = ImageFont.truetype("arial.ttf", 28)
    font_h = ImageFont.truetype("arialbd.ttf", 40)
except Exception:
    font_l = font_m = font_h = ImageFont.load_default()


def new_page():
    img = Image.new("RGB", (W, H), WHITE)
    return img, ImageDraw.Draw(img)


# ---- Page 1: ruled financial table ----
img, d = new_page()
d.text((80, 60), "Sample Industries Ltd — Operating Expenses", font=font_h, fill=INK)

cols = [80, 560, 820, 1080]          # column x positions (grid lines here)
rows_y = [200, 280, 360, 440, 520]   # row y positions
data = [
    ["Company", "2021", "2022", "2023"],
    ["Alpha Corp", "1,200", "1,450", "1,700"],
    ["Beta Industries", "980", "1,020", "1,110"],
    ["Gamma LLC", "2,300", "2,450", "2,700"],
]
# grid lines
for x in cols:
    d.line([(x, rows_y[0]), (x, rows_y[-1])], fill=LINE, width=3)
for y in rows_y:
    d.line([(cols[0], y), (cols[-1], y)], fill=LINE, width=3)

# header row
for i, head in enumerate(data[0]):
    d.text((cols[i] + 12, rows_y[0] + 24), head, font=font_m, fill=INK)
# data rows
for r, row in enumerate(data[1:], start=1):
    for c, val in enumerate(row):
        d.text((cols[c] + 12, rows_y[r] + 24), val, font=font_m, fill=INK)

d.text((80, 600), "All figures in thousands of USD. Unaudited management accounts.",
       font=font_m, fill=(90, 90, 90))
page1 = img

# ---- Page 2: prose ----
img2, d2 = new_page()
d2.text((80, 60), "Fiscal Year 2025 — Performance Summary", font=font_h, fill=INK)
lines = [
    "Fiscal year 2025 marked the strongest performance in the",
    "company's history. Annual revenue reached 3,456,789 USD with",
    "a net profit margin of 21.5 percent, up from 18.3 percent in",
    "the prior year.",
    "",
    "Research and development spending increased to 850,000 USD,",
    "reflecting continued investment in automation and quality.",
    "",
    "Management flagged supplier concentration as the primary",
    "supply-chain risk for the coming fiscal year.",
]
y = 180
for ln in lines:
    d2.text((80, y), ln, font=font_l, fill=INK)
    y += 60
page2 = img2

# ---- save as 2-page PDF ----
page1.save(
    "backend/tests/fixtures/ruled_table_2pages.pdf",
    save_all=True,
    append_images=[page2],
    resolution=100,
)
print("written: backend/tests/fixtures/ruled_table_2pages.pdf")
