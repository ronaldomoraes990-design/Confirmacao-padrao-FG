import io
import re
import sqlite3
import urllib.parse
from datetime import datetime
from pathlib import Path

import fitz  # PyMuPDF
import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).parent
ASSETS = BASE / "assets"
LOGO = ASSETS / "logo_fg.jpeg"
HEADER_PLANE = ASSETS / "header_plane.jpg"
WINDOW_PLANE = ASSETS / "window_plane.jpg"
DB = BASE / "historico_viagens.db"

st.set_page_config(page_title="FG Viagens Corporate - Confirmação Final", layout="wide")

W, H = 1024, 1536
NAVY = (0, 38, 86)
NAVY2 = (0, 30, 70)
ORANGE = (255, 106, 0)
DARK = (25, 36, 52)
GREY = (91, 101, 115)
LIGHT = (246, 249, 253)
WHITE = (255, 255, 255)
BORDER = (205, 217, 230)
GREEN = (28, 164, 77)

IATA_CITIES = {
    "GRU": "São Paulo Guarulhos", "CGH": "São Paulo Congonhas", "VCP": "Campinas Viracopos",
    "CWB": "Curitiba", "BEL": "Belém", "MAO": "Manaus", "GYN": "Goiânia", "BSB": "Brasília",
    "SDU": "Rio de Janeiro Santos Dumont", "GIG": "Rio de Janeiro Galeão", "CNF": "Belo Horizonte",
    "REC": "Recife", "SSA": "Salvador", "FOR": "Fortaleza", "POA": "Porto Alegre", "FLN": "Florianópolis"
}

AIRLINE_NAMES = {
    "AD": "Azul", "LA": "LATAM", "JJ": "LATAM", "G3": "GOL", "TP": "TAP", "LH": "Lufthansa", "CM": "Copa",
    "AA": "American", "DL": "Delta", "AV": "Avianca", "AF": "Air France", "KL": "KLM", "IB": "Iberia"
}


def get_font(size: int, bold: bool = False):
    candidates = []
    if bold:
        candidates += [
            "C:/Windows/Fonts/verdanab.ttf", "C:/Windows/Fonts/Verdana Bold.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/Verdana_Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    candidates += [
        "C:/Windows/Fonts/verdana.ttf", "C:/Windows/Fonts/Verdana.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Verdana.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def text_size(draw, text, font):
    b = draw.textbbox((0, 0), str(text), font=font)
    return b[2]-b[0], b[3]-b[1]


def fit_size(draw, text, max_w, start, min_size=8, bold=False):
    text = str(text or "")
    for s in range(start, min_size-1, -1):
        f = get_font(s, bold)
        if draw.textlength(text, font=f) <= max_w:
            return s
    return min_size


def draw_wrapped(draw, xy, text, size=16, bold=False, fill=DARK, max_width=300, max_lines=None, line_gap=4):
    x, y = xy
    text = str(text or "").strip()
    if not text:
        return y
    font = get_font(size, bold)
    words = text.replace("\n", " ").split()
    lines, line = [], ""
    for w in words:
        test = (line + " " + w).strip()
        if draw.textlength(test, font=font) <= max_width:
            line = test
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        # add ellipsis to last line if needed
        last = lines[-1]
        while draw.textlength(last + "...", font=font) > max_width and len(last) > 3:
            last = last[:-1]
        lines[-1] = last + "..."
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=fill)
        y += size + line_gap
    return y


def draw_center(draw, box, text, size=16, bold=False, fill=DARK):
    x1, y1, x2, y2 = box
    s = fit_size(draw, text, x2-x1-8, size, 8, bold)
    font = get_font(s, bold)
    tw, th = text_size(draw, text, font)
    draw.text((x1+(x2-x1-tw)/2, y1+(y2-y1-th)/2-1), str(text), font=font, fill=fill)


def rounded(draw, xy, radius=16, fill=WHITE, outline=BORDER, width=2):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def fmt_money(s):
    if not s:
        return ""
    s = str(s).strip()
    if s.startswith("R$"):
        return s
    m = re.search(r"([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+,[0-9]{2})", s)
    return f"R$ {m.group(1)}" if m else s


