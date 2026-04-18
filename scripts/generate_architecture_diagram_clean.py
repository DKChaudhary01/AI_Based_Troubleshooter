from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "docs"
OUTPUT_PATH = OUTPUT_DIR / "ctrl-you-architecture-flow-clean-v3.png"

W = 1600
H = 920
BG = "#050912"
GRID = "#0f1c2c"
TEXT = "#eef4ff"
MUTED = "#93a5c1"
PANEL = "#0a1220"
PANEL_2 = "#0d1726"
CYAN = "#00e6d2"
BLUE = "#52a8ff"
GREEN = "#35d68a"
PURPLE = "#9ba7ff"
YELLOW = "#ffd166"


def font(name: str, size: int):
    path = Path("C:/Windows/Fonts") / name
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


TITLE = font("segoeuib.ttf", 42)
SUB = font("segoeui.ttf", 20)
LABEL = font("segoeuib.ttf", 26)
BODY = font("segoeui.ttf", 18)
SMALL = font("consola.ttf", 16)


def glow(draw_surface: Image.Image, box, color: str, radius: int = 22):
    layer = Image.new("RGBA", draw_surface.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(box, radius=26, fill=color)
    layer = layer.filter(ImageFilter.GaussianBlur(radius))
    draw_surface.alpha_composite(layer)


def add_card(base: Image.Image, draw: ImageDraw.ImageDraw, box, accent, title, subtitle, chips):
    glow(base, (box[0] + 10, box[1] + 14, box[2] - 10, box[3] - 6), accent, radius=18)
    draw.rounded_rectangle(box, radius=26, fill=PANEL, outline=accent, width=3)
    draw.text((box[0] + 26, box[1] + 24), title, font=LABEL, fill=TEXT)
    draw.text((box[0] + 26, box[1] + 64), subtitle, font=BODY, fill=MUTED)

    chip_x = box[0] + 26
    chip_y = box[1] + 112
    for chip in chips:
        chip_w = int(draw.textlength(chip, font=SMALL) + 34)
        draw.rounded_rectangle((chip_x, chip_y, chip_x + chip_w, chip_y + 30), radius=15, fill=PANEL_2, outline=accent, width=2)
        draw.text((chip_x + 17, chip_y + 7), chip, font=SMALL, fill=TEXT)
        chip_x += chip_w + 12


def arrow(draw: ImageDraw.ImageDraw, start, end, color, label=None):
    sx, sy = start
    ex, ey = end
    draw.line([start, end], fill=color, width=6)
    if abs(ex - sx) > abs(ey - sy):
        direction = 1 if ex > sx else -1
        draw.polygon([(ex, ey), (ex - 18 * direction, ey - 10), (ex - 18 * direction, ey + 10)], fill=color)
    else:
        direction = 1 if ey > sy else -1
        draw.polygon([(ex, ey), (ex - 10, ey - 18 * direction), (ex + 10, ey - 18 * direction)], fill=color)

    if label:
        lx = (sx + ex) / 2
        ly = (sy + ey) / 2
        label_w = int(draw.textlength(label, font=SMALL) + 30)
        draw.rounded_rectangle((lx - label_w / 2, ly - 18, lx + label_w / 2, ly + 18), radius=12, fill=PANEL_2, outline=color, width=2)
        draw.text((lx - draw.textlength(label, font=SMALL) / 2, ly - 8), label, font=SMALL, fill=TEXT)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    base = Image.new("RGBA", (W, H), BG)
    draw = ImageDraw.Draw(base)

    for x in range(0, W, 72):
        draw.line((x, 0, x, H), fill=GRID, width=1)
    for y in range(0, H, 72):
        draw.line((0, y, W, y), fill=GRID, width=1)

    draw.rounded_rectangle((28, 24, W - 28, H - 24), radius=34, outline="#17304a", width=2)

    draw.text((64, 52), "CTRL + U System Flow", font=TITLE, fill=TEXT)
    draw.text((66, 108), "A cleaner view of how the desktop app, backend, AI models, and local database work together.", font=SUB, fill=MUTED)

    user = (74, 240, 356, 430)
    app = (430, 210, 860, 470)
    backend = (920, 210, 1310, 470)
    ai = (1180, 560, 1512, 760)
    db = (782, 560, 1110, 760)
    result = (282, 590, 700, 786)

    add_card(base, draw, user, CYAN, "User + Shortcut", "Starts with normal chat or Ctrl+U capture.", ["chat", "Ctrl+U", "feedback"])
    add_card(base, draw, app, BLUE, "CTRL+YOU Desktop App", "Tauri shell + React UI for Analyzer, Chat, and History.", ["React", "Tauri", "Analyzer", "History"])
    add_card(base, draw, backend, GREEN, "Python Backend", "FastAPI handles OCR, rules, command parsing, ranking, and execution.", ["FastAPI", "OCR", "rules", "intent router"])
    add_card(base, draw, db, YELLOW, "SQLite Memory", "History, scores, fix runs, and feedback live here.", ["history", "scores", "feedback"])
    add_card(base, draw, ai, PURPLE, "AI Models", "Optional cloud reasoning and vision layer.", ["OpenAI", "Gemini", "optional cloud"])
    add_card(base, draw, result, CYAN, "Returned to User", "Ranked actions, exact commands, trusted links, and next steps.", ["actions", "manual links", "commands"])

    arrow(draw, (356, 332), (430, 332), CYAN, "chat / screenshot")
    arrow(draw, (860, 340), (920, 340), BLUE, "localhost API")
    arrow(draw, (1116, 470), (1116, 560), YELLOW, "save memory")
    arrow(draw, (1258, 470), (1328, 560), PURPLE, "model assist")
    arrow(draw, (920, 632), (700, 688), CYAN, "ranked result")
    arrow(draw, (490, 786), (490, 840), YELLOW)
    draw.rounded_rectangle((110, 820, 1490, 878), radius=20, fill=PANEL_2, outline="#244361", width=2)
    flow = (
        "Flow: User asks or presses Ctrl+U -> app captures text/image -> backend decides local fix vs AI assist -> "
        "database remembers outcomes -> UI returns the safest ranked action."
    )
    draw.text((132, 840), flow, font=BODY, fill=TEXT)

    footer = "Stack: React + Vite + Tauri (Rust) + FastAPI (Python) + SQLite + optional OpenAI/Gemini"
    draw.text((W / 2 - draw.textlength(footer, font=SMALL) / 2, 888), footer, font=SMALL, fill=MUTED)

    base.convert("RGB").save(OUTPUT_PATH, format="PNG")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()
