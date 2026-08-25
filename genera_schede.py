#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
genera_schede.py
=================
Genera il PDF della scheda di valutazione OMNIA-TFS in versione leggibile
otticamente (OMR), piu' il file template.json con la geometria delle caselle
che serve allo script di lettura.

Federazione Nazionale Maestri del Lavoro - Settore Scuola

USO
---
  # una classe, 25 copie
  python genera_schede.py --rif "MN|ITIS Fermi|3A|2026-10-14|Rossi" --copie 25 \
         --out schede_3A.pdf

  # piu' incontri in un colpo solo, da CSV (consolato;scuola;classe;data;relatore;copie)
  python genera_schede.py --da-csv incontri.csv --out schede_ottobre.pdf

  # solo il template (se hai gia' stampato le schede)
  python genera_schede.py --solo-template

DIPENDENZE
----------
  pip install reportlab qrcode pillow
"""

import argparse
import csv
import json
import os
import sys

import qrcode
from reportlab.lib.colors import black, white, HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as rl_canvas

# --------------------------------------------------------------------------
# 1. CONTENUTO DEL QUESTIONARIO
#    Modificare qui (e solo qui) se la Federazione cambia le domande.
#    tipo   : "singola" = una sola risposta ammessa; "multipla" = piu' risposte
#    scala  : punteggio 1-5 associato a ogni opzione, per l'indice sintetico.
#             None se la domanda non e' una scala di gradimento.
# --------------------------------------------------------------------------
DOMANDE = [
    {
        "id": "D01",
        "testo": "Gli argomenti trattati ti sono sembrati interessanti:",
        "tipo": "singola",
        "scala": [5, 4, 3, 2, 1],
        "opzioni": ["Moltissimo", "Molto", "Abbastanza", "Poco", "Per niente"],
    },
    {
        "id": "D02",
        "testo": "Il tempo dedicato agli argomenti \u00e8 stato:",
        "tipo": "singola",
        "scala": None,
        "opzioni": ["Troppo limitato", "Insufficiente", "Giusto",
                    "Abbondante", "Troppo lungo"],
    },
    {
        "id": "D03",
        "testo": "Il relatore/i \u00e8 stato chiaro nelle spiegazioni e nei contenuti:",
        "tipo": "singola",
        "scala": [5, 4, 3, 2, 1],
        "opzioni": ["Eccellente", "Molto", "Abbastanza", "Poco", "Per niente"],
    },
    {
        "id": "D04",
        "testo": "Tra le attivit\u00e0 proposte quali ti sono piaciute di pi\u00f9:",
        "tipo": "multipla",
        "scala": None,
        "opzioni": ["Racconti di episodi di lavoro", "Lavori di gruppo",
                    "Filmati - Video", "Interviste", "Esempi"],
    },
    {
        "id": "D05",
        "testo": "L'incontro ti ha fatto riflettere sul tuo futuro anche scolastico:",
        "tipo": "singola",
        "scala": [5, 4, 3, 2, 1],
        "opzioni": ["Decisamente s\u00ec", "Molto", "Abbastanza", "Poco", "Per niente"],
    },
    {
        "id": "D06",
        "testo": "Pensi che quello che hai ascoltato ti potr\u00e0 essere utile:",
        "tipo": "singola",
        "scala": [5, 4, 3, 2, 1],
        "opzioni": ["Moltissimo", "Molto", "Abbastanza", "Poco", "Per niente"],
    },
    {
        "id": "D07",
        "testo": "Come ti sei sentito partecipando all'incontro:",
        "tipo": "singola",
        "scala": None,
        "opzioni": ["Coinvolto", "Interessato", "Curioso", "Confuso", "Annoiato"],
    },
    {
        "id": "D08",
        "testo": "Ritieni utile alla tua formazione gli incontri con i Maestri del Lavoro:",
        "tipo": "singola",
        "scala": [5, 4, 3, 2, 1],
        "opzioni": ["Moltissimo", "Molto", "Abbastanza", "Poco", "Per niente"],
    },
    {
        "id": "D09",
        "testo": "Complessivamente, cosa ti \u00e8 piaciuto di pi\u00f9 dell'incontro:",
        "tipo": "multipla",
        "scala": None,
        "opzioni": ["Lo stile espositivo",
                    "L'utilizzo di strumenti digitali (video, etc.)",
                    "I momenti di confronto, dibattito",
                    "Le attivit\u00e0 di gruppo",
                    "I temi legati al mio futuro e al lavoro",
                    "Non so dare un giudizio"],
    },
    {
        "id": "D10",
        "testo": "Quali miglioramenti suggeriresti nei prossimi incontri:",
        "tipo": "multipla",
        "scala": None,
        "opzioni": ["Maggiore interazione con gli studenti",
                    "Pi\u00f9 attivit\u00e0 pratiche",
                    "Maggiore allineamento con attualit\u00e0 - futuro",
                    "Migliorare il materiale espositivo",
                    "Pi\u00f9 esperienze lavorative",
                    "Non cambierei nulla, va bene cos\u00ec"],
    },
]

# --------------------------------------------------------------------------
# 2. PARAMETRI DI LAYOUT (in millimetri)
# --------------------------------------------------------------------------
PAG_W, PAG_H = A4                     # punti
PAG_W_MM, PAG_H_MM = 210.0, 297.0

MARGINE = 10.0                        # margine esterno
MARKER_LATO = 6.0                     # lato dei quadrati di riferimento
MARKER_OFF = MARGINE + MARKER_LATO / 2.0   # centro marker dal bordo

BOLLA_R = 2.3                         # raggio casella da annerire
BOLLA_SPESSORE = 0.9                  # spessore bordo casella (punti)

# Zona di rispetto: nessun elemento stampato puo' avvicinarsi ai marker,
# altrimenti in scansione i contorni si fondono e il raddrizzamento salta.
QUIET = 3.5
CONT_Y0 = MARGINE + MARKER_LATO + QUIET            # 19.5 mm
CONT_Y1 = PAG_H_MM - MARGINE - MARKER_LATO - QUIET  # 277.5 mm
CONT_X0 = MARGINE + 6.0
CONT_X1 = PAG_W_MM - MARGINE - 6.0

COL_GAP = 5.0                         # spazio fra le due colonne
RIGA_OPZ = 5.6                        # passo verticale fra le opzioni (valore massimo)
RIGA_OPZ_MIN = 4.6                    # limite sotto cui non si comprime
PAD_BOX = 2.6                         # padding interno ai riquadri domanda
H_COMMENTI = 17.0                     # altezza del riquadro commenti

F_TESTO = 8.4                         # corpo testo domanda
F_OPZ = 8.4                           # corpo testo opzioni
F_TITOLO = 12.5

BLU = HexColor("#1F6FB2")
GRIGIO = HexColor("#9A9A9A")


# --------------------------------------------------------------------------
# 3. UTILITA' DI DISEGNO
#    Lavoriamo con origine in alto a sinistra (piu' naturale per il layout);
#    y_pdf() converte nel sistema di reportlab.
# --------------------------------------------------------------------------
def y_pdf(y_mm):
    """Converte una y misurata dall'alto in coordinate reportlab."""
    return (PAG_H_MM - y_mm) * mm


