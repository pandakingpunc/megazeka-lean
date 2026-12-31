"""Megazeka-Lean 5-metrikli değerlendirme aracı.

Metrikler:
  1. Lean 4 Derleme Geçerliliği (%): Gerçek Lean 4 (v4.37.1) + Mathlib4 çekirdeği
     (`ifade` modunda 0 hata; `ispat` modunda 0 hata + 0 sorry/admit/axiom)
  2. Anlamsal Eşdeğerlik — BEq+ (%): Derlenen tahmin ile referans teoremin
     gerçek Lean 4 çekirdeğinde hafif taktiklerle çift yönlü denkliği (P_pred ↔ P_gold)
  3. Normalize Token F1 & Exact Match (%): Lean 4 sözdizimine özel tokenizer
  4. Saf Çıktı Disiplini (%): import Mathlib, markdown fence, sohbet öneki yok + mod uyumu
  5. Döngü / Kesilme Oranı (%): tekrar döngüsü veya aşırı taşma yok

Kullanım:
  .venv\\Scripts\\python.exe src/olc.py --kume eval/kor_test.jsonl --tahmin reports/tahmin-v1-kor.jsonl --rapor reports/olcum-v1-kor.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "src"))

from lean_derle import beq_toplu_kontrol, lean_hazir_mi, lean_toplu_derle, yapi_denetle  # noqa: E402


def lean_tokenize(s: str) -> list[str]:
    return re.findall(r":=|->|→|↔|∀|∃|≤|≥|≠|∣|∧|∨|¬|∈|∉|⊆|∪|∩|∑|∏|[A-Za-z_][A-Za-z0-9_'.]*|[0-9]+(?:\.[0-9]+)?|[^\s]", s)


def token_f1(pred: str, ref: str) -> float:
    pt = lean_tokenize(pred)
    rt = lean_tokenize(ref)
    if not pt and not rt:
        return 1.0
    if not pt or not rt:
        return 0.0
    pc, rc = Counter(pt), Counter(rt)
    ortak = sum((pc & rc).values())
    if ortak == 0:
        return 0.0
    p = ortak / len(pt)
    r = ortak / len(rt)
    return 2 * p * r / (p + r)


def norm_exact(a: str, b: str) -> bool:
    na = re.sub(r"^\s*(?:theorem|lemma)\s+[A-Za-z_][A-Za-z0-9_']*", "theorem _T", a.strip(), count=1)
    nb = re.sub(r"^\s*(?:theorem|lemma)\s+[A-Za-z_][A-Za-z0-9_']*", "theorem _T", b.strip(), count=1)
    return re.sub(r"\s+", "", na) == re.sub(r"\s+", "", nb)


def dongu_var_mi(s: str) -> bool:
    if len(s) > 3500:
        return True
    if re.search(r"(.{20,120})\1{3,}", s, flags=re.S):
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kume", required=True)
    ap.add_argument("--tahmin", required=True)
    ap.add_argument("--rapor", default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--beq-yok", action="store_true", help="BEq+ anlamsal denklik testini atla")
    args = ap.parse_args()

    kume = [json.loads(s) for s in open(args.kume, encoding="utf-8-sig") if s.strip()]
    tahminler = {}
    for s in open(args.tahmin, encoding="utf-8-sig"):
        if s.strip():
            r = json.loads(s)
            tahminler[str(r["id"])] = r["cikti"]

    lean_girdi = []
    satir_bilgi = []
    for k in kume:
        kid = str(k.get("id"))
        mod = k.get("mod") or k.get("meta", {}).get("mod", "ifade")
        kat = k.get("kategori") or k.get("meta", {}).get("kategori", "?")
        ciplak = bool(k.get("ciplak", k.get("meta", {}).get("ciplak", False)))
        if "girdi" in k and "cikti" in k:
            girdi, ref = k["girdi"], k["cikti"]
        else:
            girdi = next(m["content"] for m in k["messages"] if m["role"] == "user")
            ref = next(m["content"] for m in k["messages"] if m["role"] == "assistant")
        pred = tahminler.get(kid, "")
        lean_girdi.append({"id": kid, "mod": mod, "girdi": girdi, "cikti": pred})
        satir_bilgi.append((kid, mod, kat, ciplak, girdi, ref, pred))

    lean_aktif = lean_hazir_mi()
    lean_sonuc = {}
    if lean_aktif:
        for res in lean_toplu_derle(lean_girdi, workers=args.workers, chunk_size=50, verbose=True):
            lean_sonuc[str(res["id"])] = (bool(res["ok"]), res.get("errors", []))

    beq_sonuc: dict[str, bool | None] = {}
    if lean_aktif and not args.beq_yok:
        beq_cift = [
            (kid, pred, ref)
            for kid, _, _, _, _, ref, pred in satir_bilgi
            if lean_sonuc.get(kid, (False, []))[0]
        ]
        if beq_cift:
            beq_sonuc = beq_toplu_kontrol(beq_cift, workers=args.workers)

    genel = defaultdict(list)
    by_mod = defaultdict(lambda: defaultdict(list))
    by_kat = defaultdict(lambda: defaultdict(list))
    by_ciplak = defaultdict(lambda: defaultdict(list))
    hatalar = []

    for kid, mod, kat, ciplak, girdi, ref, pred in satir_bilgi:
        f1 = token_f1(pred, ref)
        em = 1.0 if norm_exact(pred, ref) else 0.0
        dis_hatalar = yapi_denetle(pred, mod)
        dis = 1.0 if not dis_hatalar else 0.0
        dng = 1.0 if dongu_var_mi(pred) else 0.0
        l_ok, l_errs = lean_sonuc[kid] if lean_aktif else (dis == 1.0, dis_hatalar)
        gecerli = 1.0 if l_ok else 0.0
        beq = beq_sonuc.get(kid) if l_ok else (False if lean_aktif and not args.beq_yok else None)

        for kova in (genel, by_mod[mod], by_kat[kat], by_ciplak["ciplak" if ciplak else "yonergeli"]):
            kova["gecerli"].append(gecerli)
            kova["f1"].append(f1)
            kova["em"].append(em)
            kova["disiplin"].append(dis)
            kova["dongu"].append(dng)
            if beq is not None:
                kova["beq"].append(1.0 if beq else 0.0)

        if not l_ok or (beq is False):
            hatalar.append(
                {
                    "id": kid,
                    "mod": mod,
                    "kategori": kat,
                    "ciplak": ciplak,
                    "gecerli": l_ok,
                    "beq": beq,
                    "f1": round(f1, 4),
                    "lean_hatalar": l_errs[:2],
                    "girdi": girdi[:140],
                    "ref": ref[:180],
                    "pred": pred[:180],
                }
            )

    def ozetle(d):
        n = len(d["f1"])
        out = {
            "n": n,
            "lean_gecerlilik_pct": round(100 * sum(d["gecerli"]) / n, 2) if n else 0.0,
            "token_f1_pct": round(100 * sum(d["f1"]) / n, 2) if n else 0.0,
            "exact_match_pct": round(100 * sum(d["em"]) / n, 2) if n else 0.0,
            "saf_disiplin_pct": round(100 * sum(d["disiplin"]) / n, 2) if n else 0.0,
            "dongu_pct": round(100 * sum(d["dongu"]) / n, 2) if n else 0.0,
        }
        if d["beq"]:
            out["beq_esdeger_pct"] = round(100 * sum(d["beq"]) / len(d["beq"]), 2)
            out["beq_n"] = len(d["beq"])
        return out

    rapor = {
        "kume": args.kume,
        "tahmin": args.tahmin,
        "lean_aktif": lean_aktif,
        "genel": ozetle(genel),
        "mod": {k: ozetle(v) for k, v in sorted(by_mod.items())},
        "ciplak": {k: ozetle(v) for k, v in sorted(by_ciplak.items())},
        "kategori": {k: ozetle(v) for k, v in sorted(by_kat.items())},
        "ornek_hatalar": hatalar[:30],
    }

    if args.rapor:
        Path(args.rapor).parent.mkdir(parents=True, exist_ok=True)
        Path(args.rapor).write_text(json.dumps(rapor, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({k: v for k, v in rapor.items() if k != "ornek_hatalar"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