def money_to_float(s):
    if not s:
        return 0.0
    m = re.search(r"([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+,[0-9]{2})", str(s))
    if not m:
        return 0.0
    return float(m.group(1).replace('.', '').replace(',', '.'))


def float_to_money(v):
    return f"R$ {v:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')


def pdf_text(uploaded_file):
    if uploaded_file is None:
        return ""
    data = uploaded_file.read()
    uploaded_file.seek(0)
    out = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for p in doc:
            out.append(p.get_text("text"))
    return "\n".join(out)


def clean(t):
    return re.sub(r"[ \t]+", " ", t or "")


def first(patterns, text, default=""):
    for p in patterns:
        m = re.search(p, text, flags=re.I | re.M | re.S)
        if m:
            return m.group(1).strip(" \n\t:-")
    return default


def extract_air(text):
    t = clean(text).upper()
    passenger = first([
        r"PASSAGEIRO\s*[:\-]?\s*([A-ZÀ-Ú ]{8,})(?:\n|LOCALIZADOR|BILHETE|VOO|CPF|DOCUMENTO)",
        r"NOME\s*[:\-]?\s*([A-ZÀ-Ú ]{8,})(?:\n|CPF|DOCUMENTO|LOCALIZADOR)",
        r"PASSENGER\s*[:\-]?\s*([A-ZÀ-Ú ]{8,})(?:\n|TICKET)",
    ], t)
    ticket = first([
        r"(?:BILHETE|TICKET|E-TICKET|ETKT|TKT)\s*[:\-]?\s*([0-9]{3}[\- ]?[0-9]{10})",
        r"\b([0-9]{3}[\- ]?[0-9]{10})\b",
    ], t)
    locator = first([
        r"(?:LOCALIZADOR|LOC|RESERVA|RECORD LOCATOR|C[ÓO]DIGO DA RESERVA)\s*[:\-]?\s*([A-Z0-9]{5,8})",
        r"\b([A-Z0-9]{6})\b(?=.{0,40}(?:LOCALIZADOR|RESERVA))",
    ], t)
    flight = first([
        r"\b((?:LA|JJ|AD|G3|TP|LH|CM|AA|DL|AV|AF|KL|IB|EK|QR)\s?\d{2,5})\b",
        r"VOO\s*[:\-]?\s*([A-Z]{1,3}\s?\d{2,5})",
    ], t)
    cia = first([r"\b(LATAM|AZUL|GOL|TAP|LUFTHANSA|COPA|AMERICAN AIRLINES|AMERICAN|DELTA|AVIANCA|AIR FRANCE|KLM|IBERIA|EMIRATES|QATAR)\b"], t)
    if not cia and flight:
        cia = AIRLINE_NAMES.get(re.match(r"[A-Z]+", flight.replace(" ", "")).group(0), "")
    date = first([r"\b(\d{2}/\d{2}/\d{4})\b", r"\b(\d{2}-\d{2}-\d{4})\b"], t)
    times = re.findall(r"\b([0-2]?\d[:H][0-5]\d)\b", t)
    partida = times[0].replace("H", ":") if len(times) > 0 else ""
    chegada = times[1].replace("H", ":") if len(times) > 1 else ""
    ignore = {"CPF", "PDF", "WWW", "COM", "BRL", "CEP", "TKT", "ETK", "CNPJ", "GOL", "TAP", "KLM", "TAM"}
    iatas = [x for x in re.findall(r"\b[A-Z]{3}\b", t) if x not in ignore]
    origin = iatas[0] if len(iatas) >= 1 else ""
    dest = iatas[1] if len(iatas) >= 2 else ""
    values = re.findall(r"R\$\s*([0-9\.]+,[0-9]{2})", t)
    total = fmt_money(values[-1]) if values else ""
    return {"passageiro": passenger, "bilhete": ticket, "localizador": locator, "cia": cia, "voo": flight.replace(" ", ""), "data": date, "origem": origin, "destino": dest, "partida": partida, "chegada": chegada, "total": total}


