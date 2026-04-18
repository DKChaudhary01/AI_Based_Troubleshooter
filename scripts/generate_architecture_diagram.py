from __future__ import annotations

from pathlib import Path
from textwrap import wrap

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "docs"
OUTPUT_PATH = OUTPUT_DIR / "ctrl-you-architecture-flow.png"

WIDTH = 1800
HEIGHT = 1120
BG = "#070b12"
PANEL = "#0d1420"
PANEL_ALT = "#101b29"
GRID = "#142232"
TEXT = "#e8edf7"
MUTED = "#91a2bb"
CYAN = "#00f5d4"
BLUE = "#4ea1ff"
GREEN = "#28d98c"
YELLOW = "#ffd166"
RED = "#ff6978"
PURPLE = "#91a7ff"


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts") / name,
        Path("C:/Windows/Fonts") / name.lower(),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default()


FONT_TITLE = load_font("segoeuib.ttf", 44)
FONT_SUBTITLE = load_font("segoeui.ttf", 22)
FONT_SECTION = load_font("consolab.ttf", 20)
FONT_LABEL = load_font("segoeuib.ttf", 25)
FONT_BODY = load_font("segoeui.ttf", 19)
FONT_SMALL = load_font("consola.ttf", 16)


def draw_grid(draw: ImageDraw.ImageDraw) -> None:
    for x in range(0, WIDTH, 64):
        draw.line([(x, 0), (x, HEIGHT)], fill=GRID, width=1)
    for y in range(0, HEIGHT, 64):
        draw.line([(0, y), (WIDTH, y)], fill=GRID, width=1)


def draw_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    xy: tuple[int, int],
    font: ImageFont.ImageFont,
    fill: str,
    max_width: int,
    line_gap: int = 8,
) -> int:
    x, y = xy
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)

    line_height = font.size + line_gap if hasattr(font, "size") else 24
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        y += line_height
    return y


def draw_node(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    bullets: list[str],
    accent: str,
) -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(box, radius=28, fill=PANEL, outline=accent, width=3)
    draw.rounded_rectangle((x1 + 20, y1 + 18, x1 + 168, y1 + 54), radius=14, fill=accent)
    draw.text((x1 + 34, y1 + 25), subtitle.upper(), font=FONT_SECTION, fill=BG)
    draw.text((x1 + 24, y1 + 82), title, font=FONT_LABEL, fill=TEXT)

    y = y1 + 126
    for bullet in bullets:
        draw.ellipse((x1 + 28, y + 5, x1 + 38, y + 15), fill=accent)
        y = draw_text_block(draw, bullet, (x1 + 52, y), FONT_BODY, MUTED, x2 - x1 - 80, line_gap=7) + 12


