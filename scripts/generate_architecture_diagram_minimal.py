from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "docs"
OUTPUT_PATH = OUTPUT_DIR / "ctrl-you-architecture-minimal-v2.png"

W = 1500
H = 900
BG = "#040811"
GRID = "#0d1928"
PANEL = "#09111d"
TEXT = "#eef4ff"
MUTED = "#8d9eb7"
CYAN = "#00e6d2"
BLUE = "#53a8ff"
GREEN = "#39d98a"
PURPLE = "#98a8ff"
YELLOW = "#ffd166"


def load_font(name: str, size: int):
    path = Path("C:/Windows/Fonts") / name
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


TITLE = load_font("segoeuib.ttf", 46)
SUB = load_font("segoeui.ttf", 20)
LABEL = load_font("segoeuib.ttf", 28)
BODY = load_font("segoeui.ttf", 18)
SMALL = load_font("consola.ttf", 16)


def glow(base: Image.Image, box, color: str, blur: int = 22):
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(box, radius=28, fill=color)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    base.alpha_composite(layer)


def draw_wrapped_text(draw: ImageDraw.ImageDraw, text: str, xy, font, fill, max_width: int, line_gap: int = 6):
    x, y = xy
    words = text.split()
    lines: list[str] = []
    current = ""

    for word in words:
        candidate = word if not current else f"{current} {word}"
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)

    line_height = getattr(font, "size", 18) + line_gap
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        y += line_height
    return y


def chip(draw: ImageDraw.ImageDraw, xy, text, color):
    x, y = xy
    w = int(draw.textlength(text, font=SMALL) + 34)
    draw.rounded_rectangle((x, y, x + w, y + 32), radius=16, fill=PANEL, outline=color, width=2)
    draw.text((x + 17, y + 8), text, font=SMALL, fill=TEXT)
    return x + w + 12


def card(base: Image.Image, draw: ImageDraw.ImageDraw, box, accent, title, subtitle, chips_):
    glow(base, (box[0] + 14, box[1] + 14, box[2] - 14, box[3] - 8), accent, blur=18)
    draw.rounded_rectangle(box, radius=28, fill=PANEL, outline=accent, width=3)
    draw.text((box[0] + 28, box[1] + 28), title, font=LABEL, fill=TEXT)
    text_end_y = draw_wrapped_text(draw, subtitle, (box[0] + 28, box[1] + 74), BODY, MUTED, box[2] - box[0] - 56)
    x = box[0] + 28
    y = text_end_y + 18
    for item in chips_:
        x = chip(draw, (x, y), item, accent)


def arrow(draw: ImageDraw.ImageDraw, start, end, color, label):
    sx, sy = start
    ex, ey = end
    draw.line([start, end], fill=color, width=6)
    draw.polygon([(ex, ey), (ex - 16, ey - 10), (ex - 16, ey + 10)], fill=color)
    mx = (sx + ex) / 2
    my = (sy + ey) / 2
    w = int(draw.textlength(label, font=SMALL) + 30)
    draw.rounded_rectangle((mx - w / 2, my - 18, mx + w / 2, my + 18), radius=12, fill=PANEL, outline=color, width=2)
    draw.text((mx - draw.textlength(label, font=SMALL) / 2, my - 8), label, font=SMALL, fill=TEXT)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    base = Image.new("RGBA", (W, H), BG)
    draw = ImageDraw.Draw(base)

    for x in range(0, W, 76):
        draw.line((x, 0, x, H), fill=GRID, width=1)
    for y in range(0, H, 76):
        draw.line((0, y, W, y), fill=GRID, width=1)

    draw.rounded_rectangle((26, 24, W - 26, H - 24), radius=34, outline="#183149", width=2)

    draw.text((70, 56), "CTRL + U Core Intelligence", font=TITLE, fill=TEXT)
    draw.text((72, 118), "Minimal view: the project mainly connects user context to memory and model reasoning.", font=SUB, fill=MUTED)

    db_box = (84, 300, 430, 560)
    core_box = (500, 230, 1000, 640)
    ai_box = (1070, 300, 1416, 560)

    card(
        base,
        draw,
        db_box,
        YELLOW,
        "SQLite Database",
        "Remembers what happened before.",
        ["history", "rankings", "feedback"],
    )
    card(
        base,
        draw,
        core_box,
        CYAN,
        "CTRL+YOU",
        "Connects user context, memory, and model output.",
        ["Ctrl+U", "chat context", "safe actions", "analyzer"],
    )
    card(
        base,
        draw,
        ai_box,
        PURPLE,
        "AI Model Layer",
        "Adds reasoning and vision when cloud is available.",
        ["OpenAI", "Gemini", "vision / chat"],
    )

    arrow(draw, (430, 430), (500, 430), YELLOW, "memory in")
    arrow(draw, (1000, 430), (1070, 430), PURPLE, "reasoning out")

    draw.line((750, 640, 750, 760), fill=CYAN, width=6)
    draw.polygon([(750, 760), (740, 742), (760, 742)], fill=CYAN)

    callout = (290, 730, 1210, 820)
    draw.rounded_rectangle(callout, radius=24, fill="#0c1726", outline=CYAN, width=2)
    summary = "Database remembers. Models reason. CTRL+YOU decides the next step."
    draw_wrapped_text(draw, summary, (330, 748), BODY, TEXT, callout[2] - callout[0] - 80, line_gap=8)

    footer = "Concise architecture view for docs / pitch / README"
    draw.text((W / 2 - draw.textlength(footer, font=SMALL) / 2, 852), footer, font=SMALL, fill=MUTED)

    base.convert("RGB").save(OUTPUT_PATH, format="PNG")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()