def extract_hotel(text):
    t = clean(text).upper()
    hotel = first([
        r"HOTEL\s*\n?\s*([A-ZÀ-Ú0-9 '&\.\-]+?)(?:\n| ENDERE| LOCALIZADOR| APARTAMENTO| CHECK)",
        r"HOSPEDAGEM\s*\n?\s*([A-ZÀ-Ú0-9 '&\.\-]+?)(?:\n| ENDERE| LOCALIZADOR)",
    ], t)
    address = first([
        r"ENDERE[CÇ]O\s*[:\-]?\s*(.+?)(?:LOCALIZADOR|APARTAMENTO|CHECK-IN|CHECK IN|ADULTOS|\n)",
        r"ENDERE[CÇ]O\s*[:\-]?\s*(.+)",
    ], t)
    locator = first([r"LOCALIZADOR\s*[:\-]?\s*([A-Z0-9\-]+)", r"CONFIRMA[CÇ][AÃ]O\s*[:\-]?\s*([A-Z0-9\-]+)", r"RESERVA\s*[:\-]?\s*([A-Z0-9\-]+)"], t)
    checkin = first([r"CHECK[\- ]?IN\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})"], t)
    checkout = first([r"CHECK[\- ]?OUT\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})"], t)
    regime = first([r"REGIME\s*[:\-]?\s*([^\n]+?)(?: SENIORES| PASSAGEIROS| CANCELAMENTO|$)"], t)
    values = re.findall(r"R\$\s*([0-9\.]+,[0-9]{2})", t)
    total = fmt_money(values[-1]) if values else ""
    return {"hotel": hotel, "endereco": address, "checkin": checkin, "checkout": checkout, "regime": regime, "localizador_hotel": locator, "valor_hotel": total}


def draw_icon_circle(draw, center, text, fill=NAVY):
    x, y = center
    r = 31
    draw.ellipse((x-r, y-r, x+r, y+r), fill=fill)
    draw_center(draw, (x-r, y-r, x+r, y+r), text, 25, True, WHITE)


def draw_header(img, draw):
    draw.rectangle((0, 0, W, 170), fill=NAVY2)
    if HEADER_PLANE.exists():
        hp = Image.open(HEADER_PLANE).convert("RGB").resize((550, 170))
        img.paste(hp, (474, 0))
    draw.polygon([(470, 0), (510, 0), (470, 170), (430, 170)], fill=WHITE)
    draw.polygon([(490, 0), (510, 0), (470, 170), (450, 170)], fill=ORANGE)
    if LOGO.exists():
        lg = Image.open(LOGO).convert("RGB")
        lg.thumbnail((125, 125))
        img.paste(lg, (35, 22))
    draw_wrapped(draw, (178, 32), "FG VIAGENS", 31, True, WHITE, 260, 1)
    draw_wrapped(draw, (178, 72), "CORPORATE", 23, True, ORANGE, 260, 1)
    draw_wrapped(draw, (178, 108), "Gestão inteligente\nde viagens corporativas", 15, False, WHITE, 230, 2)


def draw_timeline(draw):
    x = 64
    draw.line((x, 292, x, 1178), fill=NAVY, width=2)
    for y in [300, 382, 710, 820, 1148]:
        draw.ellipse((x-4, y-4, x+4, y+4), fill=ORANGE if y == 720 else NAVY)
    draw_icon_circle(draw, (64, 276), "👤")
    draw_icon_circle(draw, (64, 390), "✈")
    draw_icon_circle(draw, (64, 710), "⌖", ORANGE)
    draw_icon_circle(draw, (64, 815), "▣")
    draw_icon_circle(draw, (64, 1150), "⚑")


def airline_logo_text(draw, x, y, cia):
    cia = (cia or "CIA").strip().upper()
    brand = "Azul" if "AZUL" in cia else ("LATAM" if "LATAM" in cia else ("GOL" if "GOL" in cia else cia.title()))
    color = NAVY if brand != "GOL" else ORANGE
    draw_wrapped(draw, (x, y), brand, 32, True, color, 210, 1)
    draw_wrapped(draw, (x, y+40), "Linhas Aéreas", 11, False, NAVY, 210, 1)


