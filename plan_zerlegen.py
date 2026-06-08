"""
Plan-Zerleger: Zerlegt einen Aufzugsplan (PDF) in hochaufloesende Regionen-Bilder.

Workflow:

  1. Analyse:
     py plan_zerlegen.py analyze plaene/plan.pdf
     -> Erzeugt Uebersichtsbild fuer die visuelle Regionserkennung

  2. Regionen definieren (Agent oder manuell):
     -> regionen.json mit Name + bbox erstellen

  3. Vorschau pruefen:
     py plan_zerlegen.py preview plaene/plan.pdf regionen.json
     -> Zeichnet Bounding Boxes auf Uebersichtsbild zur Kontrolle

  4. Zuschnitt:
     py plan_zerlegen.py crop plaene/plan.pdf regionen.json
     -> Schneidet Regionen in hoher Aufloesung aus

Format regionen.json:
  [
    {"name": "Ansicht Vorne", "bbox": [0.01, 0.02, 0.15, 0.48]},
    {"name": "Schriftkopf",   "bbox": [0.75, 0.70, 0.99, 0.99]},
    ...
  ]
  bbox = [x0, y0, x1, y1] als relative Koordinaten (0.0 - 1.0)
"""

import sys
import os
import json
import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFont


DPI_UEBERSICHT = 150
DPI_CROP = 300

# Farben fuer die Vorschau (RGB)
FARBEN = [
    (220, 40, 40),    # Rot
    (40, 120, 220),   # Blau
    (40, 180, 40),    # Gruen
    (220, 140, 20),   # Orange
    (160, 40, 200),   # Lila
    (20, 180, 180),   # Tuerkis
    (200, 60, 120),   # Pink
    (100, 160, 40),   # Oliv
    (60, 60, 200),    # Indigo
    (200, 200, 40),   # Gelb
]


def extract_text_anker(seite):
    """Extrahiert Texte mit Positionen als relative Koordinaten.

    Sucht nach Abschnittstiteln (Ansichten, Schnitte, Schriftkopf-Bereiche)
    und gibt sie mit ihrer Position zurueck. Diese dienen dem Agent als Anker
    fuer die Regionserkennung.
    """
    w, h = seite.rect.width, seite.rect.height

    # Ansichts- und Schnitttitel: grosse Schrift (>= 20pt)
    # Schriftkopf-Bereiche: mittlere Schrift (>= 14pt) mit bestimmten Keywords
    schriftkopf_keywords = [
        "Kraftangaben", "Aufzugsdaten", "Elektro", "Weitere Angaben",
        "Klassifikation", "Materialangaben", "Baumaß", "Erdung",
        "Notruf", "Fernüber", "LEGENDE", "Kraftschema",
    ]

    anker = []
    blocks = seite.get_text("dict")["blocks"]

    for block in blocks:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            text = " ".join(span["text"] for span in line["spans"]).strip()
            if not text or len(text) < 3:
                continue

            bbox = line["bbox"]
            fontsize = line["spans"][0]["size"] if line["spans"] else 0

            # Kategorie 1: Grosse Titel (Ansichten, Schnitte, Grundrisse etc.)
            # Erkennbar an Schriftgroesse >= 20pt
            ist_grosser_titel = fontsize >= 20

            # Kategorie 2: Schriftkopf-Ueberschriften (>= 14pt + Keyword)
            ist_schriftkopf = (
                fontsize >= 14
                and any(kw.lower() in text.lower() for kw in schriftkopf_keywords)
            )

            if ist_grosser_titel or ist_schriftkopf:
                anker.append({
                    "text": text,
                    "x": round(bbox[0] / w, 4),
                    "y": round(bbox[1] / h, 4),
                    "fontsize": round(fontsize, 1),
                })

    # Massstab-Angaben ("1 : 50") entfernen, wenn ein Titel in der Naehe ist
    import re
    massstab_pattern = re.compile(r"^1\s*:\s*\d+$")
    anker = [a for a in anker if not massstab_pattern.match(a["text"])]

    # Nach Position sortieren: oben-links zuerst
    anker.sort(key=lambda a: (round(a["y"], 1), a["x"]))
    return anker


def analyze(pdf_pfad):
    """Phase 1: Uebersichtsbild und Text-Anker erzeugen."""
    doc = fitz.open(pdf_pfad)
    seite = doc[0]

    basis = os.path.splitext(pdf_pfad)[0]
    ausgabe_dir = basis + "_regionen"
    os.makedirs(ausgabe_dir, exist_ok=True)

    # Uebersicht rendern
    zoom = DPI_UEBERSICHT / 72
    mat = fitz.Matrix(zoom, zoom)
    pix = seite.get_pixmap(matrix=mat)

    uebersicht_pfad = os.path.join(ausgabe_dir, "00_uebersicht.png")
    pix.save(uebersicht_pfad)

    # Text-Anker extrahieren
    anker = extract_text_anker(seite)
    anker_pfad = os.path.join(ausgabe_dir, "00_anker.json")
    with open(anker_pfad, "w", encoding="utf-8") as f:
        json.dump(anker, f, indent=2, ensure_ascii=False)

    print(f"Plan:    {pdf_pfad}")
    print(f"Seite:   {seite.rect.width:.0f} x {seite.rect.height:.0f} pt")
    print(f"Bild:    {pix.width} x {pix.height} px ({DPI_UEBERSICHT} DPI)")
    print(f"Ausgabe: {uebersicht_pfad}")
    print(f"Anker:   {anker_pfad} ({len(anker)} gefunden)")
    print()

    # Anker uebersichtlich ausgeben
    print("Text-Anker (Position relativ):")
    print(f"{'Text':<55} {'x':>6} {'y':>6}  {'Size':>4}")
    print("-" * 78)
    for a in anker:
        text = a["text"][:54]
        print(f"{text:<55} {a['x']:>6.3f} {a['y']:>6.3f}  {a['fontsize']:>4.0f}")

    print()
    print("Naechster Schritt:")
    print(f"  py plan_zerlegen.py crop \"{pdf_pfad}\" regionen.json")

    doc.close()
    return uebersicht_pfad, anker_pfad


