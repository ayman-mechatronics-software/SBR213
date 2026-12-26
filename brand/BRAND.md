# SBR213 - brand guide

**SBR213** is the name of the product. Its line is *Industrial performance for Odoo*.

![Logo](logo.png)

## The logo

Three rings around a machine: **availability**, **performance** and **quality**, the three factors of the OEE. The open part of each ring is the loss that remains to be recovered. The same shape is used in the software as the OEE gauge, so the logo and the main indicator say the same thing.

| File | Use |
|---|---|
| `logo.svg`, `logo.png` | Light background |
| `logo-on-dark.svg`, `logo-on-dark.png` | Dark background |
| `mark.svg`, `mark-on-dark.svg` | Small sizes, without text |
| `sbr213.ico` | Windows shortcut |

Keep a margin of one ring width around the logo. Do not change its colours or proportions, and never use it below 24 pixels with its text.

## Colours

| Role | Colour | Use |
|---|---|---|
| Ink | `#0e1e2e` | Navigation bar, titles |
| Cobalt | `#1f5fd6` | Actions, links, selected items, OEE in charts |
| Orange, teal, violet | `#e8702a` `#0e9f8e` `#8a4fd0` | Availability, performance, quality: always the same factor |
| Good, warning, critical | `#1b7f4f` `#b26a00` `#c42b24` | States only, always with an icon and a word |
| Page, line | `#f2f5f8` `#d5dee7` | Background, borders |

The four chart colours passed a contrast and colour-blindness check on white.

## Modules

One colour and one symbol per module: OEE mark (performance), wrench (maintenance), shield (quality), gauge (control center), cube (plant view), flask (simulated plant).

## Interface rules

1. Everything uses the tokens of [design.scss](../odoo-custom-addons/industrial_oee/static/src/design/design.scss). No screen defines its own colours.
2. The theme is active only inside this application. The other Odoo applications keep their look.
3. A state is never shown by colour alone.
4. The main screens of a simulated factory show the violet *Simulated data* badge.
5. Movement illustrates a recorded state. It stops when Windows asks for reduced motion.
6. Text: the font of the system, short sentences, sentence case.

## Rebuild the files

```powershell
python brand\build_brand.py
```

A web search of 26 December 2026 found no software or product called SBR213. This is **not a trademark search**: make one before any commercial use.