def flight_card(draw, box, label, f, is_return=False):
    x1, y1, x2, y2 = box
    draw.rounded_rectangle((x1, y1-45, x1+85, y1-9), radius=6, fill=ORANGE)
    draw_center(draw, (x1, y1-45, x1+85, y1-9), label, 17, True, WHITE)
    draw_wrapped(draw, (x1, y1-76), f.get("data", ""), 18, True, ORANGE, 135, 1)
    rounded(draw, box, 16, WHITE, BORDER, 2)
    cia = f.get("cia", "")
    voo = f.get("voo", "")
    loc = f.get("localizador", "")
    origem = f.get("origem", "")
    destino = f.get("destino", "")
    if is_return and f.get("ret_origem"):
        origem = f.get("ret_origem")
        destino = f.get("ret_destino")
        voo = f.get("ret_voo") or voo
        loc = f.get("ret_localizador") or loc
    airline_logo_text(draw, x1+22, y1+24, cia)
    draw_wrapped(draw, (x2-137, y1+32), "VOO", 13, True, GREY, 42, 1)
    draw_wrapped(draw, (x2-92, y1+28), voo, 20, True, NAVY, 88, 1)
    draw_wrapped(draw, (x2-128, y1+74), "LOCALIZADOR", 10, True, GREY, 125, 1)
    draw_wrapped(draw, (x2-128, y1+94), loc, 14, True, ORANGE, 125, 1)
    draw_wrapped(draw, (x1+25, y1+126), origem or "ORI", 27, True, NAVY, 90, 1)
    draw_wrapped(draw, (x2-112, y1+126), destino or "DST", 27, True, NAVY, 90, 1)
    draw.line((x1+150, y1+145, x2-150, y1+145), fill=NAVY, width=2)
    draw_center(draw, (x1+180, y1+126, x2-180, y1+166), "✈", 26, True, NAVY)
    draw_wrapped(draw, (x1+25, y1+162), IATA_CITIES.get(origem, ""), 11, False, DARK, 130, 2)
    draw_wrapped(draw, (x2-112, y1+162), IATA_CITIES.get(destino, ""), 11, False, DARK, 130, 2)
    draw_wrapped(draw, (x1+25, y1+220), f.get("partida", ""), 22, True, ORANGE, 105, 1)
    draw_wrapped(draw, (x2-135, y1+220), f.get("chegada", ""), 22, True, ORANGE, 105, 1)
    draw_wrapped(draw, (x1+25, y1+248), "PARTIDA", 10, True, GREY, 110, 1)
    draw_wrapped(draw, (x2-135, y1+248), "CHEGADA", 10, True, GREY, 110, 1)
    draw_wrapped(draw, (x1+25, y2-31), "BILHETE:", 12, True, DARK, 70, 1)
    draw_wrapped(draw, (x1+96, y2-31), f.get("bilhete", ""), 13, True, NAVY, 275, 1)


def hotel_card(draw, box, h):
    x1, y1, x2, y2 = box
    rounded(draw, box, 16, WHITE, BORDER, 2)
    draw.rounded_rectangle((x1, y1, x1+205, y1+38), radius=8, fill=ORANGE)
    draw_center(draw, (x1, y1, x1+205, y1+38), "HOTEL / HOSPEDAGEM", 15, True, WHITE)
    draw_wrapped(draw, (x1+20, y1+56), (h.get("hotel") or "HOTEL NÃO INFORMADO").upper(), 14, True, NAVY, x2-x1-40, 2)
    draw_wrapped(draw, (x1+20, y1+102), (h.get("endereco") or "").upper(), 10, False, DARK, x2-x1-40, 2)
    draw.line((x1+20, y1+148, x2-20, y1+148), fill=BORDER, width=1)
    draw_wrapped(draw, (x1+20, y1+162), "DADOS DA HOSPEDAGEM", 12, True, NAVY, 200, 1)
    labels = [("Check-in:", h.get("checkin", "")), ("Check-out:", h.get("checkout", "")), ("Localizador:", h.get("localizador_hotel", "")), ("Regime:", h.get("regime", "")), ("Valor da hospedagem:", h.get("valor_hotel", ""))]
    yy = y1+190
    for lab, val in labels:
        draw_wrapped(draw, (x1+20, yy), lab, 11, False, NAVY, 155, 1)
        draw_wrapped(draw, (x1+205, yy), val, 11 if lab != "Valor da hospedagem:" else 15, True, ORANGE if lab in ["Localizador:", "Valor da hospedagem:"] else DARK, x2-x1-225, 1)
        yy += 23