def spezza(testo, font, size, larghezza_mm):
    """Manda a capo il testo entro la larghezza data. Ritorna lista di righe."""
    limite = larghezza_mm * mm
    parole = testo.split()
    righe, corrente = [], ""
    for p in parole:
        prova = (corrente + " " + p).strip()
        if stringWidth(prova, font, size) <= limite:
            corrente = prova
        else:
            if corrente:
                righe.append(corrente)
            corrente = p
    if corrente:
        righe.append(corrente)
    return righe or [""]


NOTA_SINGOLA = "(una sola risposta)"
NOTA_MULTIPLA = "(anche pi\u00f9 di una)"


def _nota(dom):
    return NOTA_SINGOLA if dom["tipo"] == "singola" else NOTA_MULTIPLA


def righe_domanda(dom, numero, larghezza_mm, f_testo):
    """Righe del testo della domanda e posizione della nota.

    La nota ('una sola risposta') va in coda all'ultima riga se ci sta,
    altrimenti su una riga propria: cosi' si risparmiano millimetri preziosi.
    """
    utile = larghezza_mm - 2 * PAD_BOX
    righe = spezza("%d. %s" % (numero, dom["testo"]), "Helvetica-Bold",
                   f_testo, utile)
    nota = _nota(dom)
    w_ultima = stringWidth(righe[-1], "Helvetica-Bold", f_testo)
    w_nota = stringWidth(nota, "Helvetica-Oblique", 6.6)
    inline = (w_ultima + 2.2 * mm + w_nota) <= utile * mm
    return righe, inline


