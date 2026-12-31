"""Megazeka-Lean veri, doğrulayıcı ve BEq+ birim testleri."""
import sys
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "src"))

from ast_uret import uret_hepsi  # noqa: E402
from lean_derle import beq_toplu_kontrol, lean_hazir_mi, lean_toplu_derle, yapi_denetle  # noqa: E402
from olc import dongu_var_mi, norm_exact, token_f1  # noqa: E402
from ortak import GECERLI_KATEGORILER, GECERLI_STILLER, mesajlar, sistem_metni  # noqa: E402


def test_ortak_mesajlar():
    m1 = mesajlar("x^2 >= 0", mod="ifade", yonerge=True, cevap="theorem t (x : ℝ) : 0 ≤ x ^ 2 := by sorry")
    assert [x["role"] for x in m1] == ["system", "user", "assistant"]
    m2 = mesajlar("x^2 >= 0 ispatla", mod="ispat", yonerge=False)
    assert [x["role"] for x in m2] == ["user"]
    assert sistem_metni("ifade", yonerge=False) is None
    with pytest.raises(ValueError):
        sistem_metni("gecersiz")


def test_yapi_denetle_temiz_ve_hatali():
    assert yapi_denetle("theorem t (x : ℝ) : 0 ≤ x ^ 2 := by\n  sorry", "ifade") == []
    assert yapi_denetle("theorem t (x : ℝ) : 0 ≤ x ^ 2 := by\n  positivity", "ispat") == []
    assert "import_yasak" in yapi_denetle("import Mathlib\ntheorem t : True := by trivial", "ispat")
    assert "markdown_fence" in yapi_denetle("```lean\ntheorem t : True := by trivial\n```", "ispat")
    assert "sohbet_oneki" in yapi_denetle("İşte kod:\ntheorem t : True := by trivial", "ispat")
    assert "ifade_modunda_sorry_eksik" in yapi_denetle("theorem t : True := by trivial", "ifade")
    assert any("sorry" in e for e in yapi_denetle("theorem t : True := by sorry", "ispat"))
    assert any("admit" in e for e in yapi_denetle("theorem t : True := by admit", "ispat"))


def test_olc_metrikler():
    a = "theorem foo (x : ℝ) : 0 ≤ x ^ 2 := by positivity"
    b = "theorem bar (x : ℝ) : 0 ≤ x ^ 2 := by positivity"
    assert norm_exact(a, b)
    assert token_f1(a, b) > 0.85
    assert not dongu_var_mi(a)
    assert dongu_var_mi("abc def ghi jkl mno pqr stu " * 10)


def test_ast_uret_kucuk_olcek():
    kayitlar = uret_hepsi(seed=123, olcek=0.05)
    assert len(kayitlar) >= 400
    for r in kayitlar:
        assert r["mod"] in ("ifade", "ispat")
        assert r["kategori"] in GECERLI_KATEGORILER
        assert r["stil"] in GECERLI_STILLER
        assert yapi_denetle(r["cikti"], r["mod"]) == [], f"{r['id']}: {r['cikti']}"


@pytest.mark.skipif(not lean_hazir_mi(), reason="Yerel Lean 4 + Mathlib4 kurulu değil")
def test_gercek_lean4_ve_beq():
    ornekler = [
        {"id": "ok_ifade", "mod": "ifade", "girdi": "x^2>=0", "cikti": "theorem t1 (x : ℝ) : 0 ≤ x ^ 2 := by\n  sorry"},
        {"id": "ok_ispat", "mod": "ispat", "girdi": "x^2>=0 ispatla", "cikti": "theorem t2 (x : ℝ) : 0 ≤ x ^ 2 := by\n  positivity"},
        {"id": "bad_ispat", "mod": "ispat", "girdi": "yanlis", "cikti": "theorem t3 (x : ℝ) : x ^ 2 < 0 := by\n  positivity"},
        {"id": "bad_sorry", "mod": "ispat", "girdi": "sorry", "cikti": "theorem t4 (x : ℝ) : 0 ≤ x ^ 2 := by\n  sorry"},
    ]
    son = {x["id"]: x for x in lean_toplu_derle(ornekler, workers=1, chunk_size=4)}
    assert son["ok_ifade"]["ok"] is True
    assert son["ok_ispat"]["ok"] is True
    assert son["bad_ispat"]["ok"] is False
    assert son["bad_sorry"]["ok"] is False

    beq = beq_toplu_kontrol([
        ("esit", "theorem p (a : ℝ) : a ^ 2 ≥ 0 := by sorry", "theorem g (x : ℝ) : 0 ≤ x ^ 2 := by sorry"),
        ("farkli", "theorem p (a : ℝ) : 0 < a ^ 2 := by sorry", "theorem g (x : ℝ) : 0 ≤ x ^ 2 := by sorry"),
    ], workers=1)
    assert beq["esit"] is True
    assert beq["farkli"] is False


def test_islenmis_veri_ve_sizinti():
    import hashlib
    import json
    from denetle import norm_lean, norm_metin, oku_jsonl
    from lean_derle import satir_al

    kor_p = KOK / "eval" / "kor_test.jsonl"
    sha_p = KOK / "eval" / "kor_test.sha256"
    tr_p = KOK / "data" / "processed" / "train.jsonl"
    va_p = KOK / "data" / "processed" / "val.jsonl"
    te_p = KOK / "data" / "processed" / "test.jsonl"
    if not (kor_p.is_file() and tr_p.is_file()):
        pytest.skip("İşlenmiş veri henüz üretilmedi")

    beklenen_sha = sha_p.read_text(encoding="utf-8").split()[0]
    assert hashlib.sha256(kor_p.read_bytes()).hexdigest() == beklenen_sha

    kor = oku_jsonl(kor_p)
    tr = oku_jsonl(tr_p)
    va = oku_jsonl(va_p)
    te = oku_jsonl(te_p)
    assert len(kor) == 200
    assert len(va) == 600
    assert len(te) == 600
    assert len(tr) >= 12000

    # Çıplak dağılım hem ifade hem ispatta anlamlı olmalı
    tr_cip_if = sum(1 for x in tr if x["meta"]["ciplak"] and x["meta"]["mod"] == "ifade")
    tr_cip_is = sum(1 for x in tr if x["meta"]["ciplak"] and x["meta"]["mod"] == "ispat")
    assert tr_cip_if >= 800 and tr_cip_is >= 800

    # 0 sızıntı (girdi, çıktı, yapi_hash)
    def kumeler(liste):
        gs, cs, ys = set(), set(), set()
        for r in liste:
            _, mod, g, c = satir_al(r)
            assert yapi_denetle(c, mod) == []
            gs.add(norm_metin(g))
            cs.add(norm_lean(c))
            yh = r.get("yapi_hash") or r.get("meta", {}).get("yapi_hash")
            if yh:
                ys.add(yh)
        return gs, cs, ys

    kg, kc, _ = kumeler(kor)
    tg, tc, ty = kumeler(tr)
    vg, vc, vy = kumeler(va)
    eg, ec, ey = kumeler(te)
    for a, b in [(tg, kg), (tc, kc), (tg, vg), (tc, vc), (ty, vy), (tg, eg), (tc, ec), (ty, ey), (vg, eg), (vc, ec), (vy, ey)]:
        assert len(a & b) == 0

