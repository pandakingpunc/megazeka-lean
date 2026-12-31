"""Megazeka-Lean deterministik Türkçe → Lean 4 (v4.37.1 + Mathlib4) AST üreteci.

Yalnızca Python standart kütüphanesini kullanır. 11 matematik/mantık/onarım kategorisinde,
5 kullanıcı stilinde (sozel, klavye, gurultulu, karma, onarim), hem `ifade` (`:= by sorry`)
hem `ispat` (tam makine doğrulamalı kanıt) modlarında binlerce yapısal olarak çeşitlendirilmiş
kayıt üretir.

Kullanım:
  .venv\\Scripts\\python.exe src/ast_uret.py --seed 42 --out data/raw/ast_uretilen.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
from pathlib import Path

# =============================================================================
# 1. TÜRKÇE SESLİ UYUMU, OKUNUŞ VE GÜRÜLTÜ MOTORU
# =============================================================================

TR_LOWER_MAP = str.maketrans({"I": "ı", "İ": "i"})
KALIN_UNLULER = set("aıouAIOU")
INCE_UNLULER = set("eiöüEİÖÜ")
TUM_UNLULER = KALIN_UNLULER | INCE_UNLULER
FISTIKCI_SAHAP = set("fstkçşhpFSTKÇŞHP")

BIRLER = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
ONLAR = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]

HARF_OKUNUS = {
    "a": "a", "b": "be", "c": "ce", "d": "de", "e": "e", "f": "fe", "g": "ge",
    "h": "he", "i": "i", "k": "ke", "l": "le", "m": "me", "n": "ne", "p": "pe",
    "q": "ku", "r": "re", "s": "se", "t": "te", "u": "u", "v": "ve", "w": "dabulyu",
    "x": "iks", "y": "ye", "z": "ze",
}

ASALLAR = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97]


def lower_tr(s: str) -> str:
    return s.translate(TR_LOWER_MAP).lower()


def sayi_okunus(n: int) -> str:
    if n < 0:
        return f"eksi {sayi_okunus(-n)}"
    if n == 0:
        return "sıfır"
    if n < 10:
        return BIRLER[n]
    if n < 100:
        o, b = divmod(n, 10)
        return f"{ONLAR[o]} {BIRLER[b]}".strip()
    if n < 1000:
        y, k = divmod(n, 100)
        ys = "yüz" if y == 1 else f"{BIRLER[y]} yüz"
        return f"{ys} {sayi_okunus(k)}".strip() if k else ys
    return str(n)


def _son_unlu(kelime: str) -> str:
    for ch in reversed(lower_tr(kelime)):
        if ch in TUM_UNLULER:
            return ch
    return "e"


def _ikili(u: str) -> str:
    return "a" if u in KALIN_UNLULER else "e"


def _dortlu(u: str) -> str:
    if u in ("a", "ı"):
        return "ı"
    if u in ("e", "i"):
        return "i"
    if u in ("o", "u"):
        return "u"
    return "ü"


def ek_e(token: str) -> str:
    """Yönelme eki (-a/-e/-ya/-ye): 2'ye, 3'e, 6'ya, x'e."""
    ok = sayi_okunus(int(token)) if re.fullmatch(r"-?\d+", token) else HARF_OKUNUS.get(lower_tr(token), token)
    u = _son_unlu(ok)
    ek = _ikili(u)
    kay = "y" if lower_tr(ok)[-1] in TUM_UNLULER else ""
    return f"{token}'{kay}{ek}"


def ek_den(token: str) -> str:
    """Ayrılma eki (-dan/-den/-tan/-ten): 0'dan, 3'ten, 5'ten."""
    ok = sayi_okunus(int(token)) if re.fullmatch(r"-?\d+", token) else HARF_OKUNUS.get(lower_tr(token), token)
    u = _son_unlu(ok)
    bas = "t" if lower_tr(ok)[-1] in FISTIKCI_SAHAP else "d"
    return f"{token}'{bas}{_ikili(u)}n"


def ek_in(token: str) -> str:
    """Tamlayan eki (-ın/-in/-un/-ün/-nın/...): x'in, 2'nin, 3'ün."""
    ok = sayi_okunus(int(token)) if re.fullmatch(r"-?\d+", token) else HARF_OKUNUS.get(lower_tr(token), token)
    u = _son_unlu(ok)
    kay = "n" if lower_tr(ok)[-1] in TUM_UNLULER else ""
    return f"{token}'{kay}{_dortlu(u)}n"


def gurultu_ekle(metin: str, rng: random.Random) -> str:
    """Hafif, gerçekçi Türkçe klavye/dikte gürültüsü."""
    s = metin
    if rng.random() < 0.65:
        s = s.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    if rng.random() < 0.55:
        s = lower_tr(s)
    if rng.random() < 0.50:
        s = s.replace(".", "").replace(",", "")
    s = re.sub(r"\biçin\b", rng.choice(["icin", "icn", "için"]), s)
    s = re.sub(r"\bgerçel\b|\breel\b", rng.choice(["reel", "gercel", "real"]), s)
    return re.sub(r"\s+", " ", s).strip()


IFADE_SONEKLER = [
    "",
    " Bunu Lean 4 ifadesi olarak yaz.",
    " Lean 4'e çevir.",
    " Bu teoremi Lean 4 ile formal hale getir.",
    " Lean 4 (Mathlib4) teorem imzasını yaz.",
    " Formal ifadesini Lean 4'te ver.",
    " (Lean 4 autoformalization)",
]

ISPAT_SONEKLER = [
    " Bunu Lean 4'te ispatla.",
    " Lean 4 ile eksiksiz kanıtla.",
    " Teoremi Lean 4'te sorry olmadan ispatla.",
    " Lean 4 teoremini ve ispatını yaz.",
    " Formal kanıtını Lean 4'te ver.",
    " Bunu kanıtıyla birlikte Lean 4'e çevir.",
]

KLAVYE_IFADE_SON = [
    " lean4 yaz",
    " lean 4 ifadesi",
    " lean4e cevir",
    " formal ifade",
    "",
]

KLAVYE_ISPAT_SON = [
    " lean4 ispatla",
    " kanitla lean 4",
    " ispatini yaz",
    " lean4 tam kanit",
]

TIP_ADLARI = {
    "ℝ": ("reel", "gerçel", "ℝ"),
    "ℚ": ("rasyonel", "rasyonel", "ℚ"),
    "ℤ": ("tam", "tam", "ℤ"),
    "ℕ": ("doğal", "doğal", "ℕ"),
    "ℂ": ("karmaşık", "kompleks", "ℂ"),
}


def yhash(etiket: str) -> str:
    return "ast_" + hashlib.sha256(etiket.encode("utf-8")).hexdigest()[:12]


def thm_ad(prefix: str, idx: int) -> str:
    return f"{prefix}_{idx:04d}"


def format_girdi(
    rng: random.Random,
    mod: str,
    sozel: str,
    klavye: str,
    karma: str,
) -> tuple[str, str]:
    """(girdi, stil) döner. ispat modunda mutlaka ispat/kanıt ipucu bulunur."""
    stil = rng.choices(["sozel", "klavye", "gurultulu", "karma"], weights=[40, 22, 16, 22])[0]
    if mod == "ifade":
        if stil == "sozel":
            g = sozel + rng.choice(IFADE_SONEKLER)
        elif stil == "klavye":
            g = klavye + rng.choice(KLAVYE_IFADE_SON)
        elif stil == "gurultulu":
            g = gurultu_ekle(sozel + rng.choice(["", " lean 4 e cevir"]), rng)
        else:
            g = karma + rng.choice(["", " Lean 4 ifadesini yaz.", " Lean 4'e çevir."])
    else:
        if stil == "sozel":
            g = sozel + rng.choice(ISPAT_SONEKLER)
        elif stil == "klavye":
            g = klavye + rng.choice(KLAVYE_ISPAT_SON)
        elif stil == "gurultulu":
            g = gurultu_ekle(sozel + rng.choice([" ispatla", " lean 4 kanitini yaz", " kanitla"]), rng)
        else:
            g = karma + rng.choice([" Lean 4'te ispatla.", " Eksiksiz Lean 4 kanıtını yaz.", " Kanıtla."])
    return re.sub(r"\s+", " ", g).strip(), stil


def lean_terim_katsayi(c: int, var: str, ilk: bool = False) -> str:
    if c == 0:
        return ""
    if ilk:
        if c == 1:
            return var
        if c == -1:
            return f"-{var}"
        return f"{c} * {var}"
    if c > 0:
        return f" + {var}" if c == 1 else f" + {c} * {var}"
    return f" - {var}" if c == -1 else f" - {-c} * {var}"


def lean_sabit(c: int, ilk: bool = False) -> str:
    if c == 0:
        return "" if not ilk else "0"
    if ilk:
        return str(c)
    return f" + {c}" if c > 0 else f" - {-c}"


def tr_katsayi(c: int, var: str, ilk: bool = False) -> str:
    if c == 0:
        return ""
    if ilk:
        if c == 1:
            return var
        if c == -1:
            return f"-{var}"
        return f"{c}{var}"
    if c > 0:
        return f" + {var}" if c == 1 else f" + {c}{var}"
    return f" - {var}" if c == -1 else f" - {-c}{var}"


def poly2_str(a: int, b: int, c: int, x: str, lean: bool = False) -> str:
    parts = []
    if a != 0:
        sq = f"{x} ^ 2" if lean else f"{x}²"
        parts.append(lean_terim_katsayi(a, sq, True) if lean else tr_katsayi(a, sq, True))
    if b != 0:
        ilk = not parts
        parts.append(lean_terim_katsayi(b, x, ilk) if lean else tr_katsayi(b, x, ilk))
    if c != 0 or not parts:
        ilk = not parts
        parts.append(lean_sabit(c, ilk))
    return "".join(parts)


# =============================================================================
# 2. KATEGORİ ÜRETEÇLERİ (11 KATEGORİ, YÜZLERCE YAPISAL AİLE)
# =============================================================================