def altezza_domanda(dom, numero, larghezza_mm, riga_opz, f_testo):
    """Altezza del riquadro di una domanda, in mm."""
    righe, inline = righe_domanda(dom, numero, larghezza_mm, f_testo)
    h_riga = f_testo * 0.352778 + 1.1
    h = PAD_BOX + len(righe) * h_riga
    if not inline:
        h += 6.6 * 0.352778 + 1.0
    h += 1.4 + len(dom["opzioni"]) * riga_opz + PAD_BOX
    return h


def calcola_layout():
    """Cerca i parametri piu' generosi che fanno stare tutto in una pagina.

    Se un giorno si aggiungono domande o si allungano le opzioni, il modulo
    si comprime da solo invece di sbordare sulla seconda pagina.
    """
    larghezza = CONT_X1 - CONT_X0
    col_w = (larghezza - COL_GAP) / 2.0
    y_inizio = CONT_Y0 + 19.0 + 2.0 + 5.5      # intestazione + istruzioni
    disponibile = CONT_Y1 - H_COMMENTI - 2.5 - y_inizio

    passo = RIGA_OPZ
    while passo >= RIGA_OPZ_MIN - 0.001:
        for f_testo in (8.4, 8.0, 7.6):
            colonne = [0.0, 0.0]
            for idx, dom in enumerate(DOMANDE):
                colonne[idx % 2] += altezza_domanda(
                    dom, idx + 1, col_w, passo, f_testo) + 2.4
            if max(colonne) <= disponibile:
                return {"riga_opz": passo, "f_testo": f_testo,
                        "col_w": col_w, "y_inizio": y_inizio}
        passo -= 0.1
    return {"riga_opz": RIGA_OPZ_MIN, "f_testo": 7.6,
            "col_w": col_w, "y_inizio": y_inizio}


def disegna_marker(c):
    """I quattro quadrati neri pieni che permettono di raddrizzare la scansione.

    Sono pieni e senza fori: cosi' lo script di lettura li distingue dai
    quadrati di ricerca del QR code, che invece hanno un anello bianco interno.
    """
    centri = [
        (MARKER_OFF, MARKER_OFF),                        # alto-sinistra
        (PAG_W_MM - MARKER_OFF, MARKER_OFF),             # alto-destra
        (PAG_W_MM - MARKER_OFF, PAG_H_MM - MARKER_OFF),  # basso-destra
        (MARKER_OFF, PAG_H_MM - MARKER_OFF),             # basso-sinistra
    ]
    c.setFillColor(black)
    for cx, cy in centri:
        c.rect((cx - MARKER_LATO / 2) * mm,
               y_pdf(cy + MARKER_LATO / 2),
               MARKER_LATO * mm, MARKER_LATO * mm,
               stroke=0, fill=1)
    return centri


def qr_immagine(payload):
    """Genera il QR come oggetto PIL."""
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=10, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