def info_card(draw, box, title, body, icon):
    x1, y1, x2, y2 = box
    rounded(draw, box, 16, WHITE, BORDER, 2)
    draw_icon_circle(draw, (x1+45, (y1+y2)//2), icon)
    draw_wrapped(draw, (x1+88, y1+18), title, 16, True, NAVY, x2-x1-110, 1)
    draw_wrapped(draw, (x1+88, y1+45), body, 12, False, DARK, x2-x1-115, 2)


def resumo(draw, box, f, h, total_geral):
    x1, y1, x2, y2 = box
    rounded(draw, box, 16, WHITE, BORDER, 2)
    draw.rounded_rectangle((x1, y1, x2, y1+62), radius=14, fill=NAVY)
    draw_wrapped(draw, (x1+55, y1+20), "RESUMO EXECUTIVO DA RESERVA", 17, True, WHITE, x2-x1-65, 1)
    draw.rectangle((x1, y1+62, x2, y1+106), fill=NAVY)
    cols = [x1, x1+155, x1+275, x1+382, x2]
    headers = ["SERVIÇO", "LOCALIZADOR", "BILHETE", "VALOR"]
    for i, htxt in enumerate(headers):
        draw_center(draw, (cols[i], y1+62, cols[i+1], y1+106), htxt, 12, True, WHITE)
    for c in cols[1:-1]:
        draw.line((c, y1+62, c, y2-63), fill=BORDER, width=1)
    row1_y, row2_y = y1+106, y1+220
    draw.line((x1, row2_y, x2, row2_y), fill=BORDER, width=1)
    airline_logo_text(draw, x1+14, row1_y+18, f.get("cia", ""))
    draw_wrapped(draw, (x1+14, row1_y+73), f"{f.get('origem','')} → {f.get('destino','')}", 11, False, NAVY, 128, 1)
    draw_center(draw, (cols[1], row1_y, cols[2], row2_y), f.get("localizador", ""), 14, True, ORANGE)
    draw_center(draw, (cols[2], row1_y, cols[3], row2_y), f.get("bilhete", ""), 10, True, DARK)
    draw_center(draw, (cols[3], row1_y, cols[4], row2_y), f.get("total", ""), 11, True, DARK)
    draw_wrapped(draw, (x1+14, row2_y+28), "▦ HOTEL", 17, True, NAVY, 125, 1)
    draw_wrapped(draw, (x1+14, row2_y+62), h.get("hotel", ""), 9, False, DARK, 130, 3)
    draw_center(draw, (cols[1], row2_y, cols[2], y2-63), h.get("localizador_hotel", ""), 13, True, ORANGE)
    draw_center(draw, (cols[2], row2_y, cols[3], y2-63), "–", 18, True, DARK)
    draw_center(draw, (cols[3], row2_y, cols[4], y2-63), h.get("valor_hotel", ""), 11, True, DARK)
    draw.rounded_rectangle((x1, y2-63, x2, y2), radius=10, fill=ORANGE)
    draw_wrapped(draw, (x1+20, y2-42), "TOTAL DA VIAGEM", 14, True, WHITE, 220, 1)
    draw_wrapped(draw, (x2-170, y2-49), total_geral, 24, True, WHITE, 165, 1)


def support_card(draw, box, suporte):
    x1, y1, x2, y2 = box
    rounded(draw, box, 16, WHITE, BORDER, 2)
    draw.rounded_rectangle((x1, y1, x2, y1+54), radius=14, fill=NAVY)
    draw_wrapped(draw, (x1+55, y1+17), "SUPORTE FG VIAGENS CORPORATE", 15, True, WHITE, 350, 1)
    draw_wrapped(draw, (x1+80, y1+74), suporte.get("nome_suporte", "RONALDO MORAES"), 16, True, NAVY, 250, 1)
    draw_wrapped(draw, (x1+80, y1+100), suporte.get("cargo", "Consultor de Viagens Corporativas"), 11, False, DARK, 250, 1)
    draw_wrapped(draw, (x1+80, y1+130), "🟢 " + suporte.get("telefone", "11 97811-9011"), 12, True, DARK, 250, 1)
    draw_wrapped(draw, (x1+80, y1+158), "✉ " + suporte.get("email", "ronaldo@fgviagens.com.br"), 12, True, NAVY, 275, 1)
    draw.rounded_rectangle((x2-120, y1+80, x2-30, y1+170), radius=8, outline=BORDER, width=2, fill=WHITE)
    draw_center(draw, (x2-120, y1+80, x2-30, y1+170), "QR", 26, True, DARK)
    draw_wrapped(draw, (x2-125, y1+175), "Fale conosco\npelo WhatsApp", 10, False, NAVY, 110, 2)


def make_image(f, h, suporte):
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)
    draw_header(img, draw)
    # white body with curved top impression
    draw.rounded_rectangle((-10, 170, 590, 1536), radius=34, fill=WHITE, outline=None)
    draw.rectangle((590, 170, W, 1536), fill=WHITE)
    draw_timeline(draw)
    draw_wrapped(draw, (38, 198), "AGENDA EXECUTIVA DE VIAGEM", 28, True, NAVY, 520, 1)
    draw_wrapped(draw, (122, 254), "PASSAGEIRO", 17, True, GREY, 220, 1)
    draw_wrapped(draw, (122, 284), (f.get("passageiro") or "NOME DO PASSAGEIRO").upper(), 22, True, NAVY, 390, 2)
    draw_wrapped(draw, (548, 270), f"✉  {suporte.get('email','ronaldo@fgviagens.com.br')}   |   ☎  {suporte.get('telefone','11 97811-9011')}", 14, False, NAVY, 430, 1)
    # cards
    flight_card(draw, (118, 398, 500, 682), "IDA", f)
    rounded(draw, (118, 696, 500, 760), 12, LIGHT, BORDER, 1)
    draw_wrapped(draw, (136, 714), f"{IATA_CITIES.get(f.get('destino',''), f.get('destino','DESTINO'))} ({f.get('destino','')})".upper(), 15, True, NAVY, 260, 1)
    draw_wrapped(draw, (136, 742), "Tempo livre", 12, False, DARK, 160, 1)
    flight_card(draw, (118, 822, 500, 1080), "RETORNO", f, is_return=True)
    draw_wrapped(draw, (122, 1108), f"CHEGADA A {IATA_CITIES.get(f.get('destino',''), f.get('destino','')).upper()} ({f.get('destino','')})", 15, True, NAVY, 360, 1)
    draw_wrapped(draw, (122, 1135), "Fim da sua viagem. Até a próxima!", 12, False, DARK, 350, 1)
    hotel_card(draw, (38, 1185, 500, 1452), h)
    total = suporte.get("total_geral", "").strip()
    if not total:
        total_val = money_to_float(f.get("total", "")) + money_to_float(h.get("valor_hotel", ""))
        total = float_to_money(total_val) if total_val else f.get("total", "") or h.get("valor_hotel", "")
    resumo(draw, (520, 328, 990, 700), f, h, total)
    draw_wrapped(draw, (538, 713), "Valores referentes a bilhetes aéreos + hospedagem.", 11, False, NAVY, 420, 1)
    info_card(draw, (520, 742, 990, 818), "BAGAGEM", suporte.get("bagagem", "Franquia conforme política da companhia aérea."), "▣")
    info_card(draw, (520, 830, 990, 906), "DOCUMENTAÇÃO", suporte.get("documentacao", "Documento original com foto é obrigatório para embarque."), "☷")
    info_card(draw, (520, 918, 990, 1004), "CHEGUE COM ANTECEDÊNCIA", suporte.get("antecedencia", "Recomendamos chegar ao aeroporto com pelo menos 2h de antecedência."), "◷")
    support_card(draw, (520, 1022, 990, 1262), suporte)
    rounded(draw, (520, 1288, 990, 1452), 14, WHITE, BORDER, 2)
    draw_wrapped(draw, (538, 1312), suporte.get("titulo_msg", "DESEJAMOS UMA EXCELENTE VIAGEM!"), 16, True, ORANGE, 290, 1)
    draw_wrapped(draw, (538, 1350), suporte.get("mensagem", "A equipe FG Viagens Corporate permanece à disposição durante todo o seu deslocamento."), 12, False, DARK, 300, 3)
    if WINDOW_PLANE.exists():
        wp = Image.open(WINDOW_PLANE).convert("RGB").resize((150, 120))
        img.paste(wp, (825, 1318))
    # footer
    draw.rectangle((0, 1472, W, H), fill=NAVY)
    draw_wrapped(draw, (50, 1492), "🌐  www.fgviagens.com.br", 16, False, WHITE, 260, 1)
    draw_wrapped(draw, (390, 1492), "in  /fg-viagens-corporate", 16, False, WHITE, 260, 1)
    draw_wrapped(draw, (710, 1488), "Mais que viagens,\nconectamos pessoas e negócios.", 17, False, WHITE, 300, 2)
    return img


def image_bytes(img, fmt):
    out = io.BytesIO()
    if fmt == "PDF":
        img.convert("RGB").save(out, format="PDF", resolution=150)
    elif fmt == "PNG":
        img.save(out, format="PNG")
    else:
        img.save(out, format="JPEG", quality=96)
    out.seek(0)
    return out


def init_db():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS historico (
        id INTEGER PRIMARY KEY AUTOINCREMENT, criado_em TEXT, passageiro TEXT, cia TEXT, voo TEXT,
        origem TEXT, destino TEXT, localizador TEXT, bilhete TEXT, total_aereo TEXT, hotel TEXT,
        checkin TEXT, checkout TEXT, localizador_hotel TEXT, valor_hotel TEXT)""")
    con.commit(); con.close()


def save_history(f, h):
    con = sqlite3.connect(DB)
    con.execute("""INSERT INTO historico (criado_em, passageiro, cia, voo, origem, destino, localizador, bilhete, total_aereo, hotel, checkin, checkout, localizador_hotel, valor_hotel) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
        datetime.now().strftime("%d/%m/%Y %H:%M"), f.get("passageiro",""), f.get("cia",""), f.get("voo",""), f.get("origem",""), f.get("destino",""), f.get("localizador",""), f.get("bilhete",""), f.get("total",""), h.get("hotel",""), h.get("checkin",""), h.get("checkout",""), h.get("localizador_hotel",""), h.get("valor_hotel","")
    ))
    con.commit(); con.close()


