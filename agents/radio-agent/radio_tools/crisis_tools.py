"""Narzędzia `crisis-tools`: deterministyczne obliczenia, żeby model niczego nie liczył "z głowy"."""

import math
from difflib import SequenceMatcher

from radio_tools.common import audited, tokens


# Sphere Handbook: min. 15 l wody/os./dobę (pitna + gotowanie + higiena), 2100 kcal/os./dobę.
SURVIVAL_DRINKING_L = 3.0
BASIC_WATER_L = 15.0
KCAL_PER_PERSON = 2100


def fuel_runtime(litry: float, zuzycie_l_h: float, rezerwa_proc: float = 10.0) -> dict:
    """Ile godzin popracuje agregat/sprzęt na danym paliwie.

    litry: ilość paliwa; zuzycie_l_h: zużycie w l/h przy obecnym obciążeniu;
    rezerwa_proc: % paliwa zostawiony jako rezerwa (domyślnie 10).
    """
    if litry < 0 or zuzycie_l_h <= 0 or not 0 <= rezerwa_proc < 100:
        raise ValueError("litry>=0, zuzycie_l_h>0, 0<=rezerwa_proc<100")
    uzyteczne = litry * (1 - rezerwa_proc / 100)
    h = uzyteczne / zuzycie_l_h
    return {
        "godziny": round(h, 2),
        "hh_mm": f"{int(h)}h {round((h - int(h)) * 60):02d}min",
        "paliwo_uzyteczne_l": round(uzyteczne, 2),
        "rezerwa_l": round(litry - uzyteczne, 2),
        "wzor": "litry*(1-rezerwa/100)/zuzycie_l_h",
    }


def water_needs(osoby: int, dni: float, poziom: str = "podstawowy") -> dict:
    """Zapotrzebowanie na wodę. poziom: 'przetrwanie' (3 l pitnej/os./dobę) lub 'podstawowy' (15 l, norma Sphere)."""
    if osoby <= 0 or dni <= 0:
        raise ValueError("osoby>0, dni>0")
    per = {"przetrwanie": SURVIVAL_DRINKING_L, "podstawowy": BASIC_WATER_L}.get(poziom)
    if per is None:
        raise ValueError("poziom: 'przetrwanie' | 'podstawowy'")
    return {"litry": round(osoby * dni * per, 1), "l_na_osobe_na_dobe": per, "zrodlo_normy": "Sphere Handbook (przybliżenie)"}


def food_needs(osoby: int, dni: float, kcal_na_osobe: int = KCAL_PER_PERSON) -> dict:
    """Zapotrzebowanie kaloryczne (domyślnie 2100 kcal/os./dobę, norma Sphere)."""
    if osoby <= 0 or dni <= 0:
        raise ValueError("osoby>0, dni>0")
    return {"kcal_lacznie": round(osoby * dni * kcal_na_osobe), "kcal_na_osobe_na_dobe": kcal_na_osobe}


def distance(lat1: float, lon1: float, lat2: float, lon2: float) -> dict:
    """Odległość w linii prostej (haversine) i azymut z punktu 1 do 2."""
    R = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 2 * R * math.asin(math.sqrt(a))
    brng = (math.degrees(math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) + 360) % 360
    return {"km": round(km, 3), "azymut_stopnie": round(brng, 1)}


_STOP = {"i", "w", "z", "na", "do", "po", "od", "ze", "sie", "jest", "sa", "to", "ul", "ulica", "ulicy", "oraz", "nie", "ze", "przy"}


def _sig(text: str) -> set[str]:
    return {t for t in tokens(text) if t not in _STOP}


def dedupe_events(teksty: list[str], prog: float = 0.6) -> dict:
    """Grupuje zgłoszenia o tym samym zdarzeniu (Jaccard na tokenach bez ogonków + podobieństwo znaków).

    Zwraca klastry indeksów; pierwszy element klastra = reprezentant. prog 0..1 (wyżej = ostrzej).
    """
    sigs = [_sig(t) for t in teksty]
    clusters: list[list[int]] = []
    for i, s in enumerate(sigs):
        for cl in clusters:
            r = cl[0]
            inter, union = len(s & sigs[r]), len(s | sigs[r]) or 1
            score = max(inter / union, SequenceMatcher(None, teksty[i].lower(), teksty[r].lower()).ratio())
            if score >= prog:
                cl.append(i)
                break
        else:
            clusters.append([i])
    return {
        "klastry": [{"reprezentant": c[0], "indeksy": c, "tekst": teksty[c[0]]} for c in clusters],
        "unikalne": len(clusters),
        "duplikaty": len(teksty) - len(clusters),
    }


TOOLS = [fuel_runtime, water_needs, food_needs, distance, dedupe_events]
TOOLS = [audited("crisis-tools")(_f) for _f in TOOLS]  # audyt każdego wywołania