# --------------------------------------------------------------------------
# 4. DISEGNO DI UNA SCHEDA
#    Restituisce la geometria delle bolle (una sola volta serve salvarla).
# --------------------------------------------------------------------------
def disegna_scheda(c, payload, etichetta_leggibile, lay):
    from reportlab.lib.utils import ImageReader

    geometria = {"domande": [], "qr_zona": None, "commenti_zona": None}

    disegna_marker(c)
    rif_x0, rif_y0 = MARKER_OFF, MARKER_OFF
    rif_w = PAG_W_MM - 2 * MARKER_OFF
    rif_h = PAG_H_MM - 2 * MARKER_OFF

    def norm(x_mm, y_mm):
        """Da millimetri-pagina a coordinate normalizzate sul rettangolo marker."""
        return round((x_mm - rif_x0) / rif_w, 6), round((y_mm - rif_y0) / rif_h, 6)

    x0, x1 = CONT_X0, CONT_X1
    larghezza = x1 - x0
    f_testo = lay["f_testo"]
    riga_opz = lay["riga_opz"]

    # ---------------- intestazione ----------------
    y = CONT_Y0
    qr_lato = 19.0
    qr_x = x1 - qr_lato
    c.drawImage(ImageReader(qr_immagine(payload)),
                qr_x * mm, y_pdf(y + qr_lato), qr_lato * mm, qr_lato * mm)
    u0, v0 = norm(qr_x - 2.5, y - 2.5)
    u1, v1 = norm(qr_x + qr_lato + 2.5, y + qr_lato + 2.5)
    geometria["qr_zona"] = {"u0": u0, "v0": v0, "u1": u1, "v1": v1}

    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(x0 * mm, y_pdf(y + 3.6), "FEDERAZIONE NAZIONALE")
    c.drawString(x0 * mm, y_pdf(y + 7.6), "MAESTRI DEL LAVORO")

    c.setFillColor(BLU)
    c.setFont("Helvetica-Bold", F_TITOLO)
    c.drawString(x0 * mm, y_pdf(y + 14.6),
                 "QUESTIONARIO VALUTAZIONE INCONTRO \u2013 OMNIA TFS")

    c.setFillColor(GRIGIO)
    c.setFont("Helvetica", 7.2)
    c.drawString(x0 * mm, y_pdf(y + 18.6), "RIFERIMENTO: " + etichetta_leggibile)

    # ---------------- istruzioni ----------------
    y = CONT_Y0 + 19.0 + 2.0
    c.setFillColor(black)
    c.circle((x0 + 2.4) * mm, y_pdf(y + 2.2), BOLLA_R * mm, stroke=1, fill=1)
    c.setFont("Helvetica-Bold", 7.6)
    c.drawString((x0 + 6.2) * mm, y_pdf(y + 2.9),
                 "COME COMPILARE:  annerisci completamente la casella con penna "
                 "nera o blu.  Non usare la matita.")

    # ---------------- griglia domande, 2 colonne ----------------
    col_w = lay["col_w"]
    col_x = [x0, x0 + col_w + COL_GAP]
    y_col = [lay["y_inizio"], lay["y_inizio"]]

    for idx, dom in enumerate(DOMANDE):
        col = idx % 2
        bx, by = col_x[col], y_col[col]
        h = altezza_domanda(dom, idx + 1, col_w, riga_opz, f_testo)

        c.setStrokeColor(HexColor("#B4B4B4"))
        c.setLineWidth(0.6)
        c.rect(bx * mm, y_pdf(by + h), col_w * mm, h * mm, stroke=1, fill=0)

        righe, inline = righe_domanda(dom, idx + 1, col_w, f_testo)
        h_riga = f_testo * 0.352778 + 1.1
        c.setFillColor(black)
        c.setFont("Helvetica-Bold", f_testo)
        ty = by + PAD_BOX + f_testo * 0.352778
        for k, r in enumerate(righe):
            c.drawString((bx + PAD_BOX) * mm, y_pdf(ty), r)
            if k == len(righe) - 1 and inline:
                c.setFont("Helvetica-Oblique", 6.6)
                c.setFillColor(GRIGIO)
                c.drawString((bx + PAD_BOX) * mm +
                             stringWidth(r, "Helvetica-Bold", f_testo) + 2.2 * mm,
                             y_pdf(ty), _nota(dom))
                c.setFillColor(black)
                c.setFont("Helvetica-Bold", f_testo)
            ty += h_riga
        if not inline:
            c.setFont("Helvetica-Oblique", 6.6)
            c.setFillColor(GRIGIO)
            c.drawString((bx + PAD_BOX) * mm, y_pdf(ty), _nota(dom))
            ty += 6.6 * 0.352778 + 1.0
        ty += 1.4

        geo_opz = []
        for j, opz in enumerate(dom["opzioni"]):
            cy = ty + j * riga_opz + riga_opz / 2.0 - 1.0
            cx = bx + PAD_BOX + BOLLA_R
            c.setStrokeColor(black)
            c.setFillColor(white)
            c.setLineWidth(BOLLA_SPESSORE)
            c.circle(cx * mm, y_pdf(cy), BOLLA_R * mm, stroke=1, fill=0)
            c.setFillColor(black)
            c.setFont("Helvetica", f_testo)
            c.drawString((cx + BOLLA_R + 2.0) * mm, y_pdf(cy + 1.2), opz)
            u, v = norm(cx, cy)
            geo_opz.append({"indice": j, "etichetta": opz, "u": u, "v": v})

        geometria["domande"].append({
            "id": dom["id"], "numero": idx + 1, "testo": dom["testo"],
            "tipo": dom["tipo"], "scala": dom["scala"], "opzioni": geo_opz})

        y_col[col] = by + h + 2.4

    # ---------------- area commenti ----------------
    y = min(max(y_col) + 0.5, CONT_Y1 - H_COMMENTI)
    c.setStrokeColor(HexColor("#B4B4B4"))
    c.setLineWidth(0.6)
    c.rect(x0 * mm, y_pdf(y + H_COMMENTI), larghezza * mm, H_COMMENTI * mm,
           stroke=1, fill=0)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", f_testo)
    c.drawString((x0 + PAD_BOX) * mm, y_pdf(y + PAD_BOX + 2.4),
                 "Commenti facoltativi:")
    c.setStrokeColor(HexColor("#DCDCDC"))
    yy = y + 9.0
    while yy < y + H_COMMENTI - 2.0:
        c.line((x0 + PAD_BOX) * mm, y_pdf(yy),
               (x0 + larghezza - PAD_BOX) * mm, y_pdf(yy))
        yy += 4.6

    cu0, cv0 = norm(x0, y)
    cu1, cv1 = norm(x0 + larghezza, y + H_COMMENTI)
    geometria["commenti_zona"] = {"u0": cu0, "v0": cv0, "u1": cu1, "v1": cv1}

    geometria["rettangolo_marker_mm"] = {
        "x0": rif_x0, "y0": rif_y0, "larghezza": rif_w, "altezza": rif_h}
    geometria["raggio_bolla_mm"] = BOLLA_R
    return geometria