def read_history():
    if not DB.exists(): return pd.DataFrame()
    con = sqlite3.connect(DB)
    df = pd.read_sql_query("SELECT * FROM historico ORDER BY id DESC LIMIT 100", con)
    con.close(); return df


init_db()
st.title("FG Viagens Corporate - Confirmação Final")
st.caption("Template final com logo FG padrão, fonte Verdana, extração por PDF, geração JPEG/PNG/PDF e histórico.")

with st.sidebar:
    st.header("Configurações fixas")
    suporte = {
        "nome_suporte": st.text_input("Nome do suporte", "RONALDO MORAES"),
        "cargo": st.text_input("Cargo", "Consultor de Viagens Corporativas"),
        "telefone": st.text_input("Telefone/WhatsApp", "11 97811-9011"),
        "email": st.text_input("E-mail", "ronaldo@fgviagens.com.br"),
        "bagagem": st.text_area("Bagagem", "Franquia conforme política da companhia aérea."),
        "documentacao": st.text_area("Documentação", "Documento original com foto é obrigatório para embarque."),
        "antecedencia": st.text_area("Antecedência", "Recomendamos chegar ao aeroporto com pelo menos 2h de antecedência."),
        "titulo_msg": st.text_input("Título da mensagem", "DESEJAMOS UMA EXCELENTE VIAGEM!"),
        "mensagem": st.text_area("Mensagem final", "A equipe FG Viagens Corporate permanece à disposição durante todo o seu deslocamento."),
        "total_geral": st.text_input("Total geral opcional", ""),
    }

