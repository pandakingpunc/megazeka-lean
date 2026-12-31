"""Megazeka-Lean veri denetleyicisi: gerçek Lean 4 + Mathlib4 derlemesi + sızıntı/kopya + istatistik.

Kullanım:
  .venv\\Scripts\\python.exe src/denetle.py data/raw/dogal_p01.jsonl
  .venv\\Scripts\\python.exe src/denetle.py data/processed/train.jsonl --kor eval/kor_test.jsonl --val data/processed/val.jsonl --test data/processed/test.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "src"))

from lean_derle import lean_toplu_derle, satir_al, yapi_denetle  # noqa: E402

TR_LOWER_MAP = str.maketrans({"I": "ı", "İ": "i"})


def lower_tr(s: str) -> str:
    return s.translate(TR_LOWER_MAP).lower()


def norm_metin(s: str) -> str:
    s = lower_tr(s)
    return re.sub(r"\s+", " ", s).strip()


def norm_lean(s: str) -> str:
    # Teorem adını soyup gövde/tip odaklı normalize et
    s = re.sub(r"^\s*(?:theorem|lemma)\s+[A-Za-z_][A-Za-z0-9_']*", "theorem _T", s.strip(), count=1)
    return re.sub(r"\s+", " ", s).strip()


def ngrams(s: str, n: int = 5) -> set[str]:
    toks = re.findall(r"[a-zçğıöşü0-9_]+", lower_tr(s))
    if len(toks) < n:
        return {" ".join(toks)} if toks else set()
    return {" ".join(toks[i : i + n]) for i in range(len(toks) - n + 1)}


def sha_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def oku_jsonl(yol: Path) -> list[dict]:
    out = []
    with open(yol, encoding="utf-8-sig") as f:
        for i, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"{yol}:{i} gecersiz JSON: {e}") from e
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dosya", help="Denetlenecek JSONL")
    ap.add_argument("--kor", default=None, help="Kör test JSONL (sızıntı kontrolü)")
    ap.add_argument("--val", default=None, help="Val JSONL (sızıntı kontrolü)")
    ap.add_argument("--test", default=None, help="Test JSONL (sızıntı kontrolü)")
    ap.add_argument("--rapor", default=None, help="JSON rapor çıktı yolu")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--chunk-size", type=int, default=100)
    ap.add_argument("--sadece-yapi", action="store_true", help="Yalnız statik/yapı kontrolü (Lean çağrısı yok)")
    args = ap.parse_args()

    ana_yol = Path(args.dosya)
    kayitlar = oku_jsonl(ana_yol)

    if args.sadece_yapi:
        sonuclar = []
        for r in kayitlar:
            rid, mod, _, c = satir_al(r)
            errs = yapi_denetle(c, mod)
            sonuclar.append({"id": rid, "ok": not errs, "errors": errs})
    else:
        sonuclar = lean_toplu_derle(kayitlar, workers=args.workers, chunk_size=args.chunk_size, verbose=True)

    hatalilar = [s for s in sonuclar if not s["ok"]]

    modlar = Counter()
    kategoriler = Counter()
    stiller = Counter()
    kaynaklar = Counter()
    ciplak = 0
    girdi_set = set()
    cikti_set = set()
    ic_kopya_girdi = 0
    ic_kopya_cikti = 0
    uzunluklar = []

    for r in kayitlar:
        _, mod, g, c = satir_al(r)
        meta = r.get("meta", {})
        modlar[mod] += 1
        kategoriler[r.get("kategori") or meta.get("kategori", "?")] += 1
        stiller[r.get("stil") or meta.get("stil", "?")] += 1
        kaynaklar[r.get("kaynak") or meta.get("kaynak", "?")] += 1
        if "messages" in r and not any(m["role"] == "system" for m in r["messages"]):
            ciplak += 1
        ng = norm_metin(g)
        nc = norm_lean(c)
        if ng in girdi_set:
            ic_kopya_girdi += 1
        girdi_set.add(ng)
        if nc in cikti_set:
            ic_kopya_cikti += 1
        cikti_set.add(nc)
        uzunluklar.append(len(g) + len(c))

    sizinti = {}
    for ad, yol_str in (("kor", args.kor), ("val", args.val), ("test", args.test)):
        if not yol_str:
            continue
        karsi = oku_jsonl(Path(yol_str))
        k_girdi = set()
        k_cikti = set()
        k_yapi = set()
        for kr in karsi:
            _, _, kg, kc = satir_al(kr)
            k_girdi.add(norm_metin(kg))
            k_cikti.add(norm_lean(kc))
            yh = kr.get("yapi_hash") or kr.get("meta", {}).get("yapi_hash")
            if yh:
                k_yapi.add(yh)
        ana_yapi = {
            r.get("yapi_hash") or r.get("meta", {}).get("yapi_hash")
            for r in kayitlar
            if (r.get("yapi_hash") or r.get("meta", {}).get("yapi_hash"))
        }
        sizinti[ad] = {
            "karsi_sayi": len(karsi),
            "birebir_girdi_cakisma": len(girdi_set & k_girdi),
            "birebir_cikti_cakisma": len(cikti_set & k_cikti),
            "yapi_hash_cakisma": len(ana_yapi & k_yapi),
        }

    uzunluklar.sort()
    ozet = {
        "dosya": str(ana_yol),
        "toplam": len(kayitlar),
        "lean_gecen": len(kayitlar) - len(hatalilar),
        "lean_hatali": len(hatalilar),
        "modlar": dict(modlar),
        "kategoriler": dict(kategoriler),
        "stiller": dict(stiller),
        "kaynaklar": dict(kaynaklar),
        "ciplak_ornek": ciplak,
        "ic_kopya_girdi": ic_kopya_girdi,
        "ic_kopya_cikti": ic_kopya_cikti,
        "karakter_p50": uzunluklar[len(uzunluklar) // 2] if uzunluklar else 0,
        "karakter_p95": uzunluklar[int(len(uzunluklar) * 0.95)] if uzunluklar else 0,
        "karakter_max": uzunluklar[-1] if uzunluklar else 0,
        "sizinti": sizinti,
        "ilk_hatalar": hatalilar[:20],
    }

    if args.rapor:
        Path(args.rapor).write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({k: v for k, v in ozet.items() if k != "ilk_hatalar"}, ensure_ascii=False, indent=2))
    if hatalilar:
        print(f"\n[HATA] {len(hatalilar)} satır Lean 4 / yapı kontrolünden geçemedi (ilk 10):")
        for h in hatalilar[:10]:
            print(f"  {h['id']}: {'; '.join(h['errors'])}")
        sys.exit(1)
    for ad, s in sizinti.items():
        if s["birebir_girdi_cakisma"] > 0 or s["birebir_cikti_cakisma"] > 0 or s["yapi_hash_cakisma"] > 0:
            print(f"\n[SIZINTI HATASI] {ad}: {s}")
            sys.exit(2)
    print("\n[TEMIZ] Tüm kontroller geçti.")


if __name__ == "__main__":
    main()