def crop(pdf_pfad, regionen_pfad):
    """Phase 2: Regionen hochaufloesend ausschneiden."""
    with open(regionen_pfad, "r", encoding="utf-8") as f:
        regionen = json.load(f)

    doc = fitz.open(pdf_pfad)
    seite = doc[0]
    w, h = seite.rect.width, seite.rect.height

    basis = os.path.splitext(pdf_pfad)[0]
    ausgabe_dir = basis + "_regionen"
    os.makedirs(ausgabe_dir, exist_ok=True)

    zoom = DPI_CROP / 72
    mat = fitz.Matrix(zoom, zoom)

    print(f"Plan:      {pdf_pfad}")
    print(f"Regionen:  {len(regionen)}")
    print(f"DPI:       {DPI_CROP}")
    print()

    for i, region in enumerate(regionen, 1):
        name = region["name"]
        bbox = region["bbox"]

        clip = fitz.Rect(
            w * bbox[0],
            h * bbox[1],
            w * bbox[2],
            h * bbox[3],
        )

        pix = seite.get_pixmap(matrix=mat, clip=clip)

        # Dateiname: Nummer + bereinigter Name
        safe_name = name.lower().replace(" ", "_").replace("-", "_")
        safe_name = "".join(c for c in safe_name if c.isalnum() or c == "_")
        dateiname = f"{i:02d}_{safe_name}.png"

        ausgabe_pfad = os.path.join(ausgabe_dir, dateiname)
        pix.save(ausgabe_pfad)

        groesse_kb = os.path.getsize(ausgabe_pfad) / 1024
        print(f"  {dateiname}  ({pix.width}x{pix.height} px, {groesse_kb:.0f} KB)")

    doc.close()
    print(f"\nFertig. {len(regionen)} Regionen gespeichert in {ausgabe_dir}/")
    return ausgabe_dir


def preview(pdf_pfad, regionen_pfad):
    """Zeichnet Bounding Boxes auf das Uebersichtsbild zur Kontrolle."""
    with open(regionen_pfad, "r", encoding="utf-8") as f:
        regionen = json.load(f)

    basis = os.path.splitext(pdf_pfad)[0]
    ausgabe_dir = basis + "_regionen"
    uebersicht_pfad = os.path.join(ausgabe_dir, "00_uebersicht.png")

    if not os.path.exists(uebersicht_pfad):
        print("Uebersichtsbild fehlt. Erstelle es zuerst:")
        print(f"  py plan_zerlegen.py analyze \"{pdf_pfad}\"")
        sys.exit(1)

    img = Image.open(uebersicht_pfad)
    draw = ImageDraw.Draw(img)
    img_w, img_h = img.size

    # Versuche eine Schrift zu laden, Fallback auf Default
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except (OSError, IOError):
        font = ImageFont.load_default()

    for i, region in enumerate(regionen):
        name = region["name"]
        bbox = region["bbox"]
        farbe = FARBEN[i % len(FARBEN)]

        x0 = int(img_w * bbox[0])
        y0 = int(img_h * bbox[1])
        x1 = int(img_w * bbox[2])
        y1 = int(img_h * bbox[3])

        # Rechteck zeichnen (3px Linie)
        for offset in range(3):
            draw.rectangle([x0 + offset, y0 + offset, x1 - offset, y1 - offset],
                           outline=farbe)

        # Label mit Hintergrund
        label = f"{i+1:02d} {name}"
        label_bbox = draw.textbbox((0, 0), label, font=font)
        label_w = label_bbox[2] - label_bbox[0]
        label_h = label_bbox[3] - label_bbox[1]

        # Hintergrund-Rechteck
        label_y = max(y0 - label_h - 6, 0)
        draw.rectangle([x0, label_y, x0 + label_w + 8, label_y + label_h + 4],
                       fill=farbe)
        draw.text((x0 + 4, label_y + 1), label, fill=(255, 255, 255), font=font)

    vorschau_pfad = os.path.join(ausgabe_dir, "00_vorschau.png")
    img.save(vorschau_pfad)
    print(f"Vorschau: {vorschau_pfad}")
    print(f"  {len(regionen)} Regionen eingezeichnet")
    return vorschau_pfad


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Verwendung:")
        print("  py plan_zerlegen.py analyze <plan.pdf>")
        print("  py plan_zerlegen.py preview <plan.pdf> <regionen.json>")
        print("  py plan_zerlegen.py crop    <plan.pdf> <regionen.json>")
        sys.exit(1)

    befehl = sys.argv[1]

    if befehl == "analyze":
        analyze(sys.argv[2])
    elif befehl in ("preview", "crop"):
        if len(sys.argv) < 4:
            print(f"Fehler: regionen.json fehlt")
            print(f"  py plan_zerlegen.py {befehl} <plan.pdf> <regionen.json>")
            sys.exit(1)
        if befehl == "preview":
            preview(sys.argv[2], sys.argv[3])
        else:
            crop(sys.argv[2], sys.argv[3])
    else:
        print(f"Unbekannter Befehl: {befehl}")
        print("  Verwende 'analyze', 'preview' oder 'crop'")
        sys.exit(1)