c1, c2 = st.columns(2)
with c1:
    air_pdf = st.file_uploader("PDF do bilhete aéreo", type=["pdf"])
with c2:
    hotel_pdf = st.file_uploader("PDF da confirmação/voucher de hotel", type=["pdf"])

f = extract_air(pdf_text(air_pdf)) if air_pdf else {}
h = extract_hotel(pdf_text(hotel_pdf)) if hotel_pdf else {}

st.subheader("Revise os dados antes de gerar")
with st.expander("Dados do bilhete", expanded=True):
    a,b,c = st.columns(3)
    with a:
        f["passageiro"] = st.text_input("Passageiro", f.get("passageiro", ""))
        f["cia"] = st.text_input("Cia aérea", f.get("cia", ""))
        f["voo"] = st.text_input("Voo ida", f.get("voo", ""))
    with b:
        f["data"] = st.text_input("Data ida", f.get("data", ""))
        f["origem"] = st.text_input("Origem", f.get("origem", ""))
        f["destino"] = st.text_input("Destino", f.get("destino", ""))
    with c:
        f["localizador"] = st.text_input("Localizador", f.get("localizador", ""))
        f["bilhete"] = st.text_input("Bilhete", f.get("bilhete", ""))
        f["total"] = st.text_input("Total aéreo", f.get("total", ""))
    d,e = st.columns(2)
    f["partida"] = d.text_input("Hora partida", f.get("partida", ""))
    f["chegada"] = e.text_input("Hora chegada", f.get("chegada", ""))
    r1,r2,r3 = st.columns(3)
    f["ret_voo"] = r1.text_input("Voo retorno opcional", f.get("ret_voo", ""))
    f["ret_origem"] = r2.text_input("Origem retorno opcional", f.get("ret_origem", f.get("destino", "")))
    f["ret_destino"] = r3.text_input("Destino retorno opcional", f.get("ret_destino", f.get("origem", "")))

