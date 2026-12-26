"""Generates every SBR213 logo and module icon from one description (SVG, then PNG through Microsoft Edge)."""
import math
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADDONS = HERE.parent / 'odoo-custom-addons'
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
INK, COBALT, ORANGE, TEAL, WHITE = '#0e1e2e', '#1f5fd6', '#e8702a', '#0e9f8e', '#ffffff'
LIGHT = {COBALT: '#5b93f5', ORANGE: '#f58b4c', TEAL: '#2cc4b1'}  # same hues, readable on ink


def arc(radius, share, color, width=7, cx=50, cy=50):
    angle = 2 * math.pi * share
    x, y = cx + radius * math.sin(angle), cy - radius * math.cos(angle)
    return (f'<path d="M{cx} {cy - radius}A{radius} {radius} 0 {int(share > .5)} 1 {x:.2f} {y:.2f}" fill="none" '
            f'stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>')


def mark(dark=False):
    """Three rings: availability, performance, quality. The gap is the loss to recover, the square is the machine."""
    pick = (lambda c: LIGHT[c]) if dark else (lambda c: c)
    core = WHITE if dark else INK
    return (arc(42, .86, pick(COBALT)) + arc(30.5, .74, pick(ORANGE)) + arc(19, .62, pick(TEAL))
            + f'<rect x="43.5" y="43.5" width="13" height="13" rx="2.5" fill="{core}"/>')


def svg(width, height, body, box=None):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="{box or f"0 0 {width} {height}"}">{body}</svg>'


def wordmark(color, x, y, size):
    return (f'<text x="{x}" y="{y}" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="{size}" '
            f'letter-spacing="-1" fill="{color}">SBR213</text>')


def logo(dark):
    color, soft = (WHITE, '#a9bccf') if dark else (INK, '#52667a')
    return svg(430, 120, f'<g transform="translate(10 10)">{mark(dark)}</g>' + wordmark(color, 128, 69, 62)
               + f'<text x="131" y="96" font-family="Segoe UI, Arial, sans-serif" font-size="17.5" fill="{soft}">Industrial performance for Odoo</text>')


LINE = f'fill="none" stroke="{WHITE}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"'
GLYPHS = {
    'industrial_oee': None,  # the product mark itself
    'industrial_eam': f'<path {LINE} d="M66 27a17 17 0 0 0-21 22L25 69a7 7 0 0 0 10 10l20-20a17 17 0 0 0 22-21L66 49 55 38z"/>',
    'industrial_quality': f'<path {LINE} d="M50 22l25 10v17c0 15-11 25-25 30-14-5-25-15-25-30V32z"/><path {LINE} d="M39 50l8 8 15-16"/>',
    'industrial_control': f'<path {LINE} d="M24 66a28 28 0 1 1 52 0"/><path {LINE} d="M50 58l13-19"/><circle cx="50" cy="59" r="5" fill="{WHITE}"/>',
    'industrial_twin': f'<path {LINE} d="M50 23l25 14v27L50 78 25 64V37z"/><path {LINE} d="M25 37l25 14 25-14M50 51v27"/>',
    'industrial_plant_demo': f'<path {LINE} d="M41 23h18M45 23v19L27 73a4 4 0 0 0 4 6h38a4 4 0 0 0 4-6L55 42V23M36 60h28"/>',
}
TINTS = {'industrial_eam': '#c25a1c', 'industrial_quality': '#0b7f72', 'industrial_control': COBALT,
         'industrial_twin': '#6d3db0', 'industrial_plant_demo': '#52667a'}


def icon(module):
    glyph = GLYPHS[module]
    if glyph is None:
        return svg(100, 100, f'<rect width="100" height="100" rx="20" fill="{INK}"/><g transform="translate(14 14) scale(.72)">{mark(True)}</g>')
    return svg(100, 100, f'<rect width="100" height="100" rx="20" fill="{TINTS[module]}"/>{glyph}')


def to_png(source, target, width, height):
    page = Path(tempfile.gettempdir()) / 'sbr213_render.html'
    page.write_text(f'<style>*{{margin:0}}svg{{display:block;width:{width}px;height:{height}px}}</style>{source}', encoding='utf-8')
    subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--default-background-color=00000000',
                    f'--window-size={width},{height}', f'--screenshot={target}', page.as_uri()], check=True, capture_output=True)


def main():
    files = {'logo.svg': logo(False), 'logo-on-dark.svg': logo(True), 'mark.svg': svg(100, 100, mark()),
             'mark-on-dark.svg': svg(100, 100, mark(True))}
    for name, content in files.items():
        (HERE / name).write_text(content, encoding='utf-8', newline='\n')
    to_png(files['logo.svg'], HERE / 'logo.png', 860, 240)
    to_png(files['logo-on-dark.svg'], HERE / 'logo-on-dark.png', 860, 240)
    for module in GLYPHS:
        folder = ADDONS / module / 'static' / 'description'
        (folder / 'icon.svg').write_text(icon(module), encoding='utf-8', newline='\n')
        to_png(icon(module), folder / 'icon.png', 512, 512)
    image = ADDONS / 'industrial_oee' / 'static' / 'img'
    image.mkdir(exist_ok=True)
    (image / 'mark-on-dark.svg').write_text(files['mark-on-dark.svg'], encoding='utf-8', newline='\n')
    (image / 'logo.svg').write_text(files['logo.svg'], encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