class Ureteci:
    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self.kayitlar: list[dict] = []
        self.sayac = 0
        self.gorulen_girdi: set[str] = set()
        self.gorulen_cikti: set[str] = set()

    def ekle(self, mod: str, kategori: str, girdi: str, cikti: str, stil: str, yapi_etiket: str):
        ng = re.sub(r"\s+", " ", lower_tr(girdi)).strip()
        # Çıktıda teorem adını normalize ederek kopyayı engelle
        nc = re.sub(r"^(?:theorem|lemma)\s+\w+", "theorem _T", cikti.strip())
        nc = re.sub(r"\s+", " ", nc)
        if ng in self.gorulen_girdi or nc in self.gorulen_cikti:
            return False
        self.gorulen_girdi.add(ng)
        self.gorulen_cikti.add(nc)
        self.sayac += 1
        self.kayitlar.append(
            {
                "id": f"ast_{self.sayac:05d}",
                "mod": mod,
                "kategori": kategori,
                "stil": stil,
                "girdi": girdi,
                "cikti": cikti.strip(),
                "kaynak": "ast",
                "yapi_hash": yhash(f"{mod}|{kategori}|{yapi_etiket}"),
            }
        )
        return True

    def _mod_sec(self, ispat_orani: float = 0.45) -> str:
        return "ispat" if self.rng.random() < ispat_orani else "ifade"

    # -------------------------------------------------------------------------
    # K1: CEBİR (Polinom, Özdeşlik, Denklem, Rasyonel)
    # -------------------------------------------------------------------------
    def uret_cebir(self, hedef: int):
        r = self.rng
        deg_cift = [("x", "y"), ("a", "b"), ("u", "v"), ("p", "q"), ("m", "n"), ("s", "t")]
        deg_tek = ["x", "y", "a", "b", "t", "u", "n", "k"]
        deg_uclu = [("a", "b", "c"), ("x", "y", "z"), ("u", "v", "w"), ("p", "q", "r")]
        tipler = ["ℝ", "ℤ", "ℚ"]
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 15:
            deneme += 1
            tip = r.choice(tipler)
            tad = TIP_ADLARI[tip][0]
            aile = r.randint(1, 14)
            mod = self._mod_sec(0.50)

            if aile == 1:
                # (p*x + q*y)^2 açılımı
                x, y = r.choice(deg_cift)
                p = r.choice([1, 2, 3, 4, 5])
                q = r.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5])
                lhs_l = f"({lean_terim_katsayi(p, x, True)}{lean_terim_katsayi(q, y, False)}) ^ 2"
                rhs_l = (
                    f"{lean_terim_katsayi(p*p, f'{x} ^ 2', True)}"
                    f"{lean_terim_katsayi(2*p*q, f'{x} * {y}', False)}"
                    f"{lean_terim_katsayi(q*q, f'{y} ^ 2', False)}"
                )
                lhs_t = f"({tr_katsayi(p, x, True)}{tr_katsayi(q, y, False)})²"
                rhs_t = f"{tr_katsayi(p*p, f'{x}²', True)}{tr_katsayi(2*p*q, f'{x}{y}', False)}{tr_katsayi(q*q, f'{y}²', False)}"
                sozel = f"Her {x}, {y} {tad} sayısı için {lhs_t} = {rhs_t} özdeşliği geçerlidir."
                klavye = f"{x} {y} {tad} ({tr_katsayi(p,x,True)}{tr_katsayi(q,y,False)})^2 = {rhs_t}"
                karma = f"∀ {x}, {y} ∈ {tip} için ${lhs_t} = {rhs_t}$ özdeşliği."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('cebir_kare', self.sayac)} ({x} {y} : {tip}) : {lhs_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"kare_{tip}_{p}_{1 if q>0 else -1}")

            elif aile == 2:
                # (a*x + b)*(c*x + d) çarpım açılımı
                x = r.choice(deg_tek)
                a, c = r.choice([1, 2, 3, 4]), r.choice([1, 2, 3])
                b = r.choice([-7, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6])
                d = r.choice([-6, -5, -3, -2, -1, 1, 2, 3, 4, 5, 7])
                A, B, C = a * c, a * d + b * c, b * d
                lhs_l = f"({lean_terim_katsayi(a, x, True)}{lean_sabit(b)}) * ({lean_terim_katsayi(c, x, True)}{lean_sabit(d)})"
                rhs_l = poly2_str(A, B, C, x, lean=True)
                lhs_t = f"({tr_katsayi(a, x, True)}{lean_sabit(b)})({tr_katsayi(c, x, True)}{lean_sabit(d)})"
                rhs_t = poly2_str(A, B, C, x, lean=False)
                sozel = f"Her {x} {tad} sayısı için {lhs_t} çarpımı {rhs_t} polinomuna eşittir."
                klavye = f"{x} {tad} {lhs_t} = {rhs_t}"
                karma = f"∀ {x} ∈ {tip}, ${lhs_t} = {rhs_t}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('polinom_carpim', self.sayac)} ({x} : {tip}) : {lhs_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"poly2_{tip}_{a}_{c}_{1 if b>0 else -1}_{1 if d>0 else -1}")

            elif aile == 3:
                # Doğrusal denklem çözümü: a*x + b = c -> x = k (tam/reel)
                x = r.choice(deg_tek)
                a = r.choice([2, 3, 4, 5, 6, 7, -2, -3, -4, -5])
                k = r.randint(-9, 9)
                b = r.randint(-12, 12)
                c = a * k + b
                sol_l = f"{lean_terim_katsayi(a, x, True)}{lean_sabit(b)}"
                sol_t = f"{tr_katsayi(a, x, True)}{lean_sabit(b)}"
                sozel = f"Bir {x} {tad} sayısı {sol_t} = {c} denklemini sağlıyorsa {x} = {k} olur."
                klavye = f"{x} {tad} {sol_t}={c} ise {x}={k}"
                karma = f"{x} ∈ {tip} ve ${sol_t} = {c}$ ise ${x} = {k}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "linarith"
                kod = f"theorem {thm_ad('dogrusal_denklem', self.sayac)} ({x} : {tip}) (h : {sol_l} = {c}) : {x} = {k} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"lin_eq_{tip}_{a}_{1 if b>=0 else -1}")

            elif aile == 4:
                # 2x2 lineer sistem: a1*x + b1*y = c1 ∧ a2*x + b2*y = c2 -> x = x0 ∧ y = y0
                x, y = r.choice(deg_cift)
                a1, b1 = r.choice([1, 2, 3]), r.choice([1, 2, -1, -2])
                a2, b2 = r.choice([1, 2, -1]), r.choice([1, -1, 2, 3])
                if a1 * b2 - a2 * b1 == 0:
                    continue
                x0, y0 = r.randint(-6, 6), r.randint(-6, 6)
                c1 = a1 * x0 + b1 * y0
                c2 = a2 * x0 + b2 * y0
                e1_l = f"{lean_terim_katsayi(a1, x, True)}{lean_terim_katsayi(b1, y, False)} = {c1}"
                e2_l = f"{lean_terim_katsayi(a2, x, True)}{lean_terim_katsayi(b2, y, False)} = {c2}"
                e1_t = f"{tr_katsayi(a1, x, True)}{tr_katsayi(b1, y, False)} = {c1}"
                e2_t = f"{tr_katsayi(a2, x, True)}{tr_katsayi(b2, y, False)} = {c2}"
                sozel = f"{x} ve {y} {tad} sayıları için {e1_t} ve {e2_t} ise {x} = {x0} ve {y} = {y0} olur."
                klavye = f"{x} {y} {tad} {e1_t}, {e2_t} => {x}={x0} ve {y}={y0}"
                karma = f"{x}, {y} ∈ {tip}, ${e1_t}$ ve ${e2_t}$ ise ${x} = {x0} \\land {y} = {y0}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "constructor <;> linarith"
                kod = f"theorem {thm_ad('sistem_2x2', self.sayac)} ({x} {y} : {tip}) (h1 : {e1_l}) (h2 : {e2_l}) : {x} = {x0} ∧ {y} = {y0} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"sys2_{tip}_{a1}_{b1}_{a2}_{b2}")

            elif aile == 5:
                # Küp farkı / toplamı veya (a+b)^3
                x, y = r.choice(deg_cift)
                p = r.choice([1, 2, 3])
                tur = r.choice(["kup_top", "kup_fark", "binom3_p", "binom3_m"])
                if tur == "kup_top":
                    lhs_l = f"({lean_terim_katsayi(p, x, True)}) ^ 3 + {y} ^ 3" if p > 1 else f"{x} ^ 3 + {y} ^ 3"
                    px = f"{p} * {x}" if p > 1 else x
                    rhs_l = f"({px} + {y}) * (({px}) ^ 2 - ({px}) * {y} + {y} ^ 2)"
                    pxt = f"{p}{x}" if p > 1 else x
                    sozel = f"Her {x}, {y} {tad} sayısı için ({pxt})³ + {y}³ ifadesi ({pxt} + {y})(({pxt})² - {pxt}{y} + {y}²) şeklinde çarpanlarına ayrılır."
                    klavye = f"{x} {y} {tad} ({pxt})^3 + {y}^3 carpanlara ayirma"
                    karma = f"∀ {x}, {y} ∈ {tip}, $({pxt})^3 + {y}^3 = ({pxt} + {y})(({pxt})^2 - {pxt}{y} + {y}^2)$."
                elif tur == "kup_fark":
                    px = f"{p} * {x}" if p > 1 else x
                    lhs_l = f"({px}) ^ 3 - {y} ^ 3" if p > 1 else f"{x} ^ 3 - {y} ^ 3"
                    rhs_l = f"({px} - {y}) * (({px}) ^ 2 + ({px}) * {y} + {y} ^ 2)"
                    pxt = f"{p}{x}" if p > 1 else x
                    sozel = f"Her {x}, {y} {tad} sayısı için ({pxt})³ - {y}³ = ({pxt} - {y})(({pxt})² + {pxt}{y} + {y}²) eşittir."
                    klavye = f"{x} {y} {tad} ({pxt})^3 - {y}^3 farki ozdesligi"
                    karma = f"∀ {x}, {y} ∈ {tip}, $({pxt})^3 - {y}^3 = ({pxt} - {y})(({pxt})^2 + {pxt}{y} + {y}^2)$."
                elif tur == "binom3_p":
                    k = r.choice([1, 2, 3])
                    lhs_l = f"({x} + {k} * {y}) ^ 3" if k > 1 else f"({x} + {y}) ^ 3"
                    rhs_l = f"{x} ^ 3 + {3*k} * {x} ^ 2 * {y} + {3*k*k} * {x} * {y} ^ 2 + {k**3} * {y} ^ 3"
                    kt = f"{k}{y}" if k > 1 else y
                    sozel = f"Her {x}, {y} {tad} sayısı için ({x} + {kt})³ = {x}³ + {3*k}{x}²{y} + {3*k*k}{x}{y}² + {k**3}{y}³ olur."
                    klavye = f"{x} {y} {tad} ({x}+{kt})^3 acilimi"
                    karma = f"∀ {x}, {y} ∈ {tip}, $({x}+{kt})^3 = {x}^3 + {3*k}{x}^2{y} + {3*k*k}{x}{y}^2 + {k**3}{y}^3$."
                else:
                    k = r.choice([1, 2, 3])
                    lhs_l = f"({x} - {k} * {y}) ^ 3" if k > 1 else f"({x} - {y}) ^ 3"
                    rhs_l = f"{x} ^ 3 - {3*k} * {x} ^ 2 * {y} + {3*k*k} * {x} * {y} ^ 2 - {k**3} * {y} ^ 3"
                    kt = f"{k}{y}" if k > 1 else y
                    sozel = f"Her {x}, {y} {tad} sayısı için ({x} - {kt})³ = {x}³ - {3*k}{x}²{y} + {3*k*k}{x}{y}² - {k**3}{y}³ özdeşliği sağlanır."
                    klavye = f"{x} {y} {tad} ({x}-{kt})^3 acilimi"
                    karma = f"∀ {x}, {y} ∈ {tip}, $({x}-{kt})^3 = {x}^3 - {3*k}{x}^2{y} + {3*k*k}{x}{y}^2 - {k**3}{y}^3$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('kup_ozdeslik', self.sayac)} ({x} {y} : {tip}) : {lhs_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"kup_{tur}_{tip}_{p}")

            elif aile == 6:
                # Üç değişkenli özdeşlikler: (a+b+c)^2, a^3+b^3+c^3-3abc, vb.
                a, b, c = r.choice(deg_uclu)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    lhs_l = f"({a} + {b} + {c}) ^ 2"
                    rhs_l = f"{a} ^ 2 + {b} ^ 2 + {c} ^ 2 + 2 * ({a} * {b} + {b} * {c} + {c} * {a})"
                    sozel = f"Her {a}, {b}, {c} {tad} sayısı için ({a} + {b} + {c})² = {a}² + {b}² + {c}² + 2({a}{b} + {b}{c} + {c}{a}) olur."
                    klavye = f"{a} {b} {c} {tad} ({a}+{b}+{c})^2 acilimi"
                    karma = f"∀ {a}, {b}, {c} ∈ {tip}, $({a}+{b}+{c})^2 = {a}^2+{b}^2+{c}^2+2({a}{b}+{b}{c}+{c}{a})$."
                elif sub == 2:
                    lhs_l = f"{a} ^ 3 + {b} ^ 3 + {c} ^ 3 - 3 * {a} * {b} * {c}"
                    rhs_l = f"({a} + {b} + {c}) * ({a} ^ 2 + {b} ^ 2 + {c} ^ 2 - {a} * {b} - {b} * {c} - {c} * {a})"
                    sozel = f"Her {a}, {b}, {c} {tad} sayısı için {a}³ + {b}³ + {c}³ - 3{a}{b}{c} = ({a}+{b}+{c})({a}²+{b}²+{c}²-{a}{b}-{b}{c}-{c}{a}) özdeşliği geçerlidir."
                    klavye = f"{a} {b} {c} {tad} {a}^3+{b}^3+{c}^3-3{a}{b}{c} carpanlara ayirma"
                    karma = f"∀ {a}, {b}, {c} ∈ {tip}, ${a}^3+{b}^3+{c}^3-3{a}{b}{c} = ({a}+{b}+{c})({a}^2+{b}^2+{c}^2-{a}{b}-{b}{c}-{c}{a})$."
                elif sub == 3:
                    lhs_l = f"({a} - {b}) ^ 2 + ({b} - {c}) ^ 2 + ({c} - {a}) ^ 2"
                    rhs_l = f"2 * ({a} ^ 2 + {b} ^ 2 + {c} ^ 2 - {a} * {b} - {b} * {c} - {c} * {a})"
                    sozel = f"Her {a}, {b}, {c} {tad} sayısı için ({a}-{b})² + ({b}-{c})² + ({c}-{a})² = 2({a}²+{b}²+{c}²-{a}{b}-{b}{c}-{c}{a}) sağlanır."
                    klavye = f"{a} {b} {c} {tad} ({a}-{b})^2+({b}-{c})^2+({c}-{a})^2 ozdesligi"
                    karma = f"∀ {a}, {b}, {c} ∈ {tip}, $({a}-{b})^2+({b}-{c})^2+({c}-{a})^2 = 2({a}^2+{b}^2+{c}^2-{a}{b}-{b}{c}-{c}{a})$."
                else:
                    k = r.choice([2, 3, 4])
                    lhs_l = f"({a} + {b}) * ({b} + {c}) * ({c} + {a}) + {a} * {b} * {c}"
                    rhs_l = f"({a} + {b} + {c}) * ({a} * {b} + {b} * {c} + {c} * {a})"
                    sozel = f"Her {a}, {b}, {c} {tad} sayısı için ({a}+{b})({b}+{c})({c}+{a}) + {a}{b}{c} = ({a}+{b}+{c})({a}{b}+{b}{c}+{c}{a}) özdeşliği doğrudur."
                    klavye = f"{a} {b} {c} {tad} ({a}+{b})({b}+{c})({c}+{a})+{a}{b}{c} ozdeslik"
                    karma = f"∀ {a}, {b}, {c} ∈ {tip}, $({a}+{b})({b}+{c})({c}+{a}) + {a}{b}{c} = ({a}+{b}+{c})({a}{b}+{b}{c}+{c}{a})$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('uclu_ozdeslik', self.sayac)} ({a} {b} {c} : {tip}) : {lhs_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"uclu_{sub}_{tip}")

            elif aile == 7:
                # Rasyonel kesir özdeşlikleri (ℝ veya ℚ, sıfır olmayan payda)
                ftip = r.choice(["ℝ", "ℚ"])
                ftad = TIP_ADLARI[ftip][0]
                x, y = r.choice(deg_cift)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    k, m = r.choice([1, 2, 3, 4]), r.choice([1, 2, 3, 5])
                    sozel = f"Sıfırdan farklı {x}, {y} {ftad} sayıları için {k}/{x} + {m}/{y} = ({k}{y} + {m}{x}) / ({x}{y}) olur."
                    klavye = f"{x}!=0 {y}!=0 {ftad} {k}/{x} + {m}/{y} = ({k}{y}+{m}{x})/({x}{y})"
                    karma = f"{x}, {y} ∈ {ftip}, ${x} \\ne 0, {y} \\ne 0$ ise $\\frac{{{k}}}{{{x}}} + \\frac{{{m}}}{{{y}}} = \\frac{{{k}{y} + {m}{x}}}{{{x}{y}}}$."
                    lhs_l = f"({k} : {ftip}) / {x} + ({m} : {ftip}) / {y}"
                    rhs_l = f"({k} * {y} + {m} * {x}) / ({x} * {y})"
                    hyps = f"(hx : {x} ≠ 0) (hy : {y} ≠ 0)"
                    proof = "field_simp"
                elif sub == 2:
                    c = r.choice([1, 2, 3, 4, 5])
                    sozel = f"{x} ≠ {c} ve {x} ≠ -{c} olan her {x} {ftad} sayısı için ({x}² - {c*c}) / ({x} - {c}) = {x} + {c} olur."
                    klavye = f"{x} {ftad} {x}!={c} ({x}^2-{c*c})/({x}-{c}) = {x}+{c}"
                    karma = f"{x} ∈ {ftip}, ${x} \\ne {c}$ ise $\\frac{{{x}^2 - {c*c}}}{{{x} - {c}}} = {x} + {c}$."
                    lhs_l = f"({x} ^ 2 - {c*c}) / ({x} - {c})"
                    rhs_l = f"{x} + {c}"
                    hyps = f"(hx : {x} - {c} ≠ 0)"
                    proof = "field_simp\n  ring"
                elif sub == 3:
                    k = r.choice([1, 2, 3, 4])
                    sozel = f"{x} ≠ 0 ve {x} + {k} ≠ 0 olan {x} {ftad} sayısı için 1/{x} - 1/({x} + {k}) = {k} / ({x}({x} + {k})) olur."
                    klavye = f"{x}!=0 {x}+{k}!=0 {ftad} 1/{x} - 1/({x}+{k}) = {k}/({x}*({x}+{k}))"
                    karma = f"{x} ∈ {ftip}, ${x} \\ne 0, {x}+{k} \\ne 0$ için $\\frac{{1}}{{{x}}} - \\frac{{1}}{{{x}+{k}}} = \\frac{{{k}}}{{{x}({x}+{k})}}$."
                    lhs_l = f"1 / {x} - 1 / ({x} + {k})"
                    rhs_l = f"({k} : {ftip}) / ({x} * ({x} + {k}))"
                    hyps = f"(hx : {x} ≠ 0) (hxk : {x} + {k} ≠ 0)"
                    proof = "field_simp\n  ring"
                else:
                    sozel = f"Sıfırdan farklı {x}, {y} {ftad} sayıları için ({x}/{y} + {y}/{x}) = ({x}² + {y}²) / ({x}{y}) olur."
                    klavye = f"{x}!=0 {y}!=0 {ftad} {x}/{y}+{y}/{x} = ({x}^2+{y}^2)/({x}{y})"
                    karma = f"{x}, {y} ∈ {ftip}, ${x},{y} \\ne 0$ ise $\\frac{{{x}}}{{{y}}} + \\frac{{{y}}}{{{x}}} = \\frac{{{x}^2+{y}^2}}{{{x}{y}}}$."
                    lhs_l = f"{x} / {y} + {y} / {x}"
                    rhs_l = f"({x} ^ 2 + {y} ^ 2) / ({x} * {y})"
                    hyps = f"(hx : {x} ≠ 0) (hy : {y} ≠ 0)"
                    proof = "field_simp"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('rasyonel_ozdeslik', self.sayac)} ({x} {y if sub in (1,4) else ''} : {ftip}) {hyps} : {lhs_l} = {rhs_l} := by\n  {body}"
                kod = re.sub(r"\(\s*(\w+)\s+:", r"(\1 :", kod)
                self.ekle(mod, "cebir", g, kod, st, f"ras_{sub}_{ftip}_{k if sub in (1,3) else 0}")

            elif aile == 8:
                # İkinci dereceden kök-çarpan denkliği: (x - r1)*(x - r2) = 0 ↔ x = r1 ∨ x = r2
                ftip = r.choice(["ℝ", "ℚ"])
                ftad = TIP_ADLARI[ftip][0]
                x = r.choice(deg_tek)
                r1, r2 = r.randint(-7, 7), r.randint(-7, 7)
                if r1 == r2:
                    continue
                b = -(r1 + r2)
                c = r1 * r2
                poly_l = poly2_str(1, b, c, x, lean=True)
                poly_t = poly2_str(1, b, c, x, lean=False)
                sozel = f"Bir {x} {ftad} sayısı için {poly_t} = 0 olması, {x} = {r1} veya {x} = {r2} olmasına denktir."
                klavye = f"{x} {ftad} {poly_t}=0 <=> {x}={r1} veya {x}={r2}"
                karma = f"∀ {x} ∈ {ftip}, ${poly_t} = 0 \\iff {x} = {r1} \\lor {x} = {r2}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                if mod == "ifade":
                    body = "sorry"
                else:
                    body = (
                        f"constructor\n"
                        f"  · intro h\n"
                        f"    have hf : ({x} - {r1}) * ({x} - {r2}) = 0 := by linarith\n"
                        f"    rcases mul_eq_zero.mp hf with h1 | h2\n"
                        f"    · left; linarith\n"
                        f"    · right; linarith\n"
                        f"  · rintro (rfl | rfl) <;> ring"
                    )
                kod = f"theorem {thm_ad('ikinci_derece_kok', self.sayac)} ({x} : {ftip}) : {poly_l} = 0 ↔ {x} = {r1} ∨ {x} = {r2} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"quad_roots_{ftip}_{1 if b>=0 else -1}_{1 if c>=0 else -1}")

            elif aile == 9:
                # Tam kare tamamlama
                x = r.choice(deg_tek)
                h0 = r.choice([-6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6])
                k0 = r.randint(-9, 9)
                poly_l = poly2_str(1, 2 * h0, h0 * h0 + k0, x, lean=True)
                poly_t = poly2_str(1, 2 * h0, h0 * h0 + k0, x, lean=False)
                rhs_l = f"({x}{lean_sabit(h0)}) ^ 2{lean_sabit(k0)}"
                rhs_t = f"({x}{lean_sabit(h0)})²{lean_sabit(k0)}"
                sozel = f"Her {x} {tad} sayısı için {poly_t} ifadesi {rhs_t} biçiminde tam kareye tamamlanır."
                klavye = f"{x} {tad} {poly_t} = {rhs_t} tam kare"
                karma = f"∀ {x} ∈ {tip}, ${poly_t} = {rhs_t}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('tam_kare', self.sayac)} ({x} : {tip}) : {poly_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"tam_kare_{tip}_{1 if h0>0 else -1}_{1 if k0>=0 else -1}")

            elif aile == 10:
                # Brahmagupta-Fibonacci (iki kare çarpımı) / Sophie Germain
                sub = r.choice([1, 2])
                if sub == 1:
                    a, b, c, d = r.choice([("a", "b", "c", "d"), ("x", "y", "u", "v")])
                    sozel = f"Her {a}, {b}, {c}, {d} {tad} sayısı için ({a}² + {b}²)({c}² + {d}²) = ({a}{c} - {b}{d})² + ({a}{d} + {b}{c})² Brahmagupta-Fibonacci özdeşliği geçerlidir."
                    klavye = f"{a} {b} {c} {d} {tad} brahmagupta fibonacci ozdesligi"
                    karma = f"∀ {a},{b},{c},{d} ∈ {tip}, $({a}^2+{b}^2)({c}^2+{d}^2) = ({a}{c}-{b}{d})^2 + ({a}{d}+{b}{c})^2$."
                    lhs_l = f"({a} ^ 2 + {b} ^ 2) * ({c} ^ 2 + {d} ^ 2)"
                    rhs_l = f"({a} * {c} - {b} * {d}) ^ 2 + ({a} * {d} + {b} * {c}) ^ 2"
                    vars_s = f"({a} {b} {c} {d} : {tip})"
                else:
                    a, b = r.choice(deg_cift)
                    sozel = f"Her {a}, {b} {tad} sayısı için {a}⁴ + 4{b}⁴ = ({a}² + 2{b}² + 2{a}{b})({a}² + 2{b}² - 2{a}{b}) Sophie Germain özdeşliği sağlanır."
                    klavye = f"{a} {b} {tad} {a}^4 + 4{b}^4 sophie germain"
                    karma = f"∀ {a},{b} ∈ {tip}, ${a}^4 + 4{b}^4 = ({a}^2+2{b}^2+2{a}{b})({a}^2+2{b}^2-2{a}{b})$."
                    lhs_l = f"{a} ^ 4 + 4 * {b} ^ 4"
                    rhs_l = f"({a} ^ 2 + 2 * {b} ^ 2 + 2 * {a} * {b}) * ({a} ^ 2 + 2 * {b} ^ 2 - 2 * {a} * {b})"
                    vars_s = f"({a} {b} : {tip})"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('klasik_ozdeslik', self.sayac)} {vars_s} : {lhs_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, f"klasik_{sub}_{tip}")

            elif aile == 11:
                # Vieta toplam-çarpım ilişkisi (ifade + ispat)
                x, s1, s2 = r.choice([("x", "r₁", "r₂"), ("t", "u", "v"), ("x", "p", "q")])
                s1_l = s1.replace("₁", "1").replace("₂", "2")
                s2_l = s2.replace("₁", "1").replace("₂", "2")
                sozel = f"Her {x}, {s1_l}, {s2_l} {tad} sayısı için ({x} - {s1_l})({x} - {s2_l}) = {x}² - ({s1_l} + {s2_l}){x} + {s1_l}{s2_l} olur."
                klavye = f"{x} {s1_l} {s2_l} {tad} vieta ({x}-{s1_l})({x}-{s2_l})"
                karma = f"∀ {x}, {s1_l}, {s2_l} ∈ {tip}, $({x}-{s1_l})({x}-{s2_l}) = {x}^2 - ({s1_l}+{s2_l}){x} + {s1_l}{s2_l}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = (
                    f"theorem {thm_ad('vieta_acilim', self.sayac)} ({x} {s1_l} {s2_l} : {tip}) : "
                    f"({x} - {s1_l}) * ({x} - {s2_l}) = {x} ^ 2 - ({s1_l} + {s2_l}) * {x} + {s1_l} * {s2_l} := by\n  {body}"
                )
                self.ekle(mod, "cebir", g, kod, st, f"vieta_{tip}_{x}")

            elif aile == 12:
                # Koşullu küp/kare özdeşliği: a + b = c -> a^2 + b^2 = c^2 - 2ab
                a, b = r.choice(deg_cift)
                s = r.randint(-8, 12)
                p = r.randint(-6, 10)
                val = s * s - 2 * p
                sozel = f"{a} + {b} = {s} ve {a}{b} = {p} koşullarını sağlayan {a}, {b} {tad} sayıları için {a}² + {b}² = {val} olur."
                klavye = f"{a}+{b}={s} ve {a}*{b}={p} ({tad}) ise {a}^2+{b}^2={val}"
                karma = f"{a}, {b} ∈ {tip}, ${a}+{b}={s}$ ve ${a}{b}={p}$ ise ${a}^2+{b}^2={val}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"nlinarith"
                kod = (
                    f"theorem {thm_ad('toplam_carpim_kare', self.sayac)} ({a} {b} : {tip}) "
                    f"(h1 : {a} + {b} = {s}) (h2 : {a} * {b} = {p}) : {a} ^ 2 + {b} ^ 2 = {val} := by\n  {body}"
                )
                self.ekle(mod, "cebir", g, kod, st, f"tc_kare_{tip}_{s}_{p}")

            elif aile == 13:
                # Koşullu küp toplamı: a + b = s, a*b = p -> a^3 + b^3 = s^3 - 3sp
                a, b = r.choice(deg_cift)
                s = r.randint(-5, 7)
                p = r.randint(-5, 7)
                val = s**3 - 3 * s * p
                sozel = f"{a} + {b} = {s} ve {a}{b} = {p} ise {a}, {b} {tad} sayıları için {a}³ + {b}³ = {val} olur."
                klavye = f"{a}+{b}={s}, {a}{b}={p} ({tad}) -> {a}^3+{b}^3={val}"
                karma = f"{a}, {b} ∈ {tip}, ${a}+{b}={s}$ ve ${a}{b}={p}$ ise ${a}^3+{b}^3={val}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                if mod == "ifade":
                    body = "sorry"
                else:
                    body = f"have h : {a} ^ 3 + {b} ^ 3 = ({a} + {b}) ^ 3 - 3 * ({a} * {b}) * ({a} + {b}) := by ring\n  rw [h, h1, h2]\n  ring"
                kod = (
                    f"theorem {thm_ad('toplam_carpim_kup', self.sayac)} ({a} {b} : {tip}) "
                    f"(h1 : {a} + {b} = {s}) (h2 : {a} * {b} = {p}) : {a} ^ 3 + {b} ^ 3 = {val} := by\n  {body}"
                )
                self.ekle(mod, "cebir", g, kod, st, f"tc_kup_{tip}_{s}_{p}")

            else:
                # Karesel fark / toplam ilişkisi: (a+b)^2 - (a-b)^2 = 4ab veya (a+b)^2 + (a-b)^2 = 2(a^2+b^2)
                a, b = r.choice(deg_cift)
                k = r.choice([1, 2, 3, 4])
                if r.random() < 0.5:
                    lhs_l = f"({a} + {k} * {b}) ^ 2 - ({a} - {k} * {b}) ^ 2" if k > 1 else f"({a} + {b}) ^ 2 - ({a} - {b}) ^ 2"
                    rhs_l = f"{4*k} * {a} * {b}"
                    kb = f"{k}{b}" if k > 1 else b
                    sozel = f"Her {a}, {b} {tad} sayısı için ({a} + {kb})² - ({a} - {kb})² = {4*k}{a}{b} olur."
                    klavye = f"{a} {b} {tad} ({a}+{kb})^2 - ({a}-{kb})^2 = {4*k}{a}{b}"
                    karma = f"∀ {a}, {b} ∈ {tip}, $({a}+{kb})^2 - ({a}-{kb})^2 = {4*k}{a}{b}$."
                    tag = f"fark_kare_{tip}_{k}"
                else:
                    lhs_l = f"({a} + {k} * {b}) ^ 2 + ({a} - {k} * {b}) ^ 2" if k > 1 else f"({a} + {b}) ^ 2 + ({a} - {b}) ^ 2"
                    rhs_l = f"2 * {a} ^ 2 + {2*k*k} * {b} ^ 2"
                    kb = f"{k}{b}" if k > 1 else b
                    sozel = f"Her {a}, {b} {tad} sayısı için ({a} + {kb})² + ({a} - {kb})² = 2{a}² + {2*k*k}{b}² paralelkenar özdeşliği geçerlidir."
                    klavye = f"{a} {b} {tad} ({a}+{kb})^2 + ({a}-{kb})^2 = 2{a}^2+{2*k*k}{b}^2"
                    karma = f"∀ {a}, {b} ∈ {tip}, $({a}+{kb})^2 + ({a}-{kb})^2 = 2{a}^2 + {2*k*k}{b}^2$."
                    tag = f"par_kare_{tip}_{k}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('kare_fark_toplam', self.sayac)} ({a} {b} : {tip}) : {lhs_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "cebir", g, kod, st, tag)

    # -------------------------------------------------------------------------
    # K2: EŞİTSİZLİKLER
    # -------------------------------------------------------------------------
    def uret_esitsizlik(self, hedef: int):
        r = self.rng
        deg_cift = [("x", "y"), ("a", "b"), ("u", "v"), ("p", "q"), ("s", "t")]
        deg_uclu = [("a", "b", "c"), ("x", "y", "z"), ("u", "v", "w")]
        deg_tek = ["x", "y", "a", "b", "t", "u"]
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 15:
            deneme += 1
            aile = r.randint(1, 13)
            mod = self._mod_sec(0.50)

            if aile == 1:
                # k*(a^2 + b^2) ≥ 2*k*a*b veya a^2 + m^2*b^2 ≥ 2*m*a*b
                a, b = r.choice(deg_cift)
                m = r.choice([1, 2, 3, 4, 5])
                lhs_l = f"{a} ^ 2 + {m*m} * {b} ^ 2" if m > 1 else f"{a} ^ 2 + {b} ^ 2"
                rhs_l = f"{2*m} * {a} * {b}"
                lhs_t = f"{a}² + {m*m}{b}²" if m > 1 else f"{a}² + {b}²"
                sozel = f"Her {a}, {b} reel sayısı için {lhs_t} ≥ {2*m}{a}{b} eşitsizliği geçerlidir."
                klavye = f"{a} {b} reel {lhs_t} >= {2*m}{a}{b}"
                karma = f"∀ {a}, {b} ∈ ℝ için ${lhs_t} \\ge {2*m}{a}{b}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"nlinarith [sq_nonneg ({a} - {m} * {b})]"
                kod = f"theorem {thm_ad('am_gm_kare', self.sayac)} ({a} {b} : ℝ) : {rhs_l} ≤ {lhs_l} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"amgm_sq_{m}")

            elif aile == 2:
                # Doğrusal kombinasyon pozitifliği: c1*x^2 + c2*y^2 + d > 0 veya ≥ d
                x, y = r.choice(deg_cift)
                c1, c2 = r.choice([1, 2, 3, 4, 5]), r.choice([1, 2, 3, 4, 5])
                d = r.randint(1, 15)
                strict = r.random() < 0.5
                lhs_l = f"{lean_terim_katsayi(c1, f'{x} ^ 2', True)}{lean_terim_katsayi(c2, f'{y} ^ 2', False)} + {d}"
                lhs_t = f"{tr_katsayi(c1, f'{x}²', True)}{tr_katsayi(c2, f'{y}²', False)} + {d}"
                if strict:
                    sozel = f"Her {x}, {y} reel sayısı için {lhs_t} ifadesi sıfırdan kesin büyüktür."
                    klavye = f"{x} {y} reel {lhs_t} > 0"
                    karma = f"∀ {x}, {y} ∈ ℝ, ${lhs_t} > 0$."
                    goal = f"0 < {lhs_l}"
                    proof = "positivity"
                else:
                    sozel = f"Her {x}, {y} reel sayısı için {lhs_t} ≥ {d} eşitsizliği sağlanır."
                    klavye = f"{x} {y} reel {lhs_t} >= {d}"
                    karma = f"∀ {x}, {y} ∈ ℝ, ${lhs_t} \\ge {d}$."
                    goal = f"({d} : ℝ) ≤ {lhs_l}"
                    proof = f"nlinarith [sq_nonneg {x}, sq_nonneg {y}]"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('kare_toplam_pozitif', self.sayac)} ({x} {y} : ℝ) : {goal} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"pos_sq_{strict}_{c1}_{c2}")

            elif aile == 3:
                # Karesel alt sınır: x^2 + 2*h*x + (h^2 + k) ≥ k
                x = r.choice(deg_tek)
                h0 = r.choice([-6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6])
                k0 = r.randint(-8, 12)
                poly_l = poly2_str(1, 2 * h0, h0 * h0 + k0, x, lean=True)
                poly_t = poly2_str(1, 2 * h0, h0 * h0 + k0, x, lean=False)
                sozel = f"Her {x} reel sayısı için {poly_t} ≥ {k0} eşitsizliği doğrudur."
                klavye = f"{x} reel {poly_t} >= {k0}"
                karma = f"∀ {x} ∈ ℝ, ${poly_t} \\ge {k0}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"nlinarith [sq_nonneg ({x}{lean_sabit(h0)})]"
                kod = f"theorem {thm_ad('karesel_alt_sinir', self.sayac)} ({x} : ℝ) : ({k0} : ℝ) ≤ {poly_l} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"quad_lb_{1 if h0>0 else -1}_{1 if k0>=0 else -1}")

            elif aile == 4:
                # 3 değişkenli kare eşitsizlikleri
                a, b, c = r.choice(deg_uclu)
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    sozel = f"Her {a}, {b}, {c} reel sayısı için {a}² + {b}² + {c}² ≥ {a}{b} + {b}{c} + {c}{a} eşitsizliği geçerlidir."
                    klavye = f"{a} {b} {c} reel {a}^2+{b}^2+{c}^2 >= {a}{b}+{b}{c}+{c}{a}"
                    karma = f"∀ {a}, {b}, {c} ∈ ℝ, ${a}^2+{b}^2+{c}^2 \\ge {a}{b}+{b}{c}+{c}{a}$."
                    goal = f"{a} * {b} + {b} * {c} + {c} * {a} ≤ {a} ^ 2 + {b} ^ 2 + {c} ^ 2"
                    proof = f"nlinarith [sq_nonneg ({a} - {b}), sq_nonneg ({b} - {c}), sq_nonneg ({c} - {a})]"
                elif sub == 2:
                    sozel = f"Her {a}, {b}, {c} reel sayısı için ({a} + {b} + {c})² ≤ 3({a}² + {b}² + {c}²) olur."
                    klavye = f"{a} {b} {c} reel ({a}+{b}+{c})^2 <= 3*({a}^2+{b}^2+{c}^2)"
                    karma = f"∀ {a}, {b}, {c} ∈ ℝ, $({a}+{b}+{c})^2 \\le 3({a}^2+{b}^2+{c}^2)$."
                    goal = f"({a} + {b} + {c}) ^ 2 ≤ 3 * ({a} ^ 2 + {b} ^ 2 + {c} ^ 2)"
                    proof = f"nlinarith [sq_nonneg ({a} - {b}), sq_nonneg ({b} - {c}), sq_nonneg ({c} - {a})]"
                else:
                    sozel = f"Her {a}, {b}, {c} reel sayısı için 3({a}{b} + {b}{c} + {c}{a}) ≤ ({a} + {b} + {c})² eşitsizliği sağlanır."
                    klavye = f"{a} {b} {c} reel 3*({a}{b}+{b}{c}+{c}{a}) <= ({a}+{b}+{c})^2"
                    karma = f"∀ {a}, {b}, {c} ∈ ℝ, $3({a}{b}+{b}{c}+{c}{a}) \\le ({a}+{b}+{c})^2$."
                    goal = f"3 * ({a} * {b} + {b} * {c} + {c} * {a}) ≤ ({a} + {b} + {c}) ^ 2"
                    proof = f"nlinarith [sq_nonneg ({a} - {b}), sq_nonneg ({b} - {c}), sq_nonneg ({c} - {a})]"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('uclu_esitsizlik', self.sayac)} ({a} {b} {c} : ℝ) : {goal} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"uclu_ineq_{sub}")

            elif aile == 5:
                # Cauchy-Schwarz 2D
                a, b, c, d = r.choice([("a", "b", "c", "d"), ("x", "y", "u", "v"), ("p", "q", "r", "s")])
                sozel = f"Her {a}, {b}, {c}, {d} reel sayısı için ({a}{c} + {b}{d})² ≤ ({a}² + {b}²)({c}² + {d}²) Cauchy-Schwarz eşitsizliği sağlanır."
                klavye = f"{a} {b} {c} {d} reel cauchy schwarz ({a}{c}+{b}{d})^2 <= ({a}^2+{b}^2)({c}^2+{d}^2)"
                karma = f"∀ {a},{b},{c},{d} ∈ ℝ, $({a}{c}+{b}{d})^2 \\le ({a}^2+{b}^2)({c}^2+{d}^2)$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"nlinarith [sq_nonneg ({a} * {d} - {b} * {c})]"
                kod = (
                    f"theorem {thm_ad('cauchy_schwarz_2d', self.sayac)} ({a} {b} {c} {d} : ℝ) : "
                    f"({a} * {c} + {b} * {d}) ^ 2 ≤ ({a} ^ 2 + {b} ^ 2) * ({c} ^ 2 + {d} ^ 2) := by\n  {body}"
                )
                self.ekle(mod, "esitsizlik", g, kod, st, f"cs2d_{a}_{c}")

            elif aile == 6:
                # Doğrusal ağırlıklı eşitsizlik toplama: a ≤ b, c ≤ d -> p*a + q*c ≤ p*b + q*d
                a, b, c, d = r.choice([("a", "b", "c", "d"), ("x", "y", "u", "v")])
                p, q = r.randint(1, 6), r.randint(1, 6)
                lhs_l = f"{lean_terim_katsayi(p, a, True)}{lean_terim_katsayi(q, c, False)}"
                rhs_l = f"{lean_terim_katsayi(p, b, True)}{lean_terim_katsayi(q, d, False)}"
                lhs_t = f"{tr_katsayi(p, a, True)}{tr_katsayi(q, c, False)}"
                rhs_t = f"{tr_katsayi(p, b, True)}{tr_katsayi(q, d, False)}"
                sozel = f"{a} ≤ {b} ve {c} ≤ {d} olan reel sayılar için {lhs_t} ≤ {rhs_t} olur."
                klavye = f"{a}<={b} ve {c}<={d} reel => {lhs_t} <= {rhs_t}"
                karma = f"{a},{b},{c},{d} ∈ ℝ, ${a} \\le {b}$ ve ${c} \\le {d}$ ise ${lhs_t} \\le {rhs_t}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "linarith"
                kod = (
                    f"theorem {thm_ad('dogrusal_esitsizlik', self.sayac)} ({a} {b} {c} {d} : ℝ) "
                    f"(h1 : {a} ≤ {b}) (h2 : {c} ≤ {d}) : {lhs_l} ≤ {rhs_l} := by\n  {body}"
                )
                self.ekle(mod, "esitsizlik", g, kod, st, f"lin_comb_{p}_{q}")

            elif aile == 7:
                # Pozitif sayı + tersi: 0 < x -> 2*k ≤ x + k^2 / x
                x = r.choice(deg_tek)
                k = r.choice([1, 2, 3, 4, 5])
                k2 = k * k
                sozel = f"Pozitif her {x} reel sayısı için {x} + {k2}/{x} ≥ {2*k} eşitsizliği geçerlidir."
                klavye = f"{x}>0 reel {x} + {k2}/{x} >= {2*k}"
                karma = f"∀ {x} ∈ ℝ, ${x} > 0 \\implies {x} + \\frac{{{k2}}}{{{x}}} \\ge {2*k}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                if mod == "ifade":
                    body = "sorry"
                else:
                    body = f"have hne : {x} ≠ 0 := ne_of_gt hx\n  rw [← sub_nonneg]\n  have heq : {x} + ({k2} : ℝ) / {x} - {2*k} = ({x} - {k}) ^ 2 / {x} := by field_simp; ring\n  rw [heq]\n  positivity"
                kod = f"theorem {thm_ad('am_gm_ters', self.sayac)} ({x} : ℝ) (hx : 0 < {x}) : ({2*k} : ℝ) ≤ {x} + ({k2} : ℝ) / {x} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"amgm_inv_{k}")

            elif aile == 8:
                # Mutlak değer eşitsizlikleri
                a, b, c = r.choice(deg_uclu)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"Her {a}, {b} reel sayısı için |{a} + {b}| ≤ |{a}| + |{b}| üçgen eşitsizliği sağlanır."
                    klavye = f"{a} {b} reel |{a}+{b}| <= |{a}|+|{b}| ucgen esitsizligi"
                    karma = f"∀ {a}, {b} ∈ ℝ, $|{a}+{b}| \\le |{a}| + |{b}|$."
                    kod_govde = f"({a} {b} : ℝ) : |{a} + {b}| ≤ |{a}| + |{b}|"
                    proof = f"exact abs_add_le {a} {b}"
                elif sub == 2:
                    sozel = f"Her {a}, {b}, {c} reel sayısı için |{a} - {c}| ≤ |{a} - {b}| + |{b} - {c}| eşitsizliği geçerlidir."
                    klavye = f"{a} {b} {c} reel |{a}-{c}| <= |{a}-{b}|+|{b}-{c}|"
                    karma = f"∀ {a}, {b}, {c} ∈ ℝ, $|{a}-{c}| \\le |{a}-{b}| + |{b}-{c}|$."
                    kod_govde = f"({a} {b} {c} : ℝ) : |{a} - {c}| ≤ |{a} - {b}| + |{b} - {c}|"
                    proof = f"exact abs_sub_le {a} {b} {c}"
                elif sub == 3:
                    sozel = f"Her {a}, {b} reel sayısı için |{a} · {b}| = |{a}| · |{b}| eşitliği doğrudur."
                    klavye = f"{a} {b} reel |{a}*{b}| = |{a}|*|{b}|"
                    karma = f"∀ {a}, {b} ∈ ℝ, $|{a}{b}| = |{a}||b|$.".replace("|b|", f"|{b}|")
                    kod_govde = f"({a} {b} : ℝ) : |{a} * {b}| = |{a}| * |{b}|"
                    proof = f"exact abs_mul {a} {b}"
                else:
                    sozel = f"Her {a} reel sayısı için |{a}| ≥ 0 ve |-{a}| = |{a}| sağlanır."
                    klavye = f"{a} reel |{a}|>=0 ve |-{a}|=|{a}|"
                    karma = f"∀ {a} ∈ ℝ, $|{a}| \\ge 0 \\land |-{a}| = |{a}|$."
                    kod_govde = f"({a} : ℝ) : 0 ≤ |{a}| ∧ |-{a}| = |{a}|"
                    proof = f"exact ⟨abs_nonneg {a}, abs_neg {a}⟩"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('mutlak_deger', self.sayac)} {kod_govde} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"abs_{sub}_{a}")

            elif aile == 9:
                # Pozitif çarpım ve kare sıralaması: 0 ≤ a ≤ b -> a^2 ≤ b^2 (veya a^3 ≤ b^3)
                a, b = r.choice(deg_cift)
                p = r.choice([2, 3, 4])
                sozel = f"0 ≤ {a} ve {a} ≤ {b} koşulunu sağlayan {a}, {b} reel sayıları için {a}^{p} ≤ {b}^{p} olur."
                klavye = f"0<={a}<={b} reel => {a}^{p} <= {b}^{p}"
                karma = f"{a}, {b} ∈ ℝ, $0 \\le {a} \\le {b}$ ise ${a}^{p} \\le {b}^{p}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "gcongr"
                kod = f"theorem {thm_ad('kuvvet_monoton', self.sayac)} ({a} {b} : ℝ) (ha : 0 ≤ {a}) (hab : {a} ≤ {b}) : {a} ^ {p} ≤ {b} ^ {p} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"pow_mono_{p}")

            elif aile == 10:
                # Çarpım pozitifliği / negatifliği: a < b, 0 < c -> a*c < b*c
                a, b, c = r.choice(deg_uclu)
                neg = r.random() < 0.45
                if not neg:
                    sozel = f"{a} < {b} ve {c} > 0 olan reel sayılar için {a}{c} < {b}{c} eşitsizliği sağlanır."
                    klavye = f"{a}<{b} ve {c}>0 reel => {a}{c}<{b}{c}"
                    karma = f"{a},{b},{c} ∈ ℝ, ${a} < {b}$ ve ${c} > 0$ ise ${a}{c} < {b}{c}$."
                    hyps = f"(hab : {a} < {b}) (hc : 0 < {c})"
                    goal = f"{a} * {c} < {b} * {c}"
                else:
                    sozel = f"{a} < {b} ve {c} < 0 olan reel sayılar için {b}{c} < {a}{c} eşitsizliği geçerlidir."
                    klavye = f"{a}<{b} ve {c}<0 reel => {b}{c}<{a}{c}"
                    karma = f"{a},{b},{c} ∈ ℝ, ${a} < {b}$ ve ${c} < 0$ ise ${b}{c} < {a}{c}$."
                    hyps = f"(hab : {a} < {b}) (hc : {c} < 0)"
                    goal = f"{b} * {c} < {a} * {c}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "nlinarith"
                kod = f"theorem {thm_ad('carpim_sirali', self.sayac)} ({a} {b} {c} : ℝ) {hyps} : {goal} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"mul_ord_{neg}")

            elif aile == 11:
                # 4ab ≤ (a+b)^2 ve 2(a^2+b^2) ≥ (a+b)^2
                a, b = r.choice(deg_cift)
                sub = r.choice([1, 2])
                if sub == 1:
                    sozel = f"Her {a}, {b} reel sayısı için 4{a}{b} ≤ ({a} + {b})² eşitsizliği doğrudur."
                    klavye = f"{a} {b} reel 4{a}{b} <= ({a}+{b})^2"
                    karma = f"∀ {a}, {b} ∈ ℝ, $4{a}{b} \\le ({a}+{b})^2$."
                    goal = f"4 * {a} * {b} ≤ ({a} + {b}) ^ 2"
                else:
                    sozel = f"Her {a}, {b} reel sayısı için ({a} + {b})² ≤ 2({a}² + {b}²) eşitsizliği sağlanır."
                    klavye = f"{a} {b} reel ({a}+{b})^2 <= 2({a}^2+{b}^2)"
                    karma = f"∀ {a}, {b} ∈ ℝ, $({a}+{b})^2 \\le 2({a}^2+{b}^2)$."
                    goal = f"({a} + {b}) ^ 2 ≤ 2 * ({a} ^ 2 + {b} ^ 2)"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"nlinarith [sq_nonneg ({a} - {b})]"
                kod = f"theorem {thm_ad('kare_ortalama', self.sayac)} ({a} {b} : ℝ) : {goal} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"qm_am_{sub}_{a}")

            elif aile == 12:
                # Nesbitt / Bernoulli / klasik ileri eşitsizlikler (ifade modunda zengin çeşit)
                mod = "ifade"
                a, b, c = r.choice(deg_uclu)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"Pozitif {a}, {b}, {c} reel sayıları için {a}/({b}+{c}) + {b}/({c}+{a}) + {c}/({a}+{b}) ≥ 3/2 Nesbitt eşitsizliği geçerlidir."
                    klavye = f"{a} {b} {c} > 0 nesbitt esitsizligi"
                    karma = f"{a},{b},{c} > 0 için $\\frac{{{a}}}{{{b}+{c}}} + \\frac{{{b}}}{{{c}+{a}}} + \\frac{{{c}}}{{{a}+{b}}} \\ge \\frac{{3}}{{2}}$."
                    kod = f"theorem {thm_ad('nesbitt', self.sayac)} ({a} {b} {c} : ℝ) (ha : 0 < {a}) (hb : 0 < {b}) (hc : 0 < {c}) :\n    (3 : ℝ) / 2 ≤ {a} / ({b} + {c}) + {b} / ({c} + {a}) + {c} / ({a} + {b}) := by\n  sorry"
                elif sub == 2:
                    n_var = r.choice(["n", "k", "m"])
                    sozel = f"{a} ≥ -1 reel sayısı ve her {n_var} doğal sayısı için 1 + {n_var}{a} ≤ (1 + {a})^{n_var} Bernoulli eşitsizliği sağlanır."
                    klavye = f"{a}>=-1 reel {n_var} dogal bernoulli esitsizligi"
                    karma = f"{a} ≥ -1, {n_var} ∈ ℕ için $1 + {n_var}{a} \\le (1 + {a})^{n_var}$."
                    kod = f"theorem {thm_ad('bernoulli', self.sayac)} ({a} : ℝ) ({n_var} : ℕ) (ha : -1 ≤ {a}) :\n    1 + ({n_var} : ℝ) * {a} ≤ (1 + {a}) ^ {n_var} := by\n  sorry"
                elif sub == 3:
                    sozel = f"Pozitif {a}, {b}, {c} reel sayıları için ({a} + {b} + {c})(1/{a} + 1/{b} + 1/{c}) ≥ 9 eşitsizliği geçerlidir."
                    klavye = f"{a} {b} {c} > 0 ({a}+{b}+{c})*(1/{a}+1/{b}+1/{c}) >= 9"
                    karma = f"{a},{b},{c} > 0 için $({a}+{b}+{c})(\\frac{{1}}{{{a}}}+\\frac{{1}}{{{b}}}+\\frac{{1}}{{{c}}}) \\ge 9$."
                    kod = f"theorem {thm_ad('am_hm_uclu', self.sayac)} ({a} {b} {c} : ℝ) (ha : 0 < {a}) (hb : 0 < {b}) (hc : 0 < {c}) :\n    (9 : ℝ) ≤ ({a} + {b} + {c}) * (1 / {a} + 1 / {b} + 1 / {c}) := by\n  sorry"
                else:
                    sozel = f"Pozitif {a}, {b}, {c} reel sayıları için {a}³ + {b}³ + {c}³ ≥ 3{a}{b}{c} üçlü AM-GM eşitsizliği doğrudur."
                    klavye = f"{a} {b} {c} > 0 {a}^3+{b}^3+{c}^3 >= 3{a}{b}{c}"
                    karma = f"{a},{b},{c} > 0 için ${a}^3+{b}^3+{c}^3 \\ge 3{a}{b}{c}$."
                    kod = f"theorem {thm_ad('am_gm_uclu', self.sayac)} ({a} {b} {c} : ℝ) (ha : 0 < {a}) (hb : 0 < {b}) (hc : 0 < {c}) :\n    3 * {a} * {b} * {c} ≤ {a} ^ 3 + {b} ^ 3 + {c} ^ 3 := by\n  sorry"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                self.ekle(mod, "esitsizlik", g, kod, st, f"klasik_ineq_{sub}_{a}")

            else:
                # 2 değişkenli pozitif çarpım eşitsizliği: 0 < a, 0 < b -> 4 / (a + b) ≤ 1/a + 1/b
                a, b = r.choice(deg_cift)
                sozel = f"Pozitif {a} ve {b} reel sayıları için 4 / ({a} + {b}) ≤ 1/{a} + 1/{b} harmonik-aritmetik eşitsizliği geçerlidir."
                klavye = f"{a}>0 {b}>0 reel 4/({a}+{b}) <= 1/{a}+1/{b}"
                karma = f"{a}, {b} > 0 için $\\frac{{4}}{{{a}+{b}}} \\le \\frac{{1}}{{{a}}} + \\frac{{1}}{{{b}}}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                if mod == "ifade":
                    body = "sorry"
                else:
                    body = (
                        f"have hab : 0 < {a} + {b} := by linarith\n"
                        f"  rw [← sub_nonneg]\n"
                        f"  have heq : 1 / {a} + 1 / {b} - 4 / ({a} + {b}) = ({a} - {b}) ^ 2 / ({a} * {b} * ({a} + {b})) := by\n"
                        f"    field_simp\n"
                        f"    ring\n"
                        f"  rw [heq]\n"
                        f"  positivity"
                    )
                kod = f"theorem {thm_ad('am_hm_iki', self.sayac)} ({a} {b} : ℝ) (ha : 0 < {a}) (hb : 0 < {b}) : 4 / ({a} + {b}) ≤ 1 / {a} + 1 / {b} := by\n  {body}"
                self.ekle(mod, "esitsizlik", g, kod, st, f"amhm2_{a}_{b}")

    # -------------------------------------------------------------------------
    # K3: SAYILAR TEORİSİ
    # -------------------------------------------------------------------------
    def uret_sayi_teorisi(self, hedef: int):
        r = self.rng
        deg_cift = [("a", "b"), ("m", "n"), ("x", "y"), ("p", "q")]
        deg_uclu = [("a", "b", "c"), ("d", "a", "b"), ("k", "m", "n")]
        deg_tek = ["n", "m", "k", "a", "x"]
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 15:
            deneme += 1
            aile = r.randint(1, 11)
            mod = self._mod_sec(0.50)

            if aile == 1:
                # Çift / Tek temel teoremler (ℤ üzerinde güvenli)
                tip = r.choice(["ℤ", "ℕ"])
                tad = TIP_ADLARI[tip][0]
                n, m = r.choice(deg_cift)
                sub = r.choice([1, 2, 3, 4, 5])
                if sub == 1:
                    sozel = f"Çift bir {n} {tad} sayısının karesi de çifttir."
                    klavye = f"{n} {tad} ciftse {n}^2 cifttir"
                    karma = f"{n} ∈ {tip}, $\\text{{Even}}({n}) \\implies \\text{{Even}}({n}^2)$."
                    sig = f"({n} : {tip}) (h : Even {n}) : Even ({n} ^ 2)"
                    proof = "rcases h with ⟨k, rfl⟩\n  exact ⟨2 * k ^ 2, by ring⟩"
                elif sub == 2:
                    sozel = f"Tek bir {n} {tad} sayısının karesi de tektir."
                    klavye = f"{n} {tad} tekse {n}^2 tektir"
                    karma = f"{n} ∈ {tip}, $\\text{{Odd}}({n}) \\implies \\text{{Odd}}({n}^2)$."
                    sig = f"({n} : {tip}) (h : Odd {n}) : Odd ({n} ^ 2)"
                    proof = "rcases h with ⟨k, rfl⟩\n  exact ⟨2 * k ^ 2 + 2 * k, by ring⟩"
                elif sub == 3:
                    sozel = f"İki çift {n} ve {m} {tad} sayısının toplamı çifttir."
                    klavye = f"{n} {m} {tad} cift => {n}+{m} cift"
                    karma = f"{n}, {m} ∈ {tip}, çift iki sayının toplamı çifttir."
                    sig = f"({n} {m} : {tip}) (hn : Even {n}) (hm : Even {m}) : Even ({n} + {m})"
                    proof = "rcases hn with ⟨a, rfl⟩\n  rcases hm with ⟨b, rfl⟩\n  exact ⟨a + b, by ring⟩"
                elif sub == 4:
                    sozel = f"İki tek {n} ve {m} {tad} sayısının toplamı çifttir."
                    klavye = f"{n} {m} {tad} tek => {n}+{m} cift"
                    karma = f"{n}, {m} ∈ {tip}, tek + tek = çift."
                    sig = f"({n} {m} : {tip}) (hn : Odd {n}) (hm : Odd {m}) : Even ({n} + {m})"
                    proof = "rcases hn with ⟨a, rfl⟩\n  rcases hm with ⟨b, rfl⟩\n  exact ⟨a + b + 1, by ring⟩"
                else:
                    sozel = f"Biri çift biri tek olan {n} ve {m} {tad} sayılarının toplamı tektir."
                    klavye = f"{n} cift {m} tek ({tad}) => {n}+{m} tek"
                    karma = f"{n}, {m} ∈ {tip}, $\\text{{Even}}({n}) \\land \\text{{Odd}}({m}) \\implies \\text{{Odd}}({n}+{m})$."
                    sig = f"({n} {m} : {tip}) (hn : Even {n}) (hm : Odd {m}) : Odd ({n} + {m})"
                    proof = "rcases hn with ⟨a, rfl⟩\n  rcases hm with ⟨b, rfl⟩\n  exact ⟨a + b, by ring⟩"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('cift_tek', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"parity_{sub}_{tip}")

            elif aile == 2:
                # Bölünebilme lineer kombinasyonu: d ∣ a, d ∣ b -> d ∣ p*a + q*b
                tip = r.choice(["ℤ", "ℕ"])
                tad = TIP_ADLARI[tip][0]
                d, a, b = r.choice(deg_uclu)
                p = r.randint(1, 7)
                q = r.randint(1, 7) if tip == "ℕ" else r.choice([-5, -3, -2, -1, 1, 2, 3, 5])
                comb_l = f"{lean_terim_katsayi(p, a, True)}{lean_terim_katsayi(q, b, False)}"
                comb_t = f"{tr_katsayi(p, a, True)}{tr_katsayi(q, b, False)}"
                sozel = f"{d} {tad} sayısı hem {a} hem {b} sayısını bölüyorsa {comb_t} ifadesini de böler."
                klavye = f"{d}|{a} ve {d}|{b} ({tad}) => {d} | {comb_t}"
                karma = f"{d}, {a}, {b} ∈ {tip}, ${d} \\mid {a}$ ve ${d} \\mid {b}$ ise ${d} \\mid ({comb_t})$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                if mod == "ifade":
                    body = "sorry"
                else:
                    body = f"rcases ha with ⟨k, rfl⟩\n  rcases hb with ⟨l, rfl⟩\n  exact ⟨{p} * k + ({q}) * l, by ring⟩" if q < 0 else f"rcases ha with ⟨k, rfl⟩\n  rcases hb with ⟨l, rfl⟩\n  exact ⟨{p} * k + {q} * l, by ring⟩"
                kod = f"theorem {thm_ad('bolunme_komb', self.sayac)} ({d} {a} {b} : {tip}) (ha : {d} ∣ {a}) (hb : {d} ∣ {b}) : {d} ∣ {comb_l} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"dvd_comb_{tip}_{p}_{q}")

            elif aile == 3:
                # Modüler aritmetik: n % m = r0 -> (c*n + d) % m = (c*r0 + d) % m
                n = r.choice(deg_tek)
                m = r.choice([3, 4, 5, 6, 7, 8, 9, 10, 12])
                r0 = r.randint(0, m - 1)
                c = r.randint(1, 5)
                d = r.randint(0, 11)
                res = (c * r0 + d) % m
                expr_l = f"{c} * {n} + {d}" if c > 1 else f"{n} + {d}"
                expr_t = f"{c}{n} + {d}" if c > 1 else f"{n} + {d}"
                sozel = f"Bir {n} doğal sayısının {ek_e(str(m))} bölümünden kalan {r0} ise {expr_t} sayısının {ek_e(str(m))} bölümünden kalan {res} olur."
                klavye = f"{n} dogal {n} % {m} = {r0} => ({expr_t}) % {m} = {res}"
                karma = f"{n} ∈ ℕ, ${n} \\equiv {r0} \\pmod{{{m}}}$ ise ${expr_t} \\equiv {res} \\pmod{{{m}}}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "omega"
                kod = f"theorem {thm_ad('mod_aritmetik', self.sayac)} ({n} : ℕ) (h : {n} % {m} = {r0}) : ({expr_l}) % {m} = {res} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"mod_{m}_{r0}_{c}_{d}")

            elif aile == 4:
                # Ardışık tam/doğal sayı bölünebilmesi: 2 ∣ n*(n+1), 6 ∣ n*(n+1)*(n+2) vb.
                n = r.choice(deg_tek)
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    sozel = f"Her {n} doğal sayısı için {n}({n} + 1) çarpımı 2 ile tam bölünür."
                    klavye = f"{n} dogal 2 | {n}*({n}+1)"
                    karma = f"∀ {n} ∈ ℕ, $2 \\mid {n}({n}+1)$."
                    goal = f"2 ∣ {n} * ({n} + 1)"
                    proof = f"rcases Nat.even_or_odd {n} with ⟨k, rfl⟩ | ⟨k, rfl⟩\n  · exact ⟨k * (k + k + 1), by ring⟩\n  · exact ⟨(2 * k + 1) * (k + 1), by ring⟩"
                elif sub == 2:
                    k = r.choice([2, 3, 4, 5, 6, 7])
                    sozel = f"Her {n} tam sayısı için {k}{n} + {2*k} sayısı {k} ile tam bölünür."
                    klavye = f"{n} tam {k} | {k}{n}+{2*k}"
                    karma = f"∀ {n} ∈ ℤ, ${k} \\mid ({k}{n} + {2*k})$."
                    goal = f"({k} : ℤ) ∣ {k} * {n} + {2*k}"
                    proof = f"exact ⟨{n} + 2, by ring⟩"
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else proof
                    kod = f"theorem {thm_ad('bolunme_kat', self.sayac)} ({n} : ℤ) : {goal} := by\n  {body}"
                    self.ekle(mod, "sayi_teorisi", g, kod, st, f"dvd_kat_{k}")
                    continue
                else:
                    sozel = f"Her {n} doğal sayısı için 2, {n}² + {n} sayısını böler."
                    klavye = f"{n} dogal 2 | {n}^2 + {n}"
                    karma = f"∀ {n} ∈ ℕ, $2 \\mid ({n}^2 + {n})$."
                    goal = f"2 ∣ {n} ^ 2 + {n}"
                    proof = f"rcases Nat.even_or_odd {n} with ⟨k, rfl⟩ | ⟨k, rfl⟩\n  · exact ⟨2 * k ^ 2 + k, by ring⟩\n  · exact ⟨2 * k ^ 2 + 3 * k + 1, by ring⟩"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('ardisik_bolunme', self.sayac)} ({n} : ℕ) : {goal} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"ardisik_{sub}_{n}")

            elif aile == 5:
                # Somut asal, EBOB ve aralarında asallık (norm_num ile 100% sağlam)
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    p = r.choice(ASALLAR)
                    sozel = f"{p} sayısı bir asal sayıdır."
                    klavye = f"{p} asaldir"
                    karma = f"${p}$ asal sayıdır (`Nat.Prime`)."
                    goal = f"Nat.Prime {p}"
                elif sub == 2:
                    a, b = r.randint(6, 90), r.randint(6, 90)
                    gv = math.gcd(a, b)
                    sozel = f"{a} ile {b} sayılarının en büyük ortak böleni {gv} sayısına eşittir."
                    klavye = f"ebob({a}, {b}) = {gv}"
                    karma = f"$\\gcd({a}, {b}) = {gv}$."
                    goal = f"Nat.gcd {a} {b} = {gv}"
                else:
                    a, b = r.randint(3, 55), r.randint(3, 55)
                    if math.gcd(a, b) != 1:
                        continue
                    sozel = f"{a} ile {b} doğal sayıları aralarında asaldır."
                    klavye = f"{a} ve {b} aralarinda asal"
                    karma = f"$\\gcd({a}, {b}) = 1$ (aralarında asal)."
                    goal = f"Nat.Coprime {a} {b}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "norm_num"
                kod = f"theorem {thm_ad('somut_sayilar', self.sayac)} : {goal} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"somut_nt_{sub}_{goal}")

            elif aile == 6:
                # Bölünebilme geçişkenliği: a ∣ b ∧ b ∣ c → a ∣ c
                tip = r.choice(["ℕ", "ℤ"])
                tad = TIP_ADLARI[tip][0]
                a, b, c = r.choice(deg_uclu)
                sozel = f"{a}, {b}, {c} {tad} sayıları için {a} sayısı {b}'yi ve {b} sayısı {c}'yi bölüyorsa {a} sayısı {c}'yi böler."
                klavye = f"{a}|{b} ve {b}|{c} ({tad}) => {a}|{c}"
                karma = f"{a}, {b}, {c} ∈ {tip}, ${a} \\mid {b} \\land {b} \\mid {c} \\implies {a} \\mid {c}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "exact dvd_trans hab hbc"
                kod = f"theorem {thm_ad('bolunme_gecisken', self.sayac)} ({a} {b} {c} : {tip}) (hab : {a} ∣ {b}) (hbc : {b} ∣ {c}) : {a} ∣ {c} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"dvd_trans_{tip}_{a}")

            elif aile == 7:
                # Öklid / Fermat / Asal bölme klasik teoremler (`ifade` ağırlıklı + kolay ispatlar)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    p, a, b = r.choice([("p", "a", "b"), ("q", "m", "n")])
                    sozel = f"Bir {p} asal sayısı {a}·{b} çarpımını bölüyorsa {p} sayısı {a}'yı veya {b}'yi böler."
                    klavye = f"{p} asal ve {p}|{a}*{b} => {p}|{a} veya {p}|{b}"
                    karma = f"{p} asal, ${p} \\mid {a}{b} \\implies {p} \\mid {a} \\lor {p} \\mid {b}$."
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else "exact hp.dvd_mul.mp h"
                    kod = f"theorem {thm_ad('asal_carpim_boler', self.sayac)} ({p} {a} {b} : ℕ) (hp : Nat.Prime {p}) (h : {p} ∣ {a} * {b}) : {p} ∣ {a} ∨ {p} ∣ {b} := by\n  {body}"
                    self.ekle(mod, "sayi_teorisi", g, kod, st, f"prime_dvd_mul_{p}")
                elif sub == 2:
                    n = r.choice(deg_tek)
                    mod_k = "ifade"
                    sozel = f"Her {n} doğal sayısından büyük bir asal sayı vardır (sonsuz asal teoremi)."
                    klavye = f"her {n} dogal sayisindan buyuk asal vardir"
                    karma = f"∀ {n} ∈ ℕ, ∃ p > {n}, `Nat.Prime p`."
                    g, st = format_girdi(r, mod_k, sozel, klavye, karma)
                    kod = f"theorem {thm_ad('sonsuz_asal', self.sayac)} ({n} : ℕ) : ∃ p, {n} < p ∧ Nat.Prime p := by\n  sorry"
                    self.ekle(mod_k, "sayi_teorisi", g, kod, st, f"inf_primes_{n}")
                elif sub == 3:
                    p, a = r.choice([("p", "a"), ("q", "b"), ("p", "x")])
                    mod_k = "ifade"
                    sozel = f"{p} bir asal sayı ve {a} doğal sayısı {p} ile bölünmüyorsa {a}^({p}-1) sayısının {p} ile bölümünden kalan 1'dir (Fermat'nın Küçük Teoremi)."
                    klavye = f"{p} asal, {p} bolmez {a} => {a}^({p}-1) % {p} = 1 fermat"
                    karma = f"{p} asal, $\\neg({p} \\mid {a})$ ise ${a}^{{{p}-1}} \\equiv 1 \\pmod{{{p}}}$."
                    g, st = format_girdi(r, mod_k, sozel, klavye, karma)
                    kod = f"theorem {thm_ad('fermat_kucuk', self.sayac)} ({p} {a} : ℕ) (hp : Nat.Prime {p}) (h : ¬({p} ∣ {a})) : {a} ^ ({p} - 1) % {p} = 1 := by\n  sorry"
                    self.ekle(mod_k, "sayi_teorisi", g, kod, st, f"fermat_{p}_{a}")
                else:
                    n = r.choice(deg_tek)
                    sozel = f"Her {n} asal sayısı 2'den büyük veya 2'ye eşittir."
                    klavye = f"{n} asalsa {n} >= 2"
                    karma = f"`Nat.Prime {n}` ise ${n} \\ge 2$."
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else "exact hp.two_le"
                    kod = f"theorem {thm_ad('asal_en_az_iki', self.sayac)} ({n} : ℕ) (hp : Nat.Prime {n}) : 2 ≤ {n} := by\n  {body}"
                    self.ekle(mod, "sayi_teorisi", g, kod, st, f"prime_two_le_{n}")

            elif aile == 8:
                # 6'ya bölünme 2 ve 3'e bölünmeyi gerektirir / c*d bölünme
                n = r.choice(deg_tek)
                a, b = r.choice([(2, 3), (2, 5), (3, 5), (2, 7), (3, 4), (4, 5), (3, 7)])
                ab = a * b
                sozel = f"Bir {n} doğal sayısı {ab} ile bölünüyorsa hem {a} hem de {b} ile tam bölünür."
                klavye = f"{n} dogal {ab}|{n} => {a}|{n} ve {b}|{n}"
                karma = f"{n} ∈ ℕ, ${ab} \\mid {n} \\implies {a} \\mid {n} \\land {b} \\mid {n}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"rcases h with ⟨k, rfl⟩\n  exact ⟨⟨{b} * k, by ring⟩, ⟨{a} * k, by ring⟩⟩"
                kod = f"theorem {thm_ad('carpan_bolunme', self.sayac)} ({n} : ℕ) (h : {ab} ∣ {n}) : {a} ∣ {n} ∧ {b} ∣ {n} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"dvd_split_{a}_{b}")

            elif aile == 9:
                # omega doğal sayı eşitsizlik / bölme ilişkileri
                a, b = r.choice(deg_cift)
                k = r.randint(2, 9)
                m = r.randint(1, 10)
                sozel = f"{a} ≥ {m} olan doğal sayılar için {k}{a} ≥ {k*m} eşitsizliği sağlanır."
                klavye = f"{a} dogal {a}>={m} => {k}{a}>={k*m}"
                karma = f"{a} ∈ ℕ, ${a} \\ge {m} \\implies {k}{a} \\ge {k*m}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "omega"
                kod = f"theorem {thm_ad('dogal_kat_esitsizlik', self.sayac)} ({a} : ℕ) (h : {m} ≤ {a}) : {k*m} ≤ {k} * {a} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"nat_omega_{k}_{m}")

            elif aile == 10:
                # Nat.gcd özellikleri
                a, b = r.choice(deg_cift)
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    sozel = f"Her {a}, {b} doğal sayısı için EBOB({a}, {b}) = EBOB({b}, {a}) değişme özelliği sağlanır."
                    klavye = f"{a} {b} dogal gcd({a},{b}) = gcd({b},{a})"
                    karma = f"∀ {a}, {b} ∈ ℕ, $\\gcd({a}, {b}) = \\gcd({b}, {a})$."
                    goal = f"Nat.gcd {a} {b} = Nat.gcd {b} {a}"
                    proof = f"exact Nat.gcd_comm {a} {b}"
                elif sub == 2:
                    sozel = f"Her {a}, {b} doğal sayısı için EBOB({a}, {b}) sayısı {a}'yı böler."
                    klavye = f"{a} {b} dogal gcd({a},{b}) | {a}"
                    karma = f"∀ {a}, {b} ∈ ℕ, $\\gcd({a}, {b}) \\mid {a}$."
                    goal = f"Nat.gcd {a} {b} ∣ {a}"
                    proof = f"exact Nat.gcd_dvd_left {a} {b}"
                else:
                    sozel = f"Her {a}, {b} doğal sayısı için EBOB({a}, {b}) · EKOK({a}, {b}) = {a} · {b} eşitliği geçerlidir."
                    klavye = f"{a} {b} dogal gcd({a},{b}) * lcm({a},{b}) = {a}*{b}"
                    karma = f"∀ {a}, {b} ∈ ℕ, $\\gcd({a},{b}) \\cdot \\text{{lcm}}({a},{b}) = {a}{b}$."
                    goal = f"Nat.gcd {a} {b} * Nat.lcm {a} {b} = {a} * {b}"
                    proof = f"exact Nat.gcd_mul_lcm {a} {b}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('ebob_ozellik', self.sayac)} ({a} {b} : ℕ) : {goal} := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"gcd_prop_{sub}_{a}")

            else:
                # ℤ modüler fark: a % m = b % m -> m ∣ (a - b)
                a, b = r.choice(deg_cift)
                m = r.choice([2, 3, 4, 5, 6, 7, 8, 9, 10])
                sozel = f"İki {a}, {b} tam sayısının {ek_e(str(m))} bölümünden kalanlar eşitse {m} sayısı ({a} - {b}) farkını böler."
                klavye = f"{a} {b} tam {a}%{m}={b}%{m} => {m} | ({a}-{b})"
                karma = f"{a}, {b} ∈ ℤ, ${a} \\bmod {m} = {b} \\bmod {m} \\implies {m} \\mid ({a}-{b})$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "omega"
                kod = f"theorem {thm_ad('mod_fark_boler', self.sayac)} ({a} {b} : ℤ) (h : {a} % {m} = {b} % {m}) : ({m} : ℤ) ∣ ({a} - {b}) := by\n  {body}"
                self.ekle(mod, "sayi_teorisi", g, kod, st, f"int_mod_dvd_{m}")

    # -------------------------------------------------------------------------
    # K4: MANTIK & NİCELEYİCİLER
    # -------------------------------------------------------------------------
    def uret_mantik(self, hedef: int):
        r = self.rng
        props_list = [("P", "Q", "R"), ("A", "B", "C"), ("p", "q", "r")]
        tautolojiler = [
            ("geciskenlik", "{P} → {Q} ve {Q} → {R} önermeleri doğruysa {P} → {R} de doğrudur.",
             "({P} {Q} {R} : Prop) : ({P} → {Q}) → ({Q} → {R}) → ({P} → {R})"),
            ("kontrapozitif", "{P} → {Q} önermesi ¬{Q} → ¬{P} kontrapozitifine denktir.",
             "({P} {Q} : Prop) : ({P} → {Q}) ↔ (¬{Q} → ¬{P})"),
            ("demorgan_ve", "({P} ∧ {Q}) önermesinin değili ¬{P} ∨ ¬{Q} önermesine denktir (De Morgan).",
             "({P} {Q} : Prop) : ¬({P} ∧ {Q}) ↔ (¬{P} ∨ ¬{Q})"),
            ("demorgan_veya", "({P} ∨ {Q}) önermesinin değili ¬{P} ∧ ¬{Q} önermesine denktir (De Morgan).",
             "({P} {Q} : Prop) : ¬({P} ∨ {Q}) ↔ (¬{P} ∧ ¬{Q})"),
            ("dagilma_ve", "{P} ∧ ({Q} ∨ {R}) önermesi ({P} ∧ {Q}) ∨ ({P} ∧ {R}) önermesine denktir.",
             "({P} {Q} {R} : Prop) : ({P} ∧ ({Q} ∨ {R})) ↔ (({P} ∧ {Q}) ∨ ({P} ∧ {R}))"),
            ("dagilma_veya", "{P} ∨ ({Q} ∧ {R}) önermesi ({P} ∨ {Q}) ∧ ({P} ∨ {R}) önermesine denktir.",
             "({P} {Q} {R} : Prop) : ({P} ∨ ({Q} ∧ {R})) ↔ (({P} ∨ {Q}) ∧ ({P} ∨ {R}))"),
            ("cift_degil", "Bir {P} önermesinin değillemesinin değillemesi {P} önermesine denktir.",
             "({P} : Prop) : ¬¬{P} ↔ {P}"),
            ("peirce", "(({P} → {Q}) → {P}) → {P} Peirce yasası her {P}, {Q} önermesi için geçerlidir.",
             "({P} {Q} : Prop) : (({P} → {Q}) → {P}) → {P}"),
            ("ucuncu_hal", "Her {P} önermesi için {P} ∨ ¬{P} (üçüncü halin imkansızlığı) geçerlidir.",
             "({P} : Prop) : {P} ∨ ¬{P}"),
            ("ise_veya", "{P} → {Q} önermesi ¬{P} ∨ {Q} önermesine denktir.",
             "({P} {Q} : Prop) : ({P} → {Q}) ↔ (¬{P} ∨ {Q})"),
            ("curry", "({P} ∧ {Q} → {R}) önermesi ({P} → {Q} → {R}) önermesine denktir.",
             "({P} {Q} {R} : Prop) : (({P} ∧ {Q}) → {R}) ↔ ({P} → {Q} → {R})"),
            ("ve_degisme", "{P} ∧ {Q} önermesi {Q} ∧ {P} önermesine denktir.",
             "({P} {Q} : Prop) : ({P} ∧ {Q}) ↔ ({Q} ∧ {P})"),
            ("veya_degisme", "{P} ∨ {Q} önermesi {Q} ∨ {P} önermesine denktir.",
             "({P} {Q} : Prop) : ({P} ∨ {Q}) ↔ ({Q} ∨ {P})"),
            ("modus_tollens", "{P} → {Q} ve ¬{Q} doğruysa ¬{P} elde edilir (Modus Tollens).",
             "({P} {Q} : Prop) (h1 : {P} → {Q}) (h2 : ¬{Q}) : ¬{P}"),
            ("ayrik_tasim", "{P} ∨ {Q} ve ¬{P} doğruysa {Q} doğrudur.",
             "({P} {Q} : Prop) (h1 : {P} ∨ {Q}) (h2 : ¬{P}) : {Q}"),
            ("celiskiden_hersey", "{P} ve ¬{P} birlikte doğruysa her {Q} önermesi çıkar.",
             "({P} {Q} : Prop) (h1 : {P}) (h2 : ¬{P}) : {Q}"),
        ]
        niceleyiciler = [
            ("forall_and", "Her x için P(x) ∧ Q(x) olması, (her x için P(x)) ∧ (her x için Q(x)) olmasına denktir.",
             "{α : Type*} (P Q : α → Prop) : (∀ x, P x ∧ Q x) ↔ (∀ x, P x) ∧ (∀ x, Q x)",
             "constructor\n  · intro h; exact ⟨fun x => (h x).1, fun x => (h x).2⟩\n  · rintro ⟨hp, hq⟩ x; exact ⟨hp x, hq x⟩"),
            ("exists_or", "P(x) ∨ Q(x) sağlayan bir x olması, P(x) sağlayan veya Q(x) sağlayan bir x olmasına denktir.",
             "{α : Type*} (P Q : α → Prop) : (∃ x, P x ∨ Q x) ↔ (∃ x, P x) ∨ (∃ x, Q x)",
             "constructor\n  · rintro ⟨x, hp | hq⟩\n    · exact Or.inl ⟨x, hp⟩\n    · exact Or.inr ⟨x, hq⟩\n  · rintro (⟨x, hp⟩ | ⟨x, hq⟩)\n    · exact ⟨x, Or.inl hp⟩\n    · exact ⟨x, Or.inr hq⟩"),
            ("not_exists", "P(x) sağlayan hiçbir x olmaması, her x için ¬P(x) olmasına denktir.",
             "{α : Type*} (P : α → Prop) : (¬ ∃ x, P x) ↔ ∀ x, ¬ P x",
             "push_neg\n  rfl"),
            ("not_forall", "Her x için P(x) olmaması, ¬P(x) sağlayan bir x olmasına denktir.",
             "{α : Type*} (P : α → Prop) : (¬ ∀ x, P x) ↔ ∃ x, ¬ P x",
             "push_neg\n  rfl"),
            ("forall_imp", "Her x için P(x) → Q(x) ve her x için P(x) doğruysa, her x için Q(x) doğrudur.",
             "{α : Type*} (P Q : α → Prop) (h1 : ∀ x, P x → Q x) (h2 : ∀ x, P x) : ∀ x, Q x",
             "intro x\n  exact h1 x (h2 x)"),
            ("exists_and_imp", "Hem P(x) hem Q(x) sağlayan bir x varsa, P sağlayan bir x ve Q sağlayan bir y vardır.",
             "{α : Type*} (P Q : α → Prop) (h : ∃ x, P x ∧ Q x) : (∃ x, P x) ∧ (∃ x, Q x)",
             "rcases h with ⟨x, hp, hq⟩\n  exact ⟨⟨x, hp⟩, ⟨x, hq⟩⟩"),
            ("exists_forall_imp", "Her y için R(x, y) sağlayan bir x varsa, her y için R(x, y) sağlayan bir x bulunur.",
             "{α β : Type*} (R : α → β → Prop) (h : ∃ x, ∀ y, R x y) : ∀ y, ∃ x, R x y",
             "intro y\n  rcases h with ⟨x, hx⟩\n  exact ⟨x, hx y⟩"),
            ("forall_or_imp", "(Her x için P(x)) veya (her x için Q(x)) doğruysa, her x için P(x) ∨ Q(x) doğrudur.",
             "{α : Type*} (P Q : α → Prop) (h : (∀ x, P x) ∨ (∀ x, Q x)) : ∀ x, P x ∨ Q x",
             "intro x\n  rcases h with hp | hq\n  · exact Or.inl (hp x)\n  · exact Or.inr (hq x)"),
        ]

        bas = len(self.kayitlar)
        deneme = 0
        # Ek 1: Parametrik niceleyici (varlik & evrensel sayisal onerme)
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 25:
            deneme += 1
            mod = self._mod_sec(0.55)
            sec = r.random()
            if sec < 0.30:
                ad, met_s, sig_s = r.choice(tautolojiler)
                P, Q, R = r.choice(props_list)
                sozel = met_s.format(P=P, Q=Q, R=R)
                sig = sig_s.format(P=P, Q=Q, R=R)
                klavye = lower_tr(sozel).replace("önermesi", "onermesi").replace("denktir", "denk")
                karma = f"Önermeler mantığı: {sozel}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "tauto"
                kod = f"theorem {thm_ad('mantik_' + ad, self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "mantik", g, kod, st, f"prop_{ad}_{P}")
            elif sec < 0.48:
                ad, sozel, sig, proof = r.choice(niceleyiciler)
                klavye = lower_tr(sozel).replace("sağlayan", "saglayan")
                karma = f"Birinci derece mantık: {sozel}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('niceleyici_' + ad, self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "mantik", g, kod, st, f"quant_{ad}_{st}")
            elif sec < 0.74:
                # Varlık niceleyicisi: ∃ x : ℝ, a*x + b = c (tam çözümlü)
                x = r.choice(["x", "t", "u", "y"])
                a = r.choice([2, 3, 4, 5, 6, 7, -2, -3, -4])
                x0 = r.randint(-9, 9)
                b = r.randint(-12, 12)
                c = a * x0 + b
                sol_l = f"{lean_terim_katsayi(a, x, True)}{lean_sabit(b)}"
                sol_t = f"{tr_katsayi(a, x, True)}{lean_sabit(b)}"
                sozel = f"{sol_t} = {c} denklemini sağlayan en az bir {x} reel sayısı vardır."
                klavye = f"exists {x} reel, {sol_t} = {c}"
                karma = f"$\\exists {x} \\in \\mathbb{{R}},\\; {sol_t} = {c}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"exact ⟨{x0}, by norm_num⟩"
                kod = f"theorem {thm_ad('varlik_dogrusal', self.sayac)} : ∃ {x} : ℝ, {sol_l} = {c} := by\n  {body}"
                self.ekle(mod, "mantik", g, kod, st, f"ex_lin_{a}_{1 if b>=0 else -1}")
            else:
                # Evrensel niceleyici: ∀ n : ℕ, k ≤ n → m*n + d ≥ m*k + d veya ∀ x : ℝ, x^2 + c > 0
                if r.random() < 0.5:
                    n = r.choice(["n", "k", "m"])
                    lb = r.randint(1, 15)
                    c = r.randint(2, 8)
                    d = r.randint(0, 12)
                    val = c * lb + d
                    expr_l = f"{c} * {n} + {d}" if d else f"{c} * {n}"
                    expr_t = f"{c}{n} + {d}" if d else f"{c}{n}"
                    sozel = f"{lb}'den büyük veya eşit her {n} doğal sayısı için {expr_t} ≥ {val} önermesi doğrudur."
                    klavye = f"forall {n} dogal, {n}>={lb} -> {expr_t} >= {val}"
                    karma = f"$\\forall {n} \\in \\mathbb{{N}},\\; {n} \\ge {lb} \\implies {expr_t} \\ge {val}$."
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else "intro h; omega"
                    kod = f"theorem {thm_ad('evrensel_dogal', self.sayac)} : ∀ {n} : ℕ, {lb} ≤ {n} → {val} ≤ {expr_l} := by\n  intro {n}\n  {body}" if mod == "ispat" else f"theorem {thm_ad('evrensel_dogal', self.sayac)} : ∀ {n} : ℕ, {lb} ≤ {n} → {val} ≤ {expr_l} := by\n  sorry"
                    self.ekle(mod, "mantik", g, kod, st, f"fa_nat_{c}_{1 if d>0 else 0}")
                else:
                    x = r.choice(["x", "y", "a", "t"])
                    c = r.randint(1, 25)
                    k = r.choice([1, 2, 3, 4])
                    expr_l = f"{k} * {x} ^ 2 + {c}" if k > 1 else f"{x} ^ 2 + {c}"
                    expr_t = f"{k}{x}² + {c}" if k > 1 else f"{x}² + {c}"
                    sozel = f"Hiçbir {x} reel sayısı {expr_t} = 0 denklemini sağlamaz (her {x} için {expr_t} ≠ 0)."
                    klavye = f"not exists {x} reel, {expr_t} = 0"
                    karma = f"$\\neg \\exists {x} \\in \\mathbb{{R}},\\; {expr_t} = 0$."
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else f"rintro ⟨{x}, h⟩\n  nlinarith [sq_nonneg {x}]"
                    kod = f"theorem {thm_ad('yokluk_karesel', self.sayac)} : ¬ ∃ {x} : ℝ, {expr_l} = 0 := by\n  {body}"
                    self.ekle(mod, "mantik", g, kod, st, f"notex_sq_{k}_{c % 5}")

    # -------------------------------------------------------------------------
    # K5: KÜME & FONKSİYONLAR
    # -------------------------------------------------------------------------
    def uret_kume_fonksiyon(self, hedef: int):
        r = self.rng
        kume_vars = [("A", "B", "C"), ("S", "T", "U"), ("X", "Y", "Z")]
        kume_sablonlar = [
            ("kesisim_degisme", "{A} ∩ {B} = {B} ∩ {A} küme kesişimi değişmelidir.",
             "{α : Type*} ({A} {B} : Set α) : {A} ∩ {B} = {B} ∩ {A}", "ext x; simp; tauto"),
            ("birlesim_degisme", "{A} ∪ {B} = {B} ∪ {A} küme birleşimi değişmelidir.",
             "{α : Type*} ({A} {B} : Set α) : {A} ∪ {B} = {B} ∪ {A}", "ext x; simp; tauto"),
            ("kesisim_dagilma", "{A} ∩ ({B} ∪ {C}) = ({A} ∩ {B}) ∪ ({A} ∩ {C}) dağılma özelliği sağlanır.",
             "{α : Type*} ({A} {B} {C} : Set α) : {A} ∩ ({B} ∪ {C}) = ({A} ∩ {B}) ∪ ({A} ∩ {C})", "ext x; simp; tauto"),
            ("birlesim_dagilma", "{A} ∪ ({B} ∩ {C}) = ({A} ∪ {B}) ∩ ({A} ∪ {C}) dağılma özelliği sağlanır.",
             "{α : Type*} ({A} {B} {C} : Set α) : {A} ∪ ({B} ∩ {C}) = ({A} ∪ {B}) ∩ ({A} ∪ {C})", "ext x; simp; tauto"),
            ("demorgan_birlesim", "({A} ∪ {B})ᶜ = {A}ᶜ ∩ {B}ᶜ küme De Morgan yasası geçerlidir.",
             "{α : Type*} ({A} {B} : Set α) : ({A} ∪ {B})ᶜ = {A}ᶜ ∩ {B}ᶜ", "ext x; simp"),
            ("demorgan_kesisim", "({A} ∩ {B})ᶜ = {A}ᶜ ∪ {B}ᶜ küme De Morgan yasası geçerlidir.",
             "{α : Type*} ({A} {B} : Set α) : ({A} ∩ {B})ᶜ = {A}ᶜ ∪ {B}ᶜ", "ext x; simp"),
            ("fark_birlesim", "{A} \\ ({B} ∪ {C}) = ({A} \\ {B}) ∩ ({A} \\ {C}) küme farkı özdeşliği doğrudur.",
             "{α : Type*} ({A} {B} {C} : Set α) : {A} \\ ({B} ∪ {C}) = ({A} \\ {B}) ∩ ({A} \\ {C})", "ext x; simp; tauto"),
            ("fark_kesisim", "{A} \\ ({B} ∩ {C}) = ({A} \\ {B}) ∪ ({A} \\ {C}) küme farkı özdeşliği doğrudur.",
             "{α : Type*} ({A} {B} {C} : Set α) : {A} \\ ({B} ∩ {C}) = ({A} \\ {B}) ∪ ({A} \\ {C})", "ext x; simp; tauto"),
            ("altkume_gecisken", "{A} ⊆ {B} ve {B} ⊆ {C} ise {A} ⊆ {C} olur.",
             "{α : Type*} ({A} {B} {C} : Set α) (h1 : {A} ⊆ {B}) (h2 : {B} ⊆ {C}) : {A} ⊆ {C}", "intro x hx; exact h2 (h1 hx)"),
            ("kesisim_altkume", "{A} ∩ {B} kümesi {A} kümesinin alt kümesidir.",
             "{α : Type*} ({A} {B} : Set α) : {A} ∩ {B} ⊆ {A}", "intro x hx; exact hx.1"),
            ("birlesim_ustkume", "{A} kümesi {A} ∪ {B} kümesinin alt kümesidir.",
             "{α : Type*} ({A} {B} : Set α) : {A} ⊆ {A} ∪ {B}", "intro x hx; exact Or.inl hx"),
            ("altkume_kesisim_korur", "{A} ⊆ {B} ise {A} ∩ {C} ⊆ {B} ∩ {C} olur.",
             "{α : Type*} ({A} {B} {C} : Set α) (h : {A} ⊆ {B}) : {A} ∩ {C} ⊆ {B} ∩ {C}", "intro x hx; exact ⟨h hx.1, hx.2⟩"),
            ("altkume_tumleyen", "{A} ⊆ {B} ise {B}ᶜ ⊆ {A}ᶜ olur.",
             "{α : Type*} ({A} {B} : Set α) (h : {A} ⊆ {B}) : {B}ᶜ ⊆ {A}ᶜ", "intro x hx ha; exact hx (h ha)"),
            ("cift_tumleyen", "Bir {A} kümesinin tümleyeninin tümleyeni {A} kümesine eşittir.",
             "{α : Type*} ({A} : Set α) : ({A}ᶜ)ᶜ = {A}", "ext x; simp"),
            ("bos_birlesim", "{A} ∪ ∅ = {A} ve {A} ∩ ∅ = ∅ sağlanır.",
             "{α : Type*} ({A} : Set α) : {A} ∪ ∅ = {A} ∧ {A} ∩ ∅ = ∅", "simp"),
        ]
        fonk_sablonlar = [
            ("birebir_bileske", "f : α → β ve g : β → γ fonksiyonları birebir ise g ∘ f bileşkesi de birebirdir.",
             "{α β γ : Type*} {f : α → β} {g : β → γ} (hf : Function.Injective f) (hg : Function.Injective g) : Function.Injective (g ∘ f)",
             "intro x y h\n  exact hf (hg h)"),
            ("orten_bileske", "f : α → β ve g : β → γ fonksiyonları örten ise g ∘ f bileşkesi deörtendir.",
             "{α β γ : Type*} {f : α → β} {g : β → γ} (hf : Function.Surjective f) (hg : Function.Surjective g) : Function.Surjective (g ∘ f)",
             "intro z\n  rcases hg z with ⟨y, rfl⟩\n  rcases hf y with ⟨x, rfl⟩\n  exact ⟨x, rfl⟩"),
            ("bijektif_bileske", "f ve g bijektif (birebir ve örten) ise g ∘ f bileşkesi de bijektiftir.",
             "{α β γ : Type*} {f : α → β} {g : β → γ} (hf : Function.Bijective f) (hg : Function.Bijective g) : Function.Bijective (g ∘ f)",
             "exact hg.comp hf"),
            ("bileske_birebir_ic", "g ∘ f bileşke fonksiyonu birebir ise f fonksiyonu birebirdir.",
             "{α β γ : Type*} {f : α → β} {g : β → γ} (h : Function.Injective (g ∘ f)) : Function.Injective f",
             "intro x y hxy\n  exact h (congrArg g hxy)"),
            ("bileske_orten_dis", "g ∘ f bileşke fonksiyonu örten ise g fonksiyonu örtendir.",
             "{α β γ : Type*} {f : α → β} {g : β → γ} (h : Function.Surjective (g ∘ f)) : Function.Surjective g",
             "intro z\n  rcases h z with ⟨x, rfl⟩\n  exact ⟨f x, rfl⟩"),
            ("ters_goruntu_kesisim", "f fonksiyonu altında A ∩ B kümesinin ters görüntüsü f⁻¹(A) ∩ f⁻¹(B) kümesine eşittir.",
             "{α β : Type*} (f : α → β) (A B : Set β) : f ⁻¹' (A ∩ B) = f ⁻¹' A ∩ f ⁻¹' B",
             "rfl"),
            ("ters_goruntu_birlesim", "f fonksiyonu altında A ∪ B kümesinin ters görüntüsü f⁻¹(A) ∪ f⁻¹(B) kümesine eşittir.",
             "{α β : Type*} (f : α → β) (A B : Set β) : f ⁻¹' (A ∪ B) = f ⁻¹' A ∪ f ⁻¹' B",
             "rfl"),
        ]

        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 20:
            deneme += 1
            mod = self._mod_sec(0.55)
            sec = r.random()
            if sec < 0.55:
                ad, ms, ss, pr = r.choice(kume_sablonlar)
                A, B, C = r.choice(kume_vars)
                sozel = ms.format(A=A, B=B, C=C)
                sig = ss.replace("{α : Type*}", "{{α : Type*}}").format(A=A, B=B, C=C)
                klavye = lower_tr(sozel).replace("küme", "kume").replace("tümleyen", "tumleyen")
                karma = f"Küme kuramı: {sozel}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('kume_' + ad, self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "kume_fonksiyon", g, kod, st, f"set_{ad}_{A}")
            elif sec < 0.80:
                ad, sozel, sig, pr = r.choice(fonk_sablonlar)
                sozel = sozel.replace("deörtendir", "de örtendir")
                klavye = lower_tr(sozel).replace("bileşke", "bileske").replace("örten", "orten")
                karma = f"Fonksiyonlar: {sozel}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('fonk_' + ad, self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "kume_fonksiyon", g, kod, st, f"fn_{ad}_{st}")
            else:
                # Doğrusal fonksiyon f(x) = a*x + b birebir veya örten
                a = r.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6])
                b = r.randint(-9, 9)
                fx_l = f"{lean_terim_katsayi(a, 'x', True)}{lean_sabit(b)}"
                fx_t = f"{tr_katsayi(a, 'x', True)}{lean_sabit(b)}"
                if r.random() < 0.5:
                    sozel = f"Reel sayılarda tanımlı f(x) = {fx_t} doğrusal fonksiyonu birebirdir."
                    klavye = f"f(x)={fx_t} reel fonksiyonu birebirdir"
                    karma = f"$f : \\mathbb{{R}} \\to \\mathbb{{R}},\\; f(x) = {fx_t}$ birebirdir."
                    goal = f"Function.Injective (fun x : ℝ => {fx_l})"
                    pr = "intro x y h\n  linarith"
                    tag = f"lin_inj_{a}_{b}"
                else:
                    sozel = f"Reel sayılarda tanımlı f(x) = {fx_t} doğrusal fonksiyonu örtendir."
                    klavye = f"f(x)={fx_t} reel fonksiyonu ortendir"
                    karma = f"$f : \\mathbb{{R}} \\to \\mathbb{{R}},\\; f(x) = {fx_t}$ örtendir."
                    goal = f"Function.Surjective (fun x : ℝ => {fx_l})"
                    pr = f"intro y\n  exact ⟨(y - ({b})) / ({a}), by ring⟩"
                    tag = f"lin_surj_{a}_{b}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('dogrusal_fonk', self.sayac)} : {goal} := by\n  {body}"
                self.ekle(mod, "kume_fonksiyon", g, kod, st, tag)

    # -------------------------------------------------------------------------
    # K6: DİZİLER, TOPLAMLAR & TÜMEVARIM
    # -------------------------------------------------------------------------
    def uret_dizi_toplam(self, hedef: int):
        r = self.rng
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 15:
            deneme += 1
            aile = r.randint(1, 7)
            mod = self._mod_sec(0.50)

            if aile == 1:
                # Sabit toplam: ∑ i ∈ Finset.range n, c = n * c
                n = r.choice(["n", "m", "k"])
                c = r.randint(1, 20)
                sozel = f"Her {n} doğal sayısı için 0'dan {n}-1'e kadar sabit {c} değerinin toplamı {n}·{c} sayısına eşittir."
                klavye = f"sum i in range {n}, {c} = {n}*{c}"
                karma = f"$\\sum_{{i=0}}^{{{n}-1}} {c} = {n} \\cdot {c}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "simp"
                kod = f"theorem {thm_ad('toplam_sabit', self.sayac)} ({n} : ℕ) : (∑ _i ∈ Finset.range {n}, {c}) = {n} * {c} := by\n  {body}"
                self.ekle(mod, "dizi_toplam", g, kod, st, f"sum_const_{c}")

            elif aile == 2:
                # Somut sonlu toplam: ∑ i ∈ Finset.range K, (a*i + b) = V
                K = r.randint(3, 12)
                a = r.randint(1, 5)
                b = r.randint(0, 6)
                val = sum(a * i + b for i in range(K))
                terim_l = f"{a} * i + {b}" if b else f"{a} * i"
                terim_t = f"{a}i + {b}" if b else f"{a}i"
                sozel = f"i = 0'dan {K - 1}'e kadar ({terim_t}) terimlerinin toplamı {val} sayısına eşittir."
                klavye = f"toplam i=0..{K-1} ({terim_t}) = {val}"
                karma = f"$\\sum_{{i=0}}^{{{K-1}}} ({terim_t}) = {val}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "decide"
                kod = f"theorem {thm_ad('somut_toplam', self.sayac)} : (∑ i ∈ Finset.range {K}, ({terim_l})) = {val} := by\n  {body}"
                self.ekle(mod, "dizi_toplam", g, kod, st, f"sum_conc_{K}_{a}_{b}")

            elif aile == 3:
                # Somut kare toplamı: ∑ i ∈ Finset.range K, i^2 = V
                K = r.randint(3, 10)
                val = sum(i * i for i in range(K))
                sozel = f"0'dan {K - 1}'e kadar olan doğal sayıların karelerinin toplamı {val} olur."
                klavye = f"sum i=0..{K-1} i^2 = {val}"
                karma = f"$\\sum_{{i=0}}^{{{K-1}}} i^2 = {val}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "decide"
                kod = f"theorem {thm_ad('somut_kare_toplam', self.sayac)} : (∑ i ∈ Finset.range {K}, i ^ 2) = {val} := by\n  {body}"
                self.ekle(mod, "dizi_toplam", g, kod, st, f"sum_sq_conc_{K}")

            elif aile == 4:
                # Klasik tümevarım toplamları: Gauss, tek sayılar, küpler
                n = r.choice(["n", "m", "k"])
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"Her {n} doğal sayısı için 0'dan {n}'ye kadar doğal sayıların toplamının 2 katı {n}({n}+1) sayısına eşittir (Gauss toplamı)."
                    klavye = f"gauss toplami 2 * sum i=0..{n} i = {n}*({n}+1)"
                    karma = f"$2 \\sum_{{i=0}}^{{{n}}} i = {n}({n}+1)$."
                    sig = f"({n} : ℕ) : 2 * (∑ i ∈ Finset.range ({n} + 1), i) = {n} * ({n} + 1)"
                    proof = f"induction {n} with\n  | zero => simp\n  | succ k ih =>\n    rw [Finset.sum_range_succ]\n    linarith"
                elif sub == 2:
                    sozel = f"İlk {n} tek doğal sayının (2i + 1) toplamı {n}² sayısına eşittir."
                    klavye = f"ilk {n} tek sayinin toplami {n}^2"
                    karma = f"$\\sum_{{i=0}}^{{{n}-1}} (2i + 1) = {n}^2$."
                    sig = f"({n} : ℕ) : (∑ i ∈ Finset.range {n}, (2 * i + 1)) = {n} ^ 2"
                    proof = f"induction {n} with\n  | zero => simp\n  | succ k ih =>\n    rw [Finset.sum_range_succ, ih]\n    ring"
                elif sub == 3:
                    sozel = f"Her {n} doğal sayısı için 0'dan {n}-1'e kadar 2^i geometrik toplamı 2^{n} - 1 değerine (yani toplam + 1 = 2^{n}) eşittir."
                    klavye = f"sum i=0..{n}-1 2^i + 1 = 2^{n}"
                    karma = f"$\\left(\\sum_{{i=0}}^{{{n}-1}} 2^i\\right) + 1 = 2^{n}$."
                    sig = f"({n} : ℕ) : (∑ i ∈ Finset.range {n}, 2 ^ i) + 1 = 2 ^ {n}"
                    proof = f"induction {n} with\n  | zero => simp\n  | succ k ih =>\n    rw [Finset.sum_range_succ]\n    have h2 : 2 ^ (k + 1) = 2 * 2 ^ k := by ring\n    linarith"
                else:
                    sozel = f"Her {n} doğal sayısı için 0'dan {n}'ye kadar karelerin toplamının 6 katı {n}({n}+1)(2{n}+1) olur."
                    klavye = f"6 * sum i=0..{n} i^2 = {n}*({n}+1)*(2*{n}+1)"
                    karma = f"$6 \\sum_{{i=0}}^{{{n}}} i^2 = {n}({n}+1)(2{n}+1)$."
                    sig = f"({n} : ℕ) : 6 * (∑ i ∈ Finset.range ({n} + 1), i ^ 2) = {n} * ({n} + 1) * (2 * {n} + 1)"
                    proof = f"induction {n} with\n  | zero => simp\n  | succ k ih =>\n    rw [Finset.sum_range_succ]\n    nlinarith"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else proof
                kod = f"theorem {thm_ad('tumevarim_toplam', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "dizi_toplam", g, kod, st, f"ind_sum_{sub}_{n}")

            elif aile == 5:
                # Lineerlik: ∑ (f i + g i) = ∑ f i + ∑ g i  ve  ∑ (c * f i) = c * ∑ f i
                n = r.choice(["n", "m"])
                tip = r.choice(["ℝ", "ℤ", "ℕ"])
                if r.random() < 0.5:
                    sozel = f"İki f, g : ℕ → {tip} dizisi için ilk {n} terimin toplamı ayrı ayrı toplamların toplamına eşittir."
                    klavye = f"sum i in range {n}, (f i + g i) = sum f + sum g ({tip})"
                    karma = f"$\\sum_{{i=0}}^{{{n}-1}} (f(i) + g(i)) = \\sum_{{i=0}}^{{{n}-1}} f(i) + \\sum_{{i=0}}^{{{n}-1}} g(i)$."
                    sig = f"({n} : ℕ) (f g : ℕ → {tip}) : (∑ i ∈ Finset.range {n}, (f i + g i)) = (∑ i ∈ Finset.range {n}, f i) + (∑ i ∈ Finset.range {n}, g i)"
                    pr = "exact Finset.sum_add_distrib"
                    tag = f"sum_add_{tip}_{n}"
                else:
                    sozel = f"Bir c ∈ {tip} sabiti ve f : ℕ → {tip} dizisi için ∑ (c · f(i)) = c · ∑ f(i) sağlanır."
                    klavye = f"sum i in range {n}, c * f i = c * sum f ({tip})"
                    karma = f"$\\sum_{{i=0}}^{{{n}-1}} c \\cdot f(i) = c \\sum_{{i=0}}^{{{n}-1}} f(i)$."
                    sig = f"({n} : ℕ) (c : {tip}) (f : ℕ → {tip}) : (∑ i ∈ Finset.range {n}, c * f i) = c * (∑ i ∈ Finset.range {n}, f i)"
                    pr = "rw [Finset.mul_sum]"
                    tag = f"sum_mul_{tip}_{n}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('toplam_lineerlik', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "dizi_toplam", g, kod, st, tag)

            elif aile == 6:
                # Tümevarım eşitsizliği: n < 2^n
                n = r.choice(["n", "k", "m"])
                sozel = f"Her {n} doğal sayısı için {n} < 2^{n} eşitsizliği geçerlidir."
                klavye = f"{n} dogal {n} < 2^{n}"
                karma = f"∀ {n} ∈ ℕ, ${n} < 2^{n}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"exact Nat.lt_two_pow_self"
                kod = f"theorem {thm_ad('iki_ussu_buyuk', self.sayac)} ({n} : ℕ) : {n} < 2 ^ {n} := by\n  {body}"
                self.ekle(mod, "dizi_toplam", g, kod, st, f"lt_two_pow_{n}")

            else:
                # Geometrik toplam genel ifade (ℝ, r ≠ 1) -> ifade + ispat
                n = r.choice(["n", "m"])
                q = r.choice(["r", "q", "x"])
                sozel = f"1'den farklı bir {q} reel sayısı ve {n} doğal sayısı için ({q} - 1) · ∑_(i=0)^({n}-1) {q}^i = {q}^{n} - 1 olur."
                klavye = f"{q} reel {n} dogal ({q}-1)*sum i=0..{n}-1 {q}^i = {q}^{n} - 1"
                karma = f"∀ {q} ∈ ℝ, {n} ∈ ℕ, $({q}-1) \\sum_{{i=0}}^{{{n}-1}} {q}^i = {q}^{n} - 1$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else f"induction {n} with\n  | zero => simp\n  | succ k ih =>\n    rw [Finset.sum_range_succ]\n    linarith [ih, show ({q} - 1) * {q} ^ k = {q} ^ (k + 1) - {q} ^ k by ring]"
                kod = f"theorem {thm_ad('geometrik_toplam', self.sayac)} ({q} : ℝ) ({n} : ℕ) : ({q} - 1) * (∑ i ∈ Finset.range {n}, {q} ^ i) = {q} ^ {n} - 1 := by\n  {body}"
                self.ekle(mod, "dizi_toplam", g, kod, st, f"geom_sum_{q}_{n}")

    # -------------------------------------------------------------------------
    # K7: ANALİZ & KALKÜLÜS
    # -------------------------------------------------------------------------
    def uret_analiz(self, hedef: int):
        r = self.rng
        deg_cift = [("x", "y"), ("a", "b"), ("u", "v"), ("s", "t")]
        deg_tek = ["x", "y", "t", "a", "u"]
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 15:
            deneme += 1
            aile = r.randint(1, 10)
            mod = self._mod_sec(0.42)

            if aile == 1:
                # Real.exp özellikleri
                x, y = r.choice(deg_cift)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"Her {x} reel sayısı için e^{x} (Real.exp {x}) sıfırdan kesin büyüktür."
                    klavye = f"{x} reel exp({x}) > 0"
                    karma = f"∀ {x} ∈ ℝ, $e^{x} > 0$."
                    sig = f"({x} : ℝ) : 0 < Real.exp {x}"
                    pr = f"exact Real.exp_pos {x}"
                elif sub == 2:
                    sozel = f"Her {x}, {y} reel sayısı için e^({x}+{y}) = e^{x} · e^{y} sağlanır."
                    klavye = f"{x} {y} reel exp({x}+{y}) = exp({x})*exp({y})"
                    karma = f"∀ {x}, {y} ∈ ℝ, $e^{{{x}+{y}}} = e^{x} e^{y}$."
                    sig = f"({x} {y} : ℝ) : Real.exp ({x} + {y}) = Real.exp {x} * Real.exp {y}"
                    pr = f"exact Real.exp_add {x} {y}"
                elif sub == 3:
                    sozel = f"Her {x} reel sayısı için 1 + {x} ≤ e^{x} temel üstel eşitsizliği geçerlidir."
                    klavye = f"{x} reel 1 + {x} <= exp({x})"
                    karma = f"∀ {x} ∈ ℝ, $1 + {x} \\le e^{x}$."
                    sig = f"({x} : ℝ) : {x} + 1 ≤ Real.exp {x}"
                    pr = f"exact Real.add_one_le_exp {x}"
                else:
                    sozel = f"Her {x} reel sayısı için e^(-{x}) = (e^{x})⁻¹ eşittir."
                    klavye = f"{x} reel exp(-{x}) = (exp {x})⁻¹"
                    karma = f"∀ {x} ∈ ℝ, $e^{{-{x}}} = (e^{x})^{{-1}}$."
                    sig = f"({x} : ℝ) : Real.exp (-{x}) = (Real.exp {x})⁻¹"
                    pr = f"exact Real.exp_neg {x}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('ustel_ozellik', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, f"exp_{sub}_{x}")

            elif aile == 2:
                # Trigonometri: sin^2 + cos^2 = 1, |sin x| ≤ 1, sin(-x) = -sin x, cos(-x) = cos x
                x = r.choice(deg_tek)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"Her {x} reel sayısı için sin²({x}) + cos²({x}) = 1 Pisagor trigonometri özdeşliği geçerlidir."
                    klavye = f"{x} reel sin({x})^2 + cos({x})^2 = 1"
                    karma = f"∀ {x} ∈ ℝ, $\\sin^2 {x} + \\cos^2 {x} = 1$."
                    sig = f"({x} : ℝ) : Real.sin {x} ^ 2 + Real.cos {x} ^ 2 = 1"
                    pr = f"exact Real.sin_sq_add_cos_sq {x}"
                elif sub == 2:
                    sozel = f"Her {x} reel sayısı için |sin({x})| ≤ 1 eşitsizliği doğrudur."
                    klavye = f"{x} reel |sin({x})| <= 1"
                    karma = f"∀ {x} ∈ ℝ, $|\\sin {x}| \\le 1$."
                    sig = f"({x} : ℝ) : |Real.sin {x}| ≤ 1"
                    pr = f"exact Real.abs_sin_le_one {x}"
                elif sub == 3:
                    sozel = f"Her {x} reel sayısı için sin(-{x}) = -sin({x}) (sinüs tek fonksiyondur)."
                    klavye = f"{x} reel sin(-{x}) = -sin({x})"
                    karma = f"∀ {x} ∈ ℝ, $\\sin(-{x}) = -\\sin {x}$."
                    sig = f"({x} : ℝ) : Real.sin (-{x}) = -Real.sin {x}"
                    pr = f"exact Real.sin_neg {x}"
                else:
                    sozel = f"Her {x} reel sayısı için cos(-{x}) = cos({x}) (kosinüs çift fonksiyondur)."
                    klavye = f"{x} reel cos(-{x}) = cos({x})"
                    karma = f"∀ {x} ∈ ℝ, $\\cos(-{x}) = \\cos {x}$."
                    sig = f"({x} : ℝ) : Real.cos (-{x}) = Real.cos {x}"
                    pr = f"exact Real.cos_neg {x}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('trig_ozellik', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, f"trig_{sub}_{x}")

            elif aile == 3:
                # Real.sqrt ve Real.log
                x, y = r.choice(deg_cift)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"Negatif olmayan {x} reel sayısı için (√{x})² = {x} olur."
                    klavye = f"{x}>=0 reel (sqrt {x})^2 = {x}"
                    karma = f"{x} ≥ 0 için $(\\sqrt{{{x}}})^2 = {x}$."
                    sig = f"({x} : ℝ) (hx : 0 ≤ {x}) : (Real.sqrt {x}) ^ 2 = {x}"
                    pr = f"exact Real.sq_sqrt hx"
                elif sub == 2:
                    sozel = f"Negatif olmayan {x} ve {y} reel sayıları için √({x}{y}) = √{x} · √{y} olur."
                    klavye = f"{x}>=0 {y}>=0 reel sqrt({x}*{y}) = sqrt {x} * sqrt {y}"
                    karma = f"{x}, {y} ≥ 0 için $\\sqrt{{{x}{y}}} = \\sqrt{{{x}}} \\sqrt{{{y}}}$."
                    sig = f"({x} {y} : ℝ) (hx : 0 ≤ {x}) : Real.sqrt ({x} * {y}) = Real.sqrt {x} * Real.sqrt {y}"
                    pr = f"exact Real.sqrt_mul hx {y}"
                elif sub == 3:
                    sozel = f"Sıfırdan farklı {x} ve {y} reel sayıları (pozitif kabul edilsin) için ln({x}·{y}) = ln({x}) + ln({y}) olur."
                    klavye = f"{x}>0 {y}>0 reel log({x}*{y}) = log {x} + log {y}"
                    karma = f"{x}, {y} > 0 için $\\ln({x}{y}) = \\ln {x} + \\ln {y}$."
                    sig = f"({x} {y} : ℝ) (hx : {x} ≠ 0) (hy : {y} ≠ 0) : Real.log ({x} * {y}) = Real.log {x} + Real.log {y}"
                    pr = f"exact Real.log_mul hx hy"
                else:
                    sozel = f"Her {x} reel sayısı için √{x} ≥ 0 eşitsizliği sağlanır."
                    klavye = f"{x} reel sqrt {x} >= 0"
                    karma = f"∀ {x} ∈ ℝ, $\\sqrt{{{x}}} \\ge 0$."
                    sig = f"({x} : ℝ) : 0 ≤ Real.sqrt {x}"
                    pr = f"exact Real.sqrt_nonneg {x}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('kok_log', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, f"sqrt_log_{sub}_{x}")

            elif aile == 4:
                # Süreklilik (Continuous): polinomlar ve bileşke/toplam
                a = r.choice([-4, -3, -2, -1, 1, 2, 3, 4, 5])
                b = r.randint(-7, 7)
                c = r.randint(-6, 6)
                poly_l = poly2_str(a, b, c, "x", lean=True)
                poly_t = poly2_str(a, b, c, "x", lean=False)
                sozel = f"f(x) = {poly_t} polinom fonksiyonu tüm reel sayılarda süreklidir."
                klavye = f"f(x)={poly_t} fonksiyonu sureklidir"
                karma = f"$f(x) = {poly_t}$ fonksiyonu $\\mathbb{{R}}$ üzerinde süreklidir (`Continuous`)."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "fun_prop"
                kod = f"theorem {thm_ad('polinom_surekli', self.sayac)} : Continuous (fun x : ℝ => {poly_l}) := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, f"cont_poly_{a}_{1 if b>=0 else -1}")

            elif aile == 5:
                # Türevlenebilirlik & türev (HasDerivAt / Differentiable)
                a = r.choice([1, 2, 3, 4, 5, -2, -3])
                b = r.randint(-8, 8)
                fx_l = f"{lean_terim_katsayi(a, 'x', True)}{lean_sabit(b)}"
                fx_t = f"{tr_katsayi(a, 'x', True)}{lean_sabit(b)}"
                x0 = r.choice(["x₀", "c", "t"])
                x0_l = "x0" if x0 == "x₀" else x0
                if r.random() < 0.5:
                    sozel = f"f(x) = {fx_t} fonksiyonu her reel noktada türevlenebilirdir."
                    klavye = f"f(x)={fx_t} turevlenebilirdir"
                    karma = f"$f(x) = {fx_t}$ fonksiyonu $\\mathbb{{R}}$ üzerinde türevlenebilirdir (`Differentiable`)."
                    sig = f": Differentiable ℝ (fun x : ℝ => {fx_l})"
                    pr = "fun_prop"
                    tag = f"diff_lin_{a}_{b}"
                else:
                    sozel = f"f(x) = {fx_t} fonksiyonunun {x0_l} noktasındaki türevi {a} değerine eşittir."
                    klavye = f"f(x)={fx_t} turevi {x0_l} noktasinda {a}"
                    karma = f"$f(x) = {fx_t}$ için $f'({x0_l}) = {a}$ (`HasDerivAt`)."
                    sig = f"({x0_l} : ℝ) : HasDerivAt (fun x : ℝ => {fx_l}) ({a} : ℝ) {x0_l}"
                    pr = f"simpa using ((hasDerivAt_id {x0_l}).const_mul ({a} : ℝ)).add_const ({b} : ℝ)"
                    tag = f"hasderiv_lin_{a}_{b}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('dogrusal_turev', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, tag)

            elif aile == 6:
                # Monotonluk: f(x) = a*x + b (a > 0 -> Monotone / StrictMono)
                a = r.randint(1, 8)
                b = r.randint(-9, 9)
                fx_l = f"{lean_terim_katsayi(a, 'x', True)}{lean_sabit(b)}"
                fx_t = f"{tr_katsayi(a, 'x', True)}{lean_sabit(b)}"
                strict = r.random() < 0.5
                if strict:
                    sozel = f"f(x) = {fx_t} fonksiyonu reel sayılarda kesin artandır (StrictMono)."
                    klavye = f"f(x)={fx_t} kesin artandir"
                    karma = f"$f(x) = {fx_t}$ kesin artandır (`StrictMono`)."
                    goal = f"StrictMono (fun x : ℝ => {fx_l})"
                else:
                    sozel = f"f(x) = {fx_t} fonksiyonu reel sayılarda artandır (Monotone)."
                    klavye = f"f(x)={fx_t} artandir"
                    karma = f"$f(x) = {fx_t}$ artandır (`Monotone`)."
                    goal = f"Monotone (fun x : ℝ => {fx_l})"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "intro x y hxy\n  linarith"
                kod = f"theorem {thm_ad('monoton_dogrusal', self.sayac)} : {goal} := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, f"mono_{strict}_{a}_{b}")

            elif aile == 7:
                # Limit (Filter.Tendsto) ifadeleri (ağırlıklı ifade + sabit/toplam ispatları)
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    c = r.randint(-10, 10)
                    sozel = f"Sabit f(n) = {c} dizisinin n → ∞ iken limiti {c} değerine yakınsar."
                    klavye = f"lim n->inf {c} = {c}"
                    karma = f"$\\lim_{{n \\to \\infty}} {c} = {c}$ (`Filter.Tendsto`)."
                    sig = f": Filter.Tendsto (fun _n : ℕ => ({c} : ℝ)) Filter.atTop (nhds ({c} : ℝ))"
                    pr = "exact tendsto_const_nhds"
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else pr
                    kod = f"theorem {thm_ad('limit_sabit', self.sayac)} {sig} := by\n  {body}"
                    self.ekle(mod, "analiz", g, kod, st, f"lim_const_{c}")
                elif sub == 2:
                    L, M = r.choice([("L", "M"), ("a", "b")])
                    sozel = f"f dizisi {L} değerine, g dizisi {M} değerine yakınsıyorsa f + g dizisi {L} + {M} değerine yakınsar."
                    klavye = f"lim f = {L}, lim g = {M} => lim (f+g) = {L}+{M}"
                    karma = f"$\\lim f_n = {L}$ ve $\\lim g_n = {M}$ ise $\\lim (f_n + g_n) = {L} + {M}$."
                    sig = f"(f g : ℕ → ℝ) ({L} {M} : ℝ) (hf : Filter.Tendsto f Filter.atTop (nhds {L})) (hg : Filter.Tendsto g Filter.atTop (nhds {M})) : Filter.Tendsto (fun n => f n + g n) Filter.atTop (nhds ({L} + {M}))"
                    pr = "exact hf.add hg"
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else pr
                    kod = f"theorem {thm_ad('limit_toplam', self.sayac)} {sig} := by\n  {body}"
                    self.ekle(mod, "analiz", g, kod, st, f"lim_add_{L}")
                elif sub == 3:
                    L, M = r.choice([("L", "M"), ("a", "b")])
                    sozel = f"f dizisi {L} değerine, g dizisi {M} değerine yakınsıyorsa f · g dizisi {L} · {M} değerine yakınsar."
                    klavye = f"lim f = {L}, lim g = {M} => lim (f*g) = {L}*{M}"
                    karma = f"$\\lim f_n = {L}$ ve $\\lim g_n = {M}$ ise $\\lim (f_n g_n) = {L}{M}$."
                    sig = f"(f g : ℕ → ℝ) ({L} {M} : ℝ) (hf : Filter.Tendsto f Filter.atTop (nhds {L})) (hg : Filter.Tendsto g Filter.atTop (nhds {M})) : Filter.Tendsto (fun n => f n * g n) Filter.atTop (nhds ({L} * {M}))"
                    pr = "exact hf.mul hg"
                    g, st = format_girdi(r, mod, sozel, klavye, karma)
                    body = "sorry" if mod == "ifade" else pr
                    kod = f"theorem {thm_ad('limit_carpim', self.sayac)} {sig} := by\n  {body}"
                    self.ekle(mod, "analiz", g, kod, st, f"lim_mul_{L}")
                else:
                    mod_k = "ifade"
                    c = r.randint(1, 9)
                    sozel = f"n → ∞ giderken {c} / (n + 1) dizisinin limiti 0'dır."
                    klavye = f"lim n->inf {c}/(n+1) = 0"
                    karma = f"$\\lim_{{n \\to \\infty}} \\frac{{{c}}}{{n+1}} = 0$."
                    g, st = format_girdi(r, mod_k, sozel, klavye, karma)
                    kod = f"theorem {thm_ad('limit_ters', self.sayac)} : Filter.Tendsto (fun n : ℕ => ({c} : ℝ) / (n + 1)) Filter.atTop (nhds 0) := by\n  sorry"
                    self.ekle(mod_k, "analiz", g, kod, st, f"lim_inv_{c}")

            elif aile == 8:
                # İki sürekli fonksiyonun toplamı / çarpımı / bileşkesi süreklidir
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    sozel = "İki sürekli reel fonksiyon f ve g için f + g fonksiyonu da süreklidir."
                    klavye = "f ve g surekli reel fonksiyonlar ise f+g sureklidir"
                    karma = "$f, g : \\mathbb{R} \\to \\mathbb{R}$ sürekli ise $f + g$ süreklidir."
                    sig = "(f g : ℝ → ℝ) (hf : Continuous f) (hg : Continuous g) : Continuous (fun x => f x + g x)"
                    pr = "exact hf.add hg"
                elif sub == 2:
                    sozel = "İki sürekli reel fonksiyon f ve g için f · g çarpımı da süreklidir."
                    klavye = "f ve g surekli ise f*g sureklidir"
                    karma = "$f, g : \\mathbb{R} \\to \\mathbb{R}$ sürekli ise $f \\cdot g$ süreklidir."
                    sig = "(f g : ℝ → ℝ) (hf : Continuous f) (hg : Continuous g) : Continuous (fun x => f x * g x)"
                    pr = "exact hf.mul hg"
                else:
                    sozel = "f ve g sürekli reel fonksiyonlarsa g ∘ f bileşkesi de süreklidir."
                    klavye = "f g surekli ise g o f sureklidir"
                    karma = "$f, g : \\mathbb{R} \\to \\mathbb{R}$ sürekli ise $g \\circ f$ süreklidir."
                    sig = "(f g : ℝ → ℝ) (hf : Continuous f) (hg : Continuous g) : Continuous (g ∘ f)"
                    pr = "exact hg.comp hf"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('surekli_islem', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, f"cont_op_{sub}_{st}")

            elif aile == 9:
                # Klasik analiz teoremleri (Rolle / Ara Değer / Ortalama Değer — ifade modu)
                mod_k = "ifade"
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    sozel = "Kapalı [a, b] aralığında sürekli ve f(a) ≤ y ≤ f(b) koşulunu sağlayan bir f reel fonksiyonu için f(c) = y olacak bir c ∈ [a, b] vardır (Ara Değer Teoremi)."
                    klavye = "ara deger teoremi [a,b] surekli f(a)<=y<=f(b) => exists c in [a,b], f(c)=y"
                    karma = "Ara Değer Teoremi: $f$ $[a,b]$ üzerinde sürekli ve $f(a) \\le y \\le f(b)$ ise $\\exists c \\in [a,b],\\; f(c) = y$."
                    kod = f"theorem {thm_ad('ara_deger', self.sayac)} (f : ℝ → ℝ) (a b y : ℝ) (hab : a ≤ b) (hf : ContinuousOn f (Set.Icc a b)) (ha : f a ≤ y) (hb : y ≤ f b) :\n    ∃ c ∈ Set.Icc a b, f c = y := by\n  sorry"
                elif sub == 2:
                    sozel = "f fonksiyonu [a, b] aralığında sürekli, (a, b) aralığında türevlenebilir ve f(a) = f(b) ise f'(c) = 0 sağlayan bir c ∈ (a, b) vardır (Rolle Teoremi)."
                    klavye = "rolle teoremi [a,b] surekli f(a)=f(b) => exists c in (a,b), deriv f c = 0"
                    karma = "Rolle Teoremi: $a < b$, $f$ $[a,b]$'de sürekli, $f(a)=f(b)$ ise $\\exists c \\in (a,b),\\; f'(c) = 0$."
                    kod = f"theorem {thm_ad('rolle_teoremi', self.sayac)} (f : ℝ → ℝ) (a b : ℝ) (hab : a < b) (hf : ContinuousOn f (Set.Icc a b)) (hfab : f a = f b) :\n    ∃ c ∈ Set.Ioo a b, deriv f c = 0 := by\n  sorry"
                else:
                    sozel = "Her x reel sayısı için f'(x) = 0 olan türevlenebilir bir f fonksiyonu sabittir."
                    klavye = "her x icin deriv f x = 0 ve turevlenebilir ise f sabittir"
                    karma = "∀ $x \\in \\mathbb{R}$, $f'(x) = 0$ ve $f$ türevlenebilir ise $\\forall x, y,\\; f(x) = f(y)$."
                    kod = f"theorem {thm_ad('sifir_turev_sabit', self.sayac)} (f : ℝ → ℝ) (hf : Differentiable ℝ f) (hd : ∀ x, deriv f x = 0) (x y : ℝ) :\n    f x = f y := by\n  sorry"
                g, st = format_girdi(r, mod_k, sozel, klavye, karma)
                self.ekle(mod_k, "analiz", g, kod, st, f"klasik_analiz_{sub}_{st}")

            else:
                # Karesel fonksiyonun türevi HasDerivAt (c*x^2 -> 2*c*x)
                c = r.choice([1, 2, 3, 4, 5, -2, -3])
                x0 = r.choice(["x", "t", "a"])
                fx_l = f"{c} * x ^ 2" if c != 1 else "x ^ 2"
                fx_t = f"{c}x²" if c != 1 else "x²"
                sozel = f"f(x) = {fx_t} fonksiyonunun {x0} noktasındaki türevi {2*c}{x0} değerine eşittir."
                klavye = f"f(x)={fx_t} turevi {x0} noktasinda {2*c}{x0}"
                karma = f"$f(x) = {fx_t}$ için $f'({x0}) = {2*c}{x0}$ (`HasDerivAt`)."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                if mod == "ifade":
                    body = "sorry"
                else:
                    if c == 1:
                        body = f"simpa using (hasDerivAt_pow 2 {x0})"
                    else:
                        body = f"have h := (hasDerivAt_pow 2 {x0}).const_mul ({c} : ℝ)\n  convert h using 1\n  ring"
                kod = f"theorem {thm_ad('kare_turev', self.sayac)} ({x0} : ℝ) : HasDerivAt (fun x : ℝ => {fx_l}) ({2*c} * {x0}) {x0} := by\n  {body}"
                self.ekle(mod, "analiz", g, kod, st, f"deriv_sq_{c}_{x0}")

    # -------------------------------------------------------------------------
    # K8: LİNEER CEBİR & KARMAŞIK SAYILAR
    # -------------------------------------------------------------------------
    def uret_lineer_karmasik(self, hedef: int):
        r = self.rng
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 15:
            deneme += 1
            aile = r.randint(1, 8)
            mod = self._mod_sec(0.50)

            if aile == 1:
                z, w = r.choice([("z", "w"), ("u", "v"), ("z1", "z2")])
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"Her {z}, {w} karmaşık sayısı için ({z} + {w}) toplamının reel kısmı Re({z}) + Re({w}) olur."
                    klavye = f"{z} {w} karmasik Re({z}+{w}) = Re({z})+Re({w})"
                    karma = f"∀ {z}, {w} ∈ ℂ, $\\operatorname{{Re}}({z}+{w}) = \\operatorname{{Re}}({z}) + \\operatorname{{Re}}({w})$."
                    sig = f"({z} {w} : ℂ) : ({z} + {w}).re = {z}.re + {w}.re"
                    pr = "simp"
                elif sub == 2:
                    sozel = f"Her {z}, {w} karmaşık sayısı için ({z} + {w}) toplamının sanal kısmı Im({z}) + Im({w}) olur."
                    klavye = f"{z} {w} karmasik Im({z}+{w}) = Im({z})+Im({w})"
                    karma = f"∀ {z}, {w} ∈ ℂ, $\\operatorname{{Im}}({z}+{w}) = \\operatorname{{Im}}({z}) + \\operatorname{{Im}}({w})$."
                    sig = f"({z} {w} : ℂ) : ({z} + {w}).im = {z}.im + {w}.im"
                    pr = "simp"
                elif sub == 3:
                    sozel = f"Her {z}, {w} karmaşık sayısı için ({z}·{w}) çarpımının reel kısmı Re({z})Re({w}) - Im({z})Im({w}) olur."
                    klavye = f"{z} {w} karmasik Re({z}*{w}) = Re({z})Re({w}) - Im({z})Im({w})"
                    karma = f"∀ {z}, {w} ∈ ℂ, $\\operatorname{{Re}}({z}{w}) = \\operatorname{{Re}}({z})\\operatorname{{Re}}({w}) - \\operatorname{{Im}}({z})\\operatorname{{Im}}({w})$."
                    sig = f"({z} {w} : ℂ) : ({z} * {w}).re = {z}.re * {w}.re - {z}.im * {w}.im"
                    pr = "simp"
                else:
                    sozel = f"Her {z}, {w} karmaşık sayısı için ({z} + {w}) toplamının eşleniği eşleniklerin toplamına eşittir."
                    klavye = f"{z} {w} karmasik conj({z}+{w}) = conj({z}) + conj({w})"
                    karma = f"∀ {z}, {w} ∈ ℂ, $\\overline{{{z}+{w}}} = \\overline{{{z}}} + \\overline{{{w}}}$."
                    sig = f"({z} {w} : ℂ) : starRingEnd ℂ ({z} + {w}) = starRingEnd ℂ {z} + starRingEnd ℂ {w}"
                    pr = "simp"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('karmasik_ozellik', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"cplx_{sub}_{z}")

            elif aile == 2:
                # Karmaşık birim i kuvvetleri & normSq
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    sozel = "Sanal birim i'nin karesi -1'e eşittir."
                    klavye = "karmasik i^2 = -1"
                    karma = "$i^2 = -1$ (`Complex.I`)."
                    sig = ": Complex.I ^ 2 = -1"
                    pr = "exact Complex.I_sq"
                elif sub == 2:
                    z = r.choice(["z", "w", "u"])
                    sozel = f"Her {z} karmaşık sayısı için norm karesi (Complex.normSq {z}) sıfırdan büyük veya eşittir."
                    klavye = f"{z} karmasik normSq({z}) >= 0"
                    karma = f"∀ {z} ∈ ℂ, `0 ≤ Complex.normSq {z}`."
                    sig = f"({z} : ℂ) : 0 ≤ Complex.normSq {z}"
                    pr = f"exact Complex.normSq_nonneg {z}"
                else:
                    z, w = r.choice([("z", "w"), ("u", "v")])
                    sozel = f"Her {z}, {w} karmaşık sayısı için Complex.normSq ({z} · {w}) = Complex.normSq {z} · Complex.normSq {w} olur."
                    klavye = f"{z} {w} karmasik normSq({z}*{w}) = normSq({z})*normSq({w})"
                    karma = f"∀ {z}, {w} ∈ ℂ, $|{z}{w}|^2 = |{z}|^2 |{w}|^2$ (`Complex.normSq`)."
                    sig = f"({z} {w} : ℂ) : Complex.normSq ({z} * {w}) = Complex.normSq {z} * Complex.normSq {w}"
                    pr = "simp"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('karmasik_norm', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"cplx_n_{sub}_{st}")

            elif aile == 3:
                # Matris transpoz özellikleri
                A, B = r.choice([("A", "B"), ("M", "N"), ("P", "Q")])
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    sozel = f"İki n×n reel matris {A} ve {B} için ({A} + {B})ᵀ = {A}ᵀ + {B}ᵀ olur."
                    klavye = f"{A} {B} n x n matris ({A}+{B})^T = {A}^T + {B}^T"
                    karma = f"$({A} + {B})^T = {A}^T + {B}^T$."
                    sig = f"{{n : ℕ}} ({A} {B} : Matrix (Fin n) (Fin n) ℝ) : ({A} + {B}).transpose = {A}.transpose + {B}.transpose"
                    pr = "simp"
                elif sub == 2:
                    sozel = f"İki n×n reel matris {A} ve {B} için ({A} · {B})ᵀ = {B}ᵀ · {A}ᵀ olur."
                    klavye = f"{A} {B} matris ({A}*{B})^T = {B}^T * {A}^T"
                    karma = f"$({A}{B})^T = {B}^T {A}^T$."
                    sig = f"{{n : ℕ}} ({A} {B} : Matrix (Fin n) (Fin n) ℝ) : ({A} * {B}).transpose = {B}.transpose * {A}.transpose"
                    pr = "exact Matrix.transpose_mul _ _"
                else:
                    sozel = f"Her n×n reel matris {A} için transpozunun transpozu kendisine eşittir."
                    klavye = f"{A} matris ({A}^T)^T = {A}"
                    karma = f"$({A}^T)^T = {A}$."
                    sig = f"{{n : ℕ}} ({A} : Matrix (Fin n) (Fin n) ℝ) : {A}.transpose.transpose = {A}"
                    pr = "simp"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('matris_transpoz', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"mat_tr_{sub}_{A}")

            elif aile == 4:
                # Matris determinant ve iz özellikleri
                A, B = r.choice([("A", "B"), ("M", "N")])
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    sozel = f"İki n×n reel matris {A} ve {B} için det({A} · {B}) = det({A}) · det({B}) olur."
                    klavye = f"{A} {B} kare matris det({A}*{B}) = det({A})*det({B})"
                    karma = f"$\\det({A}{B}) = \\det({A}) \\det({B})$."
                    sig = f"{{n : ℕ}} ({A} {B} : Matrix (Fin n) (Fin n) ℝ) : ({A} * {B}).det = {A}.det * {B}.det"
                    pr = f"exact Matrix.det_mul {A} {B}"
                elif sub == 2:
                    sozel = f"Her n×n reel matris {A} için transpozunun determinantı kendi determinantına eşittir."
                    klavye = f"{A} matris det({A}^T) = det({A})"
                    karma = f"$\\det({A}^T) = \\det({A})$."
                    sig = f"{{n : ℕ}} ({A} : Matrix (Fin n) (Fin n) ℝ) : {A}.transpose.det = {A}.det"
                    pr = f"exact Matrix.det_transpose {A}"
                elif sub == 3:
                    sozel = f"İki n×n reel matris {A} ve {B} için iz({A} + {B}) = iz({A}) + iz({B}) olur."
                    klavye = f"{A} {B} matris trace({A}+{B}) = trace({A}) + trace({B})"
                    karma = f"$\\operatorname{{tr}}({A}+{B}) = \\operatorname{{tr}}({A}) + \\operatorname{{tr}}({B})$."
                    sig = f"{{n : ℕ}} ({A} {B} : Matrix (Fin n) (Fin n) ℝ) : ({A} + {B}).trace = {A}.trace + {B}.trace"
                    pr = "simp"
                else:
                    sozel = f"n×n birim matrisin determinantı 1'e eşittir."
                    klavye = "n x n birim matrisin determinanti 1dir"
                    karma = "$\\det(I_n) = 1$."
                    sig = "{n : ℕ} : (1 : Matrix (Fin n) (Fin n) ℝ).det = 1"
                    pr = "exact Matrix.det_one"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('matris_det_iz', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"mat_det_{sub}_{A}")

            elif aile == 5:
                # 2x2 somut matris determinantı
                a, b, c, d = r.randint(-5, 5), r.randint(-5, 5), r.randint(-5, 5), r.randint(-5, 5)
                det_v = a * d - b * c
                sozel = f"Satırları [{a}, {b}] ve [{c}, {d}] olan 2×2 reel matrisin determinantı {det_v} sayısına eşittir."
                klavye = f"2x2 matris [[{a},{b}],[{c},{d}]] determinanti = {det_v}"
                karma = f"$\\det \\begin{{pmatrix}} {a} & {b} \\\\ {c} & {d} \\end{{pmatrix}} = {det_v}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "simp [Matrix.det_fin_two]\n  norm_num"
                kod = f"theorem {thm_ad('matris_2x2_det', self.sayac)} : (!![({a} : ℝ), {b}; {c}, {d}]).det = {det_v} := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"det2x2_{a}_{b}_{c}_{d}")

            elif aile == 6:
                # Lineer dönüşüm (LinearMap) temel özellikleri
                sozel = r.choice([
                    "f : V →ₗ[ℝ] W doğrusal dönüşümü sıfır vektörünü sıfır vektörüne götürür.",
                    "f : V →ₗ[ℝ] W doğrusal dönüşümü için f(u + v) = f(u) + f(v) sağlanır.",
                    "f : V →ₗ[ℝ] W doğrusal dönüşümü ve c ∈ ℝ skalerı için f(c • v) = c • f(v) olur.",
                ])
                if "sıfır" in sozel:
                    sig = "{V W : Type*} [AddCommGroup V] [Module ℝ V] [AddCommGroup W] [Module ℝ W] (f : V →ₗ[ℝ] W) : f 0 = 0"
                    tag = "linmap_zero"
                elif "u + v" in sozel:
                    sig = "{V W : Type*} [AddCommGroup V] [Module ℝ V] [AddCommGroup W] [Module ℝ W] (f : V →ₗ[ℝ] W) (u v : V) : f (u + v) = f u + f v"
                    tag = "linmap_add"
                else:
                    sig = "{V W : Type*} [AddCommGroup V] [Module ℝ V] [AddCommGroup W] [Module ℝ W] (f : V →ₗ[ℝ] W) (c : ℝ) (v : V) : f (c • v) = c • f v"
                    tag = "linmap_smul"
                klavye = lower_tr(sozel).replace("dönüşümü", "donusumu")
                karma = f"Lineer cebir: {sozel}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "simp"
                kod = f"theorem {thm_ad('lineer_donusum', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"{tag}_{st}")

            elif aile == 7:
                # 2x2 iz hesabı
                a, b, c, d = r.randint(-7, 7), r.randint(-7, 7), r.randint(-7, 7), r.randint(-7, 7)
                tr_v = a + d
                sozel = f"Satırları [{a}, {b}] ve [{c}, {d}] olan 2×2 reel matrisin izi (trace) {tr_v} olur."
                klavye = f"2x2 matris [[{a},{b}],[{c},{d}]] izi = {tr_v}"
                karma = f"$\\operatorname{{tr}} \\begin{{pmatrix}} {a} & {b} \\\\ {c} & {d} \\end{{pmatrix}} = {tr_v}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "simp [Matrix.trace, Matrix.diag]\n  norm_num"
                kod = f"theorem {thm_ad('matris_2x2_iz', self.sayac)} : (!![({a} : ℝ), {b}; {c}, {d}]).trace = {tr_v} := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"tr2x2_{a}_{d}_{b}")

            else:
                # Karmaşık polinom özdeşliği (ring üzerinde ℂ)
                z, w = r.choice([("z", "w"), ("u", "v")])
                k = r.choice([1, 2, 3])
                sozel = f"Her {z}, {w} karmaşık sayısı için ({z} + {k}{w})({z} - {k}{w}) = {z}² - {k*k}{w}² özdeşliği sağlanır."
                klavye = f"{z} {w} karmasik ({z}+{k}{w})({z}-{k}{w}) = {z}^2 - {k*k}{w}^2"
                karma = f"∀ {z}, {w} ∈ ℂ, $({z}+{k}{w})({z}-{k}{w}) = {z}^2 - {k*k}{w}^2$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('karmasik_iki_kare', self.sayac)} ({z} {w} : ℂ) : ({z} + {k} * {w}) * ({z} - {k} * {w}) = {z} ^ 2 - {k*k} * {w} ^ 2 := by\n  {body}"
                self.ekle(mod, "lineer_karmasik", g, kod, st, f"cplx_sqdiff_{k}_{z}")

    # -------------------------------------------------------------------------
    # K9: SOYUT CEBİR (Grup, Halka, Homomorfizma)
    # -------------------------------------------------------------------------
    def uret_soyut_cebir(self, hedef: int):
        r = self.rng
        grup_ornek = [
            ("carpim_tersi", "Bir G grubunda her a, b elemanı için (a · b)⁻¹ = b⁻¹ · a⁻¹ olur.",
             "{G : Type*} [Group G] (a b : G) : (a * b)⁻¹ = b⁻¹ * a⁻¹", "group"),
            ("cift_ters", "Bir G grubunda her a elemanı için (a⁻¹)⁻¹ = a eşitliği sağlanır.",
             "{G : Type*} [Group G] (a : G) : (a⁻¹)⁻¹ = a", "group"),
            ("sol_kisaltma", "Bir G grubunda a · b = a · c ise b = c (sol kısaltma kuralı) geçerlidir.",
             "{G : Type*} [Group G] (a b c : G) (h : a * b = a * c) : b = c", "exact mul_left_cancel h"),
            ("sag_kisaltma", "Bir G grubunda b · a = c · a ise b = c (sağ kısaltma kuralı) geçerlidir.",
             "{G : Type*} [Group G] (a b c : G) (h : b * a = c * a) : b = c", "exact mul_right_cancel h"),
            ("ters_tek", "Bir G grubunda a · b = 1 ise b = a⁻¹ olur.",
             "{G : Type*} [Group G] (a b : G) (h : a * b = 1) : b = a⁻¹", "exact eq_inv_of_mul_eq_one_right h"),
            ("birim_ters", "Bir G grubunda etkisiz elemanın tersi kendisidir (1⁻¹ = 1).",
             "{G : Type*} [Group G] : (1 : G)⁻¹ = 1", "group"),
            ("degismeli_ters", "Değişmeli bir G grubunda (a · b)⁻¹ = a⁻¹ · b⁻¹ olur.",
             "{G : Type*} [CommGroup G] (a b : G) : (a * b)⁻¹ = a⁻¹ * b⁻¹", "exact mul_inv a b"),
            ("eslenik_carpim", "Bir G grubunda (g · a · g⁻¹) · (g · b · g⁻¹) = g · (a · b) · g⁻¹ sağlanır.",
             "{G : Type*} [Group G] (g a b : G) : (g * a * g⁻¹) * (g * b * g⁻¹) = g * (a * b) * g⁻¹", "group"),
            ("hom_birim", "f : G →* H grup homomorfizması etkisiz elemanı etkisiz elemana götürür (f 1 = 1).",
             "{G H : Type*} [Group G] [Group H] (f : G →* H) : f 1 = 1", "simp"),
            ("hom_ters", "f : G →* H grup homomorfizması için f(a⁻¹) = (f(a))⁻¹ sağlanır.",
             "{G H : Type*} [Group G] [Group H] (f : G →* H) (a : G) : f (a⁻¹) = (f a)⁻¹", "simp"),
            ("hom_carpim", "f : G →* H grup homomorfizması için f(a · b) = f(a) · f(b) olur.",
             "{G H : Type*} [Group G] [Group H] (f : G →* H) (a b : G) : f (a * b) = f a * f b", "simp"),
            ("halka_sifir", "Bir R halkasında her a elemanı için a · 0 = 0 olur.",
             "{R : Type*} [Ring R] (a : R) : a * 0 = 0", "simp"),
            ("halka_eksi_carpim", "Bir R halkasında (-a) · (-b) = a · b eşitliği doğrudur.",
             "{R : Type*} [Ring R] (a b : R) : (-a) * (-b) = a * b", "simp"),
            ("degismeli_halka_kare", "Değişmeli bir R halkasında (a + b)² = a² + 2ab + b² özdeşliği geçerlidir.",
             "{R : Type*} [CommRing R] (a b : R) : (a + b) ^ 2 = a ^ 2 + 2 * a * b + b ^ 2", "ring"),
            ("degismeli_halka_fark", "Değişmeli bir R halkasında (a - b)(a + b) = a² - b² olur.",
             "{R : Type*} [CommRing R] (a b : R) : (a - b) * (a + b) = a ^ 2 - b ^ 2", "ring"),
            ("halka_hom_bir", "f : R →+* S halka homomorfizması 1 elemanını 1 elemanına götürür.",
             "{R S : Type*} [Ring R] [Ring S] (f : R →+* S) : f 1 = 1", "simp"),
            ("altgrup_birim", "H bir G grubunun alt grubu ise etkisiz eleman 1 ∈ H olur.",
             "{G : Type*} [Group G] (H : Subgroup G) : (1 : G) ∈ H", "exact H.one_mem"),
            ("altgrup_kapali", "H bir G grubunun alt grubu ve a, b ∈ H ise a · b ∈ H olur.",
             "{G : Type*} [Group G] (H : Subgroup G) (a b : G) (ha : a ∈ H) (hb : b ∈ H) : a * b ∈ H", "exact H.mul_mem ha hb"),
            ("altgrup_ters", "H bir G grubunun alt grubu ve a ∈ H ise a⁻¹ ∈ H olur.",
             "{G : Type*} [Group G] (H : Subgroup G) (a : G) (ha : a ∈ H) : a⁻¹ ∈ H", "exact H.inv_mem ha"),
        ]
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 25:
            deneme += 1
            mod = self._mod_sec(0.55)
            sec = r.random()
            if sec < 0.25:
                ad, sozel, sig, pr = r.choice(grup_ornek)
                klavye = lower_tr(sozel).replace("homomorfizması", "homomorfizmasi").replace("değişmeli", "degismeli")
                karma = f"Soyut cebir: {sozel}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('soyut_' + ad, self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "soyut_cebir", g, kod, st, f"absalg_{ad}_{st}")
            elif sec < 0.65:
                # Değişmeli halka [CommRing R] parametrik özdeşlikler
                R_ad = r.choice(["R", "A", "S"])
                a, b = r.choice([("a", "b"), ("x", "y"), ("u", "v")])
                p = r.choice([1, 2, 3, 4])
                q = r.choice([-4, -3, -2, -1, 1, 2, 3, 4])
                lhs_l = f"({lean_terim_katsayi(p, a, True)}{lean_terim_katsayi(q, b, False)}) ^ 2"
                rhs_l = (
                    f"{lean_terim_katsayi(p*p, f'{a} ^ 2', True)}"
                    f"{lean_terim_katsayi(2*p*q, f'{a} * {b}', False)}"
                    f"{lean_terim_katsayi(q*q, f'{b} ^ 2', False)}"
                )
                lhs_t = f"({tr_katsayi(p, a, True)}{tr_katsayi(q, b, False)})²"
                rhs_t = f"{tr_katsayi(p*p, f'{a}²', True)}{tr_katsayi(2*p*q, f'{a}{b}', False)}{tr_katsayi(q*q, f'{b}²', False)}"
                sozel = f"Değişmeli bir {R_ad} halkasında her {a}, {b} elemanı için {lhs_t} = {rhs_t} özdeşliği geçerlidir."
                klavye = f"CommRing {R_ad}, {lhs_t} = {rhs_t}"
                karma = f"Değişmeli halka ${R_ad}$ içinde ${lhs_t} = {rhs_t}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('halka_kare', self.sayac)} {{{R_ad} : Type*}} [CommRing {R_ad}] ({a} {b} : {R_ad}) : {lhs_l} = {rhs_l} := by\n  {body}"
                self.ekle(mod, "soyut_cebir", g, kod, st, f"ring_sq_{R_ad}_{p}_{1 if q>0 else -1}")
            else:
                # Grup kuvvet / eşlenik / AddCommGroup parametrik özdeşlikler
                G_ad = r.choice(["G", "H", "K"])
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    k = r.randint(2, 7)
                    a, gvar = r.choice([("a", "g"), ("x", "h"), ("u", "t")])
                    sozel = f"Bir {G_ad} grubunda ({gvar} · {a} · {gvar}⁻¹)^{k} = {gvar} · {a}^{k} · {gvar}⁻¹ eşlenik kuvvet özdeşliği geçerlidir."
                    klavye = f"Group {G_ad}, ({gvar}*{a}*{gvar}⁻¹)^{k} = {gvar}*{a}^{k}*{gvar}⁻¹"
                    karma = f"${G_ad}$ grubunda $({gvar}{a}{gvar}^{{-1}})^{k} = {gvar}{a}^{k}{gvar}^{{-1}}$."
                    sig = f"{{{G_ad} : Type*}} [Group {G_ad}] ({gvar} {a} : {G_ad}) : ({gvar} * {a} * {gvar}⁻¹) ^ {k} = {gvar} * {a} ^ {k} * {gvar}⁻¹"
                    pr = "exact conj_pow"
                    tag = f"grp_conj_pow_{k}"
                elif sub == 2:
                    k = r.randint(2, 8)
                    a = r.choice(["a", "x", "g"])
                    sozel = f"Bir {G_ad} grubunda ({a}^{k})⁻¹ = ({a}⁻¹)^{k} olur."
                    klavye = f"Group {G_ad}, ({a}^{k})⁻¹ = ({a}⁻¹)^{k}"
                    karma = f"${G_ad}$ grubunda $({a}^{k})^{{-1}} = ({a}^{{-1}})^{k}$."
                    sig = f"{{{G_ad} : Type*}} [Group {G_ad}] ({a} : {G_ad}) : ({a} ^ {k})⁻¹ = ({a}⁻¹) ^ {k}"
                    pr = "group"
                    tag = f"grp_inv_pow_{k}"
                elif sub == 3:
                    k = r.randint(2, 7)
                    a = r.choice(["a", "x", "g"])
                    sozel = f"f : {G_ad} →* M grup homomorfizması için f({a}^{k}) = (f({a}))^{k} olur."
                    klavye = f"hom f : {G_ad} ->* M, f({a}^{k}) = (f {a})^{k}"
                    karma = f"$f : {G_ad} \\to^* M$ homomorfizması için $f({a}^{k}) = (f({a}))^{k}$."
                    sig = f"{{{G_ad} M : Type*}} [Group {G_ad}] [Group M] (f : {G_ad} →* M) ({a} : {G_ad}) : f ({a} ^ {k}) = (f {a}) ^ {k}"
                    pr = "simp"
                    tag = f"hom_pow_{k}"
                else:
                    p, q = r.randint(2, 6), r.randint(2, 6)
                    a = r.choice(["a", "x", "u"])
                    sozel = f"Bir {G_ad} grubunda {a}^{p} · {a}^{q} = {a}^{p+q} kuvvet kuralı sağlanır."
                    klavye = f"Group {G_ad}, {a}^{p} * {a}^{q} = {a}^{p+q}"
                    karma = f"${G_ad}$ grubunda ${a}^{p} \\cdot {a}^{q} = {a}^{{{p+q}}}$."
                    sig = f"{{{G_ad} : Type*}} [Group {G_ad}] ({a} : {G_ad}) : {a} ^ {p} * {a} ^ {q} = {a} ^ {p+q}"
                    pr = "group"
                    tag = f"grp_mul_pow_{p}_{q}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('grup_kuvvet', self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "soyut_cebir", g, kod, st, tag)

    # -------------------------------------------------------------------------
    # K10: KOMBİNATORİK & LİSTE
    # -------------------------------------------------------------------------
    def uret_kombinatorik_liste(self, hedef: int):
        r = self.rng
        liste_ornek = [
            ("ekleme_uzunluk", "İki l1, l2 listesinin birleşiminin uzunluğu uzunlukları toplamına eşittir.",
             "{α : Type*} (l1 l2 : List α) : (l1 ++ l2).length = l1.length + l2.length", "simp"),
            ("ters_uzunluk", "Bir l listesini ters çevirmek uzunluğunu değiştirmez.",
             "{α : Type*} (l : List α) : l.reverse.length = l.length", "simp"),
            ("cift_ters", "Bir l listesini iki kez ters çevirmek kendisini verir.",
             "{α : Type*} (l : List α) : l.reverse.reverse = l", "simp"),
            ("ekleme_ters", "(l1 ++ l2) birleşiminin tersi l2.reverse ++ l1.reverse olur.",
             "{α : Type*} (l1 l2 : List α) : (l1 ++ l2).reverse = l2.reverse ++ l1.reverse", "simp"),
            ("map_uzunluk", "Bir l listesine f fonksiyonu ile map uygulamak uzunluğunu değiştirmez.",
             "{α β : Type*} (f : α → β) (l : List α) : (l.map f).length = l.length", "simp"),
            ("bos_ekleme", "Bir l listesinin sonuna boş liste eklemek listeyi değiştirmez.",
             "{α : Type*} (l : List α) : l ++ [] = l", "simp"),
            ("ekleme_birlesme", "Üç listenin birleştirilmesi birleşmelidir: (l1 ++ l2) ++ l3 = l1 ++ (l2 ++ l3).",
             "{α : Type*} (l1 l2 l3 : List α) : (l1 ++ l2) ++ l3 = l1 ++ (l2 ++ l3)", "simp"),
            ("choose_sifir", "Her n doğal sayısı için C(n, 0) = 1 olur.",
             "(n : ℕ) : Nat.choose n 0 = 1", "simp"),
            ("choose_kendisi", "Her n doğal sayısı için C(n, n) = 1 olur.",
             "(n : ℕ) : Nat.choose n n = 1", "simp"),
            ("pascal", "Her n, k doğal sayısı için C(n+1, k+1) = C(n, k) + C(n, k+1) Pascal özdeşliği geçerlidir.",
             "(n k : ℕ) : Nat.choose (n + 1) (k + 1) = Nat.choose n k + Nat.choose n (k + 1)", "exact Nat.choose_succ_succ n k"),
            ("fakt_pozitif", "Her n doğal sayısı için n! > 0 sağlanır.",
             "(n : ℕ) : 0 < Nat.factorial n", "exact Nat.factorial_pos n"),
            ("fakt_succ", "Her n doğal sayısı için (n + 1)! = (n + 1) · n! olur.",
             "(n : ℕ) : Nat.factorial (n + 1) = (n + 1) * Nat.factorial n", "exact Nat.factorial_succ n"),
        ]
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 22:
            deneme += 1
            mod = self._mod_sec(0.55)
            sec = r.random()
            if sec < 0.22:
                ad, sozel, sig, pr = r.choice(liste_ornek)
                klavye = lower_tr(sozel).replace("uzunluğu", "uzunlugu")
                karma = f"Kombinatorik / Liste: {sozel}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else pr
                kod = f"theorem {thm_ad('komb_' + ad, self.sayac)} {sig} := by\n  {body}"
                self.ekle(mod, "kombinatorik_liste", g, kod, st, f"komb_{ad}_{st}")
            elif sec < 0.45:
                n = r.randint(2, 13)
                k = r.randint(0, n)
                val = math.comb(n, k)
                sozel = f"{n} elemanlı bir kümenin {k} elemanlı alt küme sayısı C({n}, {k}) = {val} olur."
                klavye = f"C({n}, {k}) = {val}"
                karma = f"$\\binom{{{n}}}{{{k}}} = {val}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "decide"
                kod = f"theorem {thm_ad('kombinasyon_deger', self.sayac)} : Nat.choose {n} {k} = {val} := by\n  {body}"
                self.ekle(mod, "kombinatorik_liste", g, kod, st, f"comb_val_{n % 5}_{k % 4}")
            elif sec < 0.58:
                n = r.randint(0, 9)
                val = math.factorial(n)
                sozel = f"{n} faktöriyel ({n}!) sayısı {val} değerine eşittir."
                klavye = f"{n}! = {val}"
                karma = f"${n}! = {val}$."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "decide"
                kod = f"theorem {thm_ad('faktoriyel_deger', self.sayac)} : Nat.factorial {n} = {val} := by\n  {body}"
                self.ekle(mod, "kombinatorik_liste", g, kod, st, f"fact_val_{n}")
            elif sec < 0.80:
                # Somut liste işlemleri: ters çevirme, uzunluk, eleman toplamı, map
                sub = r.choice([1, 2, 3])
                vals = [r.randint(1, 20) for _ in range(r.randint(3, 5))]
                lstr = "[" + ", ".join(str(v) for v in vals) + "]"
                if sub == 1:
                    rev = "[" + ", ".join(str(v) for v in reversed(vals)) + "]"
                    sozel = f"{lstr} doğal sayı listesinin tersi {rev} olur."
                    klavye = f"{lstr}.reverse = {rev}"
                    karma = f"Liste tersi: `{lstr}.reverse = {rev}`."
                    goal = f"({lstr} : List ℕ).reverse = {rev}"
                    tag = f"list_rev_{len(vals)}"
                elif sub == 2:
                    sval = sum(vals)
                    sozel = f"{lstr} doğal sayı listesinin elemanları toplamı {sval} sayısına eşittir."
                    klavye = f"{lstr}.sum = {sval}"
                    karma = f"Liste toplamı: `{lstr}.sum = {sval}`."
                    goal = f"({lstr} : List ℕ).sum = {sval}"
                    tag = f"list_sum_{len(vals)}"
                else:
                    k = r.randint(2, 5)
                    m = r.randint(1, 6)
                    mvals = "[" + ", ".join(str(k * v + m) for v in vals) + "]"
                    sozel = f"{lstr} listesinin her elemanına x ↦ {k}x + {m} fonksiyonu uygulanınca {mvals} elde edilir."
                    klavye = f"{lstr}.map (fun x => {k}*x+{m}) = {mvals}"
                    karma = f"`{lstr}.map (fun x => {k} * x + {m}) = {mvals}`."
                    goal = f"({lstr} : List ℕ).map (fun x => {k} * x + {m}) = {mvals}"
                    tag = f"list_map_{len(vals)}_{k}"
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "rfl"
                kod = f"theorem {thm_ad('liste_somut', self.sayac)} : {goal} := by\n  {body}"
                self.ekle(mod, "kombinatorik_liste", g, kod, st, tag)
            else:
                # Finset.card somut sonlu küme boyutu
                vals = sorted(r.sample(range(1, 40), r.randint(3, 6)))
                fstr = "{" + ", ".join(str(v) for v in vals) + "}"
                sozel = f"{fstr} sonlu doğal sayı kümesinin eleman sayısı {len(vals)} olur."
                klavye = f"({fstr} : Finset ℕ).card = {len(vals)}"
                karma = f"Sonlu küme kardinalitesi: `({fstr} : Finset ℕ).card = {len(vals)}`."
                g, st = format_girdi(r, mod, sozel, klavye, karma)
                body = "sorry" if mod == "ifade" else "decide"
                kod = f"theorem {thm_ad('finset_card', self.sayac)} : ({fstr} : Finset ℕ).card = {len(vals)} := by\n  {body}"
                self.ekle(mod, "kombinatorik_liste", g, kod, st, f"fcard_{len(vals)}")

    # -------------------------------------------------------------------------
    # K11: ONARIM (Bozuk Lean 4 / Lean 3 → Lean 4 / Yanlış Taktik)
    # -------------------------------------------------------------------------
    def uret_onarim(self, hedef: int):
        r = self.rng
        bas = len(self.kayitlar)
        deneme = 0
        while len(self.kayitlar) - bas < hedef and deneme < hedef * 20:
            deneme += 1
            tur = r.randint(1, 9)
            if tur == 1:
                # Lean 3 begin/end -> Lean 4 := by
                a, b = r.choice([("x", "y"), ("a", "b"), ("u", "v"), ("p", "q")])
                c = r.randint(1, 8)
                d = r.randint(1, 6)
                mod = self._mod_sec(0.55)
                bozuk = f"theorem t ({a} {b} : ℝ) : ({d} * {a} + {c} * {b}) ^ 2 = {d*d} * {a} ^ 2 + {2*c*d} * {a} * {b} + {c*c} * {b} ^ 2 :=\nbegin\n  {'sorry' if mod == 'ifade' else 'ring'}\nend"
                g = (
                    f"Şu eski Lean 3 kodunu geçerli Lean 4'e düzelt{' ve ispatla' if mod == 'ispat' else ''}:\n{bozuk}"
                )
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('onarim_lean3', self.sayac)} ({a} {b} : ℝ) : ({d} * {a} + {c} * {b}) ^ 2 = {d*d} * {a} ^ 2 + {2*c*d} * {a} * {b} + {c*c} * {b} ^ 2 := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_l3_{mod}_{c % 4}_{d % 3}")

            elif tur == 2:
                # Yanlış taktik: ring/omega yerine linarith / omega / positivity / nlinarith
                mod = "ispat"
                sub = r.choice([1, 2, 3, 4])
                if sub == 1:
                    k = r.randint(2, 11)
                    x0 = r.randint(-7, 9)
                    m = r.randint(-10, 12)
                    rhs = k * x0 + m
                    bozuk = f"theorem t (x : ℝ) (h : {k} * x{lean_sabit(m)} = {rhs}) : x = {x0} := by\n  ring"
                    g = f"Bu Lean 4 ispatındaki taktik hatasını düzelt ve kanıtla:\n{bozuk}"
                    kod = f"theorem {thm_ad('onarim_taktik_lin', self.sayac)} (x : ℝ) (h : {k} * x{lean_sabit(m)} = {rhs}) : x = {x0} := by\n  linarith"
                elif sub == 2:
                    m = r.choice([3, 4, 5, 6, 7, 8, 9, 10])
                    r0 = r.randint(0, m - 1)
                    k = r.randint(1, 5)
                    bozuk = f"theorem t (n : ℕ) (h : n % {m} = {r0}) : (n + {k * m}) % {m} = {r0} := by\n  ring"
                    g = f"Aşağıdaki Lean 4 ispatı derlenmiyor, doğru taktikle düzelt ve ispatla:\n{bozuk}"
                    kod = f"theorem {thm_ad('onarim_taktik_om', self.sayac)} (n : ℕ) (h : n % {m} = {r0}) : (n + {k * m}) % {m} = {r0} := by\n  omega"
                elif sub == 3:
                    c1, c2 = r.randint(1, 6), r.randint(1, 6)
                    c = r.randint(1, 20)
                    bozuk = f"theorem t (x y : ℝ) : 0 < {c1} * x ^ 2 + {c2} * y ^ 2 + {c} := by\n  ring"
                    g = f"Şu Lean 4 kanıtında yanlış taktik kullanılmış, düzeltip eksiksiz ispatla:\n{bozuk}"
                    kod = f"theorem {thm_ad('onarim_taktik_pos', self.sayac)} (x y : ℝ) : 0 < {c1} * x ^ 2 + {c2} * y ^ 2 + {c} := by\n  positivity"
                else:
                    m = r.randint(1, 7)
                    a, b = r.choice([("a", "b"), ("x", "y")])
                    bozuk = f"theorem t ({a} {b} : ℝ) : {2*m} * {a} * {b} ≤ {a} ^ 2 + {m*m} * {b} ^ 2 := by\n  linarith"
                    g = f"Bu eşitsizlik kanıtında lineer taktik yetmiyor; Lean 4 kodunu düzelt ve ispatla:\n{bozuk}"
                    kod = f"theorem {thm_ad('onarim_taktik_nlin', self.sayac)} ({a} {b} : ℝ) : {2*m} * {a} * {b} ≤ {a} ^ 2 + {m*m} * {b} ^ 2 := by\n  nlinarith [sq_nonneg ({a} - {m} * {b})]"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_tac_{sub}")

            elif tur == 3:
                # ASCII | yerine Unicode ∣ bölünebilme hatası
                k = r.randint(2, 12)
                m = r.randint(1, 15)
                mod = self._mod_sec(0.55)
                bozuk = f"theorem t (n : ℤ) : ({k} : ℤ) | {k} * n + {k * m} := by\n  sorry"
                g = f"Şu Lean 4 kodundaki bölünebilme sembolü hatasını onar{' ve eksiksiz ispatla' if mod == 'ispat' else ''}:\n{bozuk}"
                body = "sorry" if mod == "ifade" else f"exact ⟨n + {m}, by ring⟩"
                kod = f"theorem {thm_ad('onarim_bolunme', self.sayac)} (n : ℤ) : ({k} : ℤ) ∣ {k} * n + {k * m} := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_dvd_{mod}_{k % 5}")

            elif tur == 4:
                # Eski Finset `in` sözdizimi -> modern `∈`
                c = r.randint(1, 30)
                n = r.choice(["n", "m", "k"])
                mod = self._mod_sec(0.55)
                bozuk = f"theorem t ({n} : ℕ) : (∑ _i in Finset.range {n}, {c}) = {n} * {c} := by\n  {'sorry' if mod == 'ifade' else 'simp'}"
                g = f"Eski Mathlib toplam sözdizimini (in → ∈) modern Lean 4'e düzelt{' ve ispatla' if mod == 'ispat' else ''}:\n{bozuk}"
                body = "sorry" if mod == "ifade" else "simp"
                kod = f"theorem {thm_ad('onarim_toplam', self.sayac)} ({n} : ℕ) : (∑ _i ∈ Finset.range {n}, {c}) = {n} * {c} := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_sum_{mod}_{n}")

            elif tur == 5:
                # ℕ çıkarma hatası -> ℤ tipine düzeltme
                a, b = r.choice([("a", "b"), ("x", "y"), ("u", "v")])
                k = r.randint(1, 7)
                m = r.randint(1, 5)
                mod = self._mod_sec(0.55)
                bozuk = f"theorem t ({a} {b} : ℕ) : ({m} * {a} - {k} * {b}) ^ 2 = {m*m} * {a} ^ 2 - {2*m*k} * {a} * {b} + {k*k} * {b} ^ 2 := by\n  sorry"
                g = f"Doğal sayılarda çıkarma kırıldığı için şu Lean 4 teoremini tam sayılara (ℤ) düzelt{' ve ispatla' if mod == 'ispat' else ''}:\n{bozuk}"
                body = "sorry" if mod == "ifade" else "ring"
                kod = f"theorem {thm_ad('onarim_tip_z', self.sayac)} ({a} {b} : ℤ) : ({m} * {a} - {k} * {b}) ^ 2 = {m*m} * {a} ^ 2 - {2*m*k} * {a} * {b} + {k*k} * {b} ^ 2 := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_nat_sub_{mod}_{k % 4}")

            elif tur == 6:
                # Lean 3 küçük harfli real.sqrt / nat.prime / real.exp -> modern Mathlib4
                mod = self._mod_sec(0.55)
                sub = r.choice([1, 2, 3])
                if sub == 1:
                    p = r.choice(ASALLAR)
                    bozuk = f"theorem t : nat.prime {p} := by\n  sorry"
                    g = f"Eski küçük harfli Lean 3 adını modern Lean 4'e düzelt{' ve kanıtla' if mod == 'ispat' else ''}:\n{bozuk}"
                    body = "sorry" if mod == "ifade" else "norm_num"
                    kod = f"theorem {thm_ad('onarim_asal', self.sayac)} : Nat.Prime {p} := by\n  {body}"
                elif sub == 2:
                    x = r.choice(["x", "a", "t", "u"])
                    c = r.randint(1, 10)
                    bozuk = f"theorem t ({x} : ℝ) (hx : 0 ≤ {x}) : (real.sqrt ({x} + {c})) ^ 2 = {x} + {c} := by\n  sorry"
                    g = f"Eski Mathlib adını (real.sqrt → Real.sqrt) Lean 4'e düzelt{' ve ispatla' if mod == 'ispat' else ''}:\n{bozuk}"
                    body = "sorry" if mod == "ifade" else "exact Real.sq_sqrt (by linarith)"
                    kod = f"theorem {thm_ad('onarim_sqrt', self.sayac)} ({x} : ℝ) (hx : 0 ≤ {x}) : (Real.sqrt ({x} + {c})) ^ 2 = {x} + {c} := by\n  {body}"
                else:
                    x = r.choice(["x", "t", "a"])
                    k = r.randint(1, 9)
                    bozuk = f"theorem t ({x} : ℝ) : 0 < real.exp ({k} * {x}) := by\n  sorry"
                    g = f"Eski Lean 3 adını (real.exp → Real.exp) modern Lean 4'e onar{' ve kanıtla' if mod == 'ispat' else ''}:\n{bozuk}"
                    body = "sorry" if mod == "ifade" else f"exact Real.exp_pos ({k} * {x})"
                    kod = f"theorem {thm_ad('onarim_exp', self.sayac)} ({x} : ℝ) : 0 < Real.exp ({k} * {x}) := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_l3name_{mod}_{sub}")

            elif tur == 7:
                # Yanlış `import Mathlib` ve markdown fence temizleme + onarım
                mod = self._mod_sec(0.55)
                x = r.choice(["x", "y", "a"])
                c = r.randint(1, 15)
                k = r.randint(2, 6)
                bozuk = f"import Mathlib\ntheorem t ({x} : ℝ) : 0 < {k} * {x} ^ 2 + {c} := by\n  {'sorry' if mod == 'ifade' else 'ring'}"
                g = f"Şu koddaki gereksiz import satırını kaldırıp saf Lean 4 teoremine temizle{' ve kanıtla' if mod == 'ispat' else ''}:\n{bozuk}"
                body = "sorry" if mod == "ifade" else "positivity"
                kod = f"theorem {thm_ad('onarim_saf', self.sayac)} ({x} : ℝ) : 0 < {k} * {x} ^ 2 + {c} := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_imp_{mod}_{k}")

            elif tur == 8:
                # Eksik hipotez onarımı (sıfıra bölme hx : x ≠ 0)
                mod = self._mod_sec(0.55)
                x = r.choice(["x", "y", "a", "t"])
                k = r.randint(1, 9)
                bozuk = f"theorem t ({x} : ℝ) : ({k} * {x}) / {x} = {k} := by\n  sorry"
                g = f"Sıfıra bölme nedeniyle eksik kalan hipotezi ekleyerek şu Lean 4 teoremini düzelt{' ve ispatla' if mod == 'ispat' else ''}:\n{bozuk}"
                body = "sorry" if mod == "ifade" else "field_simp"
                kod = f"theorem {thm_ad('onarim_hipotez', self.sayac)} ({x} : ℝ) (hx : {x} ≠ 0) : ({k} * {x}) / {x} = {k} := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_hyp_{mod}_{k % 4}")

            else:
                # Yanlış lambda (λ x, ...) -> modern (fun x => ...)
                mod = self._mod_sec(0.55)
                a = r.randint(1, 8)
                b = r.randint(-9, 9)
                fx_l = f"{a} * x{lean_sabit(b)}"
                bozuk = f"theorem t : Continuous (λ x : ℝ, {fx_l}) := by\n  {'sorry' if mod == 'ifade' else 'fun_prop'}"
                g = f"Eski lambda sözdizimini (λ x, ...) modern Lean 4'e (fun x => ...) çevir{' ve ispatla' if mod == 'ispat' else ''}:\n{bozuk}"
                body = "sorry" if mod == "ifade" else "fun_prop"
                kod = f"theorem {thm_ad('onarim_lambda', self.sayac)} : Continuous (fun x : ℝ => {fx_l}) := by\n  {body}"
                self.ekle(mod, "onarim", g, kod, "onarim", f"fix_lam_{mod}_{a % 4}")