with st.expander("Dados do hotel", expanded=True):
    h1,h2 = st.columns(2)
    with h1:
        h["hotel"] = st.text_input("Nome do hotel", h.get("hotel", ""))
        h["endereco"] = st.text_area("Endereço", h.get("endereco", ""), height=70)
        h["localizador_hotel"] = st.text_input("Localizador / confirmação", h.get("localizador_hotel", ""))
    with h2:
        h["checkin"] = st.text_input("Check-in", h.get("checkin", ""))
        h["checkout"] = st.text_input("Check-out", h.get("checkout", ""))
        h["regime"] = st.text_input("Regime", h.get("regime", ""))
        h["valor_hotel"] = st.text_input("Valor total hotel", h.get("valor_hotel", ""))

if st.button("Gerar confirmação final", type="primary"):
    img = make_image(f, h, suporte)
    save_history(f, h)
    st.image(img, caption="Prévia final", use_container_width=True)
    jpeg = image_bytes(img, "JPEG")
    png = image_bytes(img, "PNG")
    pdf = image_bytes(img, "PDF")
    d1,d2,d3 = st.columns(3)
    d1.download_button("Baixar JPEG", jpeg, "confirmacao_fg_viagens.jpeg", "image/jpeg")
    d2.download_button("Baixar PNG", png, "confirmacao_fg_viagens.png", "image/png")
    d3.download_button("Baixar PDF", pdf, "confirmacao_fg_viagens.pdf", "application/pdf")
    msg = f"Olá, {f.get('passageiro','')}. Segue sua confirmação de viagem FG Viagens Corporate."
    st.link_button("Enviar mensagem pelo WhatsApp", "https://wa.me/?text=" + urllib.parse.quote(msg))

st.subheader("Histórico")
df = read_history()
if df.empty: st.info("Nenhuma confirmação gerada ainda.")
else: st.dataframe(df, use_container_width=True)
