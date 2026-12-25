"""Rasteriza elementos HTML/SVG a PNG 1080x1920 usando Playwright (Chromium).

Sirve para crear las ilustraciones del episodio a partir de un HTML con SVG
(estilo graphic novel 2D) cuando no hay generador de imágenes disponible.

Uso:
    python3 html_to_png.py escenas.html --out-dir assets/ep01 --prefix escena
    # guarda cada elemento .scene como escena1.png … escena6.png
"""
from __future__ import annotations

import argparse
from pathlib import Path

from env import ensure_runtime_env, ffmpeg_bin  # noqa: F401  (configura Chromium)

ensure_runtime_env()

CHROMIUM_ARGS = ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--force-color-profile=srgb"]


def render_elements(html: str | Path, selector: str, out_dir: str | Path, prefix: str = "escena",
                    width: int = 1080, height: int = 1920, log=print) -> list[Path]:
    from playwright.sync_api import sync_playwright

    html = Path(html).resolve()
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(html.as_uri(), wait_until="load")
        page.evaluate("() => document.fonts.ready.then(() => true)")
        count = page.locator(selector).count()
        for i in range(count):
            el = page.locator(selector).nth(i)
            el.scroll_into_view_if_needed()
            path = out / f"{prefix}{i + 1}.png"
            el.screenshot(path=str(path), type="png")
            saved.append(path)
            log(f"[img] {path}")
        browser.close()
    return saved


def main() -> None:
    ap = argparse.ArgumentParser(description="Rasteriza elementos HTML/SVG a PNG")
    ap.add_argument("html")
    ap.add_argument("--selector", default=".scene")
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--prefix", default="escena")
    args = ap.parse_args()
    files = render_elements(args.html, args.selector, args.out_dir, prefix=args.prefix)
    print(f"OK → {len(files)} imágenes en {Path(args.out_dir).resolve()}")


if __name__ == "__main__":
    main()