def draw_arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    color: str,
    label: str | None = None,
    label_offset: tuple[int, int] = (0, 0),
) -> None:
    sx, sy = start
    ex, ey = end
    draw.line([start, end], fill=color, width=6)
    if abs(ex - sx) >= abs(ey - sy):
        direction = 1 if ex >= sx else -1
        tip = (ex, ey)
        wing1 = (ex - 18 * direction, ey - 10)
        wing2 = (ex - 18 * direction, ey + 10)
    else:
        direction = 1 if ey >= sy else -1
        tip = (ex, ey)
        wing1 = (ex - 10, ey - 18 * direction)
        wing2 = (ex + 10, ey - 18 * direction)
    draw.polygon([tip, wing1, wing2], fill=color)

    if label:
        mx = (sx + ex) // 2 + label_offset[0]
        my = (sy + ey) // 2 + label_offset[1]
        label_box = (mx - 110, my - 20, mx + 110, my + 20)
        draw.rounded_rectangle(label_box, radius=12, fill=PANEL_ALT, outline=color, width=2)
        w = draw.textlength(label, font=FONT_SMALL)
        draw.text((mx - w / 2, my - 9), label, font=FONT_SMALL, fill=TEXT)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)

    draw_grid(draw)
    draw.rounded_rectangle((36, 32, WIDTH - 36, HEIGHT - 36), radius=34, outline="#123049", width=2)

    draw.text((72, 58), "CTRL + U Architecture & Data Flow", font=FONT_TITLE, fill=TEXT)
    subtitle = (
        "How the Tauri desktop app, React frontend, Python backend, local database, "
        "and AI providers interact across chat, screenshot analysis, action ranking, and feedback."
    )
    draw_text_block(draw, subtitle, (74, 118), FONT_SUBTITLE, MUTED, 1100, line_gap=8)

    draw.rounded_rectangle((1260, 58, 1718, 192), radius=24, fill=PANEL_ALT, outline=CYAN, width=2)
    draw.text((1290, 82), "PRIMARY FLOWS", font=FONT_SECTION, fill=CYAN)
    for idx, line in enumerate(
        [
            "1. User chats or presses Ctrl+U",
            "2. Frontend sends text/image to localhost API",
            "3. Backend decides: local rule, automation, or AI model",
            "4. Results + rankings are stored in SQLite",
            "5. UI shows actions, commands, links, and feedback loop",
        ]
    ):
        draw.text((1290, 112 + idx * 18), line, font=FONT_SMALL, fill=TEXT)

    user_box = (72, 210, 450, 420)
    tauri_box = (520, 188, 920, 470)
    backend_box = (980, 188, 1380, 470)
    ai_box = (1420, 188, 1724, 470)
    db_box = (1080, 560, 1480, 820)
    feedback_box = (520, 560, 980, 820)
    output_box = (72, 560, 450, 820)

    draw_node(
        draw,
        user_box,
        "User / Desktop Session",
        "INPUT",
        [
            "Natural chat: questions, follow-ups, typoed commands, and troubleshooting prompts.",
            "Ctrl+U: captures the active window/dialog and sends it straight to Analyzer.",
            "Worked / Failed / Didn't like this response feeds the ranking loop.",
        ],
        CYAN,
    )

    draw_node(
        draw,
        tauri_box,
        "CTRL + YOU Desktop App",
        "TAURI + REACT",
        [
            "Rust/Tauri shell registers global shortcuts like Ctrl+U and starts the packaged backend sidecar.",
            "React pages handle chat, analyzer, guided fixes, history, optimizer, and system dashboards.",
            "Frontend posts text, screenshots, audio, and action runs to the localhost FastAPI backend.",
        ],
        BLUE,
    )

    draw_node(
        draw,
        backend_box,
        "Python Orchestrator",
        "FASTAPI",
        [
            "Routes requests through local intent parsing, typo-tolerant command matching, screenshot OCR, and rule-based diagnostics.",
            "Chooses the safest path first: local action, repair plan, manual download link, or remote model reasoning.",
            "Ranks actions with stored success/failure feedback before returning cards to the UI.",
        ],
        GREEN,
    )

    draw_node(
        draw,
        ai_box,
        "AI Providers",
        "MODELS",
        [
            "Gemini / OpenAI are optional remote providers for richer chat, OCR, vision, speech, and reasoning.",
            "If keys fail or models are offline, the app falls back to local assistant logic and Windows-safe actions.",
        ],
        PURPLE,
    )

    draw_node(
        draw,
        output_box,
        "User-Facing Results",
        "OUTPUT",
        [
            "Ranked action cards with risk level and admin requirements.",
            "Exact PowerShell / cmd / winget / choco command when the user asks for it.",
            "Manual vendor links for drivers and trusted downloads, plus stored history for later follow-up.",
        ],
        YELLOW,
    )

    draw_node(
        draw,
        feedback_box,
        "Local Automation & Memory",
        "EXECUTION",
        [
            "Runs approved local tasks: open apps/settings, media controls, brightness, cleanup, scans, and fixes.",
            "Preserves chat history, current analysis, disliked-response memory, and context retrieval for follow-up questions.",
            "Feeds back execution output and user feedback into future ranking decisions.",
        ],
        RED,
    )

    draw_node(
        draw,
        db_box,
        "SQLite + Project State",
        "DATA",
        [
            "Stores analyses, extracted screenshot text, chat history, fix runs, action scores, and response-feedback memory.",
            "Lets the app resume history after refresh and use prior outcomes to reorder future suggestions.",
        ],
        GREEN,
    )

    draw_arrow(draw, (450, 316), (520, 316), CYAN, "chat / Ctrl+U")
    draw_arrow(draw, (920, 316), (980, 316), BLUE, "API request")
    draw_arrow(draw, (1380, 262), (1420, 262), PURPLE, "remote reasoning")
    draw_arrow(draw, (1380, 384), (1420, 384), PURPLE, "vision / speech")
    draw_arrow(draw, (1180, 470), (1180, 560), GREEN, "store analysis")
    draw_arrow(draw, (820, 470), (820, 560), RED, "run / learn")
    draw_arrow(draw, (520, 690), (450, 690), YELLOW, "actions + commands")
    draw_arrow(draw, (1080, 690), (980, 690), GREEN, "history + scores")
    draw_arrow(draw, (260, 420), (260, 560), CYAN, "feedback")
    draw_arrow(draw, (450, 740), (520, 740), RED, "worked / failed")

    callout_box = (74, 900, WIDTH - 74, 1028)
    draw.rounded_rectangle(callout_box, radius=28, fill=PANEL_ALT, outline="#264764", width=2)
    draw.text((100, 926), "Shortcut Story", font=FONT_SECTION, fill=CYAN)
    story = (
        "Press Ctrl+U -> Tauri captures the active dialog/window -> React Analyzer auto-imports the screenshot -> "
        "FastAPI extracts visible text -> local rules and/or AI model identify the issue -> ranked fixes, trusted links, "
        "and exact commands come back -> feedback updates the database for the next similar issue."
    )
    draw_text_block(draw, story, (100, 962), FONT_BODY, TEXT, WIDTH - 200, line_gap=8)

    footer = "Project stack: React + Vite + Tailwind + Tauri (Rust) + FastAPI (Python) + SQLite + optional OpenAI/Gemini providers"
    footer_width = draw.textlength(footer, font=FONT_SMALL)
    draw.text(((WIDTH - footer_width) / 2, 1060), footer, font=FONT_SMALL, fill=MUTED)

    image.save(OUTPUT_PATH, format="PNG")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()