def uret_hepsi(seed: int = 42, olcek: float = 1.0) -> list[dict]:
    u = Ureteci(seed=seed)
    plan = [
        ("cebir", int(2800 * olcek)),
        ("esitsizlik", int(1900 * olcek)),
        ("sayi_teorisi", int(1800 * olcek)),
        ("mantik", int(650 * olcek)),
        ("kume_fonksiyon", int(850 * olcek)),
        ("dizi_toplam", int(900 * olcek)),
        ("analiz", int(1100 * olcek)),
        ("lineer_karmasik", int(1050 * olcek)),
        ("soyut_cebir", int(450 * olcek)),
        ("kombinatorik_liste", int(550 * olcek)),
        ("onarim", int(850 * olcek)),
    ]
    for kat, n in plan:
        getattr(u, f"uret_{kat}")(n)
    return u.kayitlar


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--olcek", type=float, default=1.0)
    ap.add_argument("--out", default="data/raw/ast_uretilen.jsonl")
    args = ap.parse_args()

    kayitlar = uret_hepsi(seed=args.seed, olcek=args.olcek)
    out_yol = Path(args.out)
    out_yol.parent.mkdir(parents=True, exist_ok=True)
    with open(out_yol, "w", encoding="utf-8", newline="\n") as f:
        for r in kayitlar:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    from collections import Counter
    modlar = Counter(r["mod"] for r in kayitlar)
    katlar = Counter(r["kategori"] for r in kayitlar)
    yhs = len({r["yapi_hash"] for r in kayitlar})
    print(f"[ast] toplam={len(kayitlar)} | mod={dict(modlar)} | yapi_hash={yhs}")
    print(f"[ast] kategori={dict(katlar)}")


if __name__ == "__main__":
    main()