# --------------------------------------------------------------------------
# 5. MAIN
# --------------------------------------------------------------------------
def payload_da_campi(consolato, scuola, classe, data, relatore):
    """Contenuto del QR: campi separati da '|', prefisso di riconoscimento."""
    campi = [str(x).replace("|", "/").strip()
             for x in (consolato, scuola, classe, data, relatore)]
    return "OMNIA|" + "|".join(campi)


def etichetta_da_payload(payload):
    p = payload.split("|")
    return "  \u00b7  ".join(x for x in p[1:] if x)


def main():
    ap = argparse.ArgumentParser(
        description="Genera le schede OMNIA-TFS in versione a lettura ottica.")
    ap.add_argument("--rif", help="Riferimento singolo: "
                    "\"consolato|scuola|classe|data|relatore\"")
    ap.add_argument("--copie", type=int, default=1,
                    help="Numero di copie per il riferimento singolo")
    ap.add_argument("--da-csv", help="CSV con colonne "
                    "consolato;scuola;classe;data;relatore;copie")
    ap.add_argument("--out", default="schede.pdf", help="PDF di uscita")
    ap.add_argument("--template", default="template.json",
                    help="File di geometria per lo script di lettura")
    ap.add_argument("--solo-template", action="store_true",
                    help="Genera solo il template.json, senza PDF stampabile")
    args = ap.parse_args()

    lotti = []
    if args.da_csv:
        with open(args.da_csv, newline="", encoding="utf-8-sig") as f:
            for riga in csv.DictReader(f, delimiter=";"):
                lotti.append((
                    payload_da_campi(riga.get("consolato", ""), riga.get("scuola", ""),
                                     riga.get("classe", ""), riga.get("data", ""),
                                     riga.get("relatore", "")),
                    int(riga.get("copie", 1) or 1)))
    elif args.rif:
        campi = (args.rif.split("|") + [""] * 5)[:5]
        lotti.append((payload_da_campi(*campi), max(1, args.copie)))
    else:
        lotti.append((payload_da_campi("PROVA", "Scuola di prova", "3A",
                                       "2026-10-14", "Rossi"), 1))

    out = args.out if not args.solo_template else os.devnull
    c = rl_canvas.Canvas(out, pagesize=A4)
    c.setTitle("Questionario valutazione incontro - OMNIA TFS")
    lay = calcola_layout()

    geometria = None
    totale = 0
    for payload, copie in lotti:
        n = 1 if args.solo_template else copie
        for _ in range(n):
            g = disegna_scheda(c, payload, etichetta_da_payload(payload), lay)
            geometria = geometria or g
            c.showPage()
            totale += 1
        if args.solo_template:
            break
    c.save()

    geometria["versione"] = 1
    geometria["pagina_mm"] = {"larghezza": PAG_W_MM, "altezza": PAG_H_MM}
    with open(args.template, "w", encoding="utf-8") as f:
        json.dump(geometria, f, ensure_ascii=False, indent=1)

    if args.solo_template:
        print("Template salvato in %s" % args.template)
    else:
        print("Generate %d schede in %s" % (totale, args.out))
        print("Template geometrico salvato in %s (serve a leggi_schede.py)"
              % args.template)


if __name__ == "__main__":
    sys.exit(main())
