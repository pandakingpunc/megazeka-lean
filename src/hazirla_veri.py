"""Megazeka-Lean veri birleştirme, gerçek Lean 4 + Mathlib4 doğrulama, sızıntı duvarı ve tabakalı bölünme.

Tüm data/raw/*.jsonl dosyalarını okur, gerçek Lean 4 (v4.37.1) + Mathlib4 çekirdeğinden geçirir,
eval/kor_test.jsonl'ye karşı 3 katmanlı sızıntı duvarı uygular, yapi_hash gruplarını
parçalamadan train / val / test bölünmesini yapar ve ChatML messages formatında
data/processed/ altına yazar.

Kullanım:
  .venv\\Scripts\\python.exe src/hazirla_veri.py --val 600 --test 600 --seed 42 --workers 4
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "src"))

from denetle import ngrams, norm_lean, norm_metin, oku_jsonl  # noqa: E402
from lean_derle import lean_toplu_derle, satir_al  # noqa: E402
from ortak import mesajlar  # noqa: E402


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def otomatik_yapi_hash(rec: dict) -> str:
    yh = rec.get("yapi_hash")
    if yh:
        return str(yh)
    c = norm_lean(rec["cikti"])
    soyut = re.sub(r"\d+(?:\.\d+)?", "N", c)
    return "nat_" + hashlib.sha256(
        (rec["mod"] + "|" + rec["kategori"] + "|" + soyut).encode("utf-8")
    ).hexdigest()[:12]


def yaz_jsonl(yol: Path, satirlar: list[dict]):
    yol.parent.mkdir(parents=True, exist_ok=True)
    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        for r in satirlar:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", default="data/raw")
    ap.add_argument("--kor", default="eval/kor_test.jsonl")
    ap.add_argument("--out-dir", default="data/processed")
    ap.add_argument("--val", type=int, default=600)
    ap.add_argument("--test", type=int, default=600)
    ap.add_argument("--ciplak-oran", type=float, default=0.22)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--chunk-size", type=int, default=100)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    raw_dir = KOK / args.raw_dir
    kor_yol = KOK / args.kor
    out_dir = KOK / args.out_dir

    # 1) Kör test duvarı (gerçek Lean 4 + Mathlib4 ile %100 geçmeli)
    print("[1/5] Kör test gerçek Lean 4 + Mathlib4 doğrulaması...", flush=True)
    kor_kayitlar = oku_jsonl(kor_yol)
    kor_lean = lean_toplu_derle(kor_kayitlar, workers=args.workers, chunk_size=50, verbose=True)
    kor_hatali = [s for s in kor_lean if not s["ok"]]
    if kor_hatali:
        sys.exit(f"HATA: kor_test içinde {len(kor_hatali)} geçersiz örnek var: {kor_hatali[:5]}")

    kor_girdi = set()
    kor_cikti = set()
    kor_ng_girdi = []
    for kr in kor_kayitlar:
        _, _, kg, kc = satir_al(kr)
        kor_girdi.add(norm_metin(kg))
        kor_cikti.add(norm_lean(kc))
        ng_g = ngrams(kg, 5)
        if len(ng_g) >= 3:
            kor_ng_girdi.append(ng_g)

    # 2) Ham dosyaları oku (dogal_ dosyalar AST'den önce -> kopyada doğal kazansın)
    ham_dosyalar = sorted(
        raw_dir.glob("*.jsonl"),
        key=lambda p: (0 if p.name.startswith("dogal_") else 1, p.name),
    )
    if not ham_dosyalar:
        sys.exit(f"HATA: {raw_dir} altında jsonl bulunamadı.")

    ham_tum = []
    dosya_sayilari = {}
    for dp in ham_dosyalar:
        sat = oku_jsonl(dp)
        dosya_sayilari[dp.name] = len(sat)
        ham_tum.extend(sat)

    print(f"[2/5] {len(ham_dosyalar)} ham dosya, toplam {len(ham_tum)} kayıt okundu.", flush=True)

    # 3) Gerçek Lean 4 + Mathlib4 doğrulaması
    print("[3/5] Tüm ham havuz gerçek Lean 4 + Mathlib4 ile derleniyor...", flush=True)
    l_sonuc = lean_toplu_derle(
        ham_tum, workers=args.workers, chunk_size=args.chunk_size, verbose=True
    )
    gecenler = []
    elenen_lean = 0
    hatali_ornekler = []
    for rec, res in zip(ham_tum, l_sonuc):
        if res["ok"]:
            gecenler.append(rec)
        else:
            elenen_lean += 1
            if len(hatali_ornekler) < 30:
                hatali_ornekler.append({"id": rec.get("id"), "kaynak": rec.get("kaynak"), "errors": res["errors"]})

    # 4) İç dedup + 3 katmanlı kör test sızıntı duvarı
    print("[4/5] İç dedup ve 3 katmanlı kör test sızıntı duvarı...", flush=True)
    gorulen_girdi = set()
    temiz = []
    elenen_kopya = 0
    elenen_kor_girdi = 0
    elenen_kor_cikti = 0
    elenen_kor_yakin = 0

    for rec in gecenler:
        g = rec["girdi"].strip()
        c = rec["cikti"].strip()
        ng = norm_metin(g)
        nc = norm_lean(c)

        if ng in gorulen_girdi:
            elenen_kopya += 1
            continue
        if ng in kor_girdi:
            elenen_kor_girdi += 1
            continue
        if nc in kor_cikti:
            elenen_kor_cikti += 1
            continue

        g5 = ngrams(g, 5)
        yakin = False
        if len(g5) >= 4:
            for k5 in kor_ng_girdi:
                if jaccard(g5, k5) >= 0.70:
                    yakin = True
                    break
        if yakin:
            elenen_kor_yakin += 1
            continue

        gorulen_girdi.add(ng)
        rec = dict(rec)
        rec["girdi"] = g
        rec["cikti"] = c
        rec["yapi_hash"] = otomatik_yapi_hash(rec)
        temiz.append(rec)

    print(
        f"[temiz] kalan={len(temiz)} | elenen: lean={elenen_lean}, kopya={elenen_kopya}, "
        f"kor_girdi={elenen_kor_girdi}, kor_cikti={elenen_kor_cikti}, kor_yakin={elenen_kor_yakin}",
        flush=True,
    )

    # 5) yapi_hash gruplarına göre tabakalı bölünme (sıfır yapı sızıntısı)
    gruplar = defaultdict(list)
    for r in temiz:
        gruplar[r["yapi_hash"]].append(r)

    kova_gruplar = defaultdict(list)
    for yh, recs in gruplar.items():
        baskin = Counter((x["mod"], x["kategori"]) for x in recs).most_common(1)[0][0]
        kova_gruplar[baskin].append((yh, recs))

    toplam_n = len(temiz)
    val_kayit, test_kayit, train_kayit = [], [], []
    val_hedef, test_hedef = args.val, args.test

    for kova in sorted(kova_gruplar.keys()):
        g_list = kova_gruplar[kova]
        rng.shuffle(g_list)
        kova_n = sum(len(x[1]) for x in g_list)
        k_val_h = max(1, round(val_hedef * kova_n / toplam_n))
        k_test_h = max(1, round(test_hedef * kova_n / toplam_n))
        v_cur, t_cur = [], []
        for yh, recs in g_list:
            if len(v_cur) < k_val_h and len(recs) <= max(15, k_val_h):
                v_cur.extend(recs)
            elif len(t_cur) < k_test_h and len(recs) <= max(15, k_test_h):
                t_cur.extend(recs)
            else:
                train_kayit.extend(recs)
        val_kayit.extend(v_cur)
        test_kayit.extend(t_cur)

    def kirp_hedefe(liste: list[dict], hedef: int) -> tuple[list[dict], list[dict]]:
        if len(liste) <= hedef:
            return liste, []
        by_yh = defaultdict(list)
        for x in liste:
            by_yh[x["yapi_hash"]].append(x)
        keys = list(by_yh.keys())
        rng.shuffle(keys)
        tut, iade = [], []
        for k in keys:
            if len(tut) + len(by_yh[k]) <= hedef:
                tut.extend(by_yh[k])
            else:
                iade.extend(by_yh[k])
        return tut, iade

    val_kayit, iade_v = kirp_hedefe(val_kayit, val_hedef)
    test_kayit, iade_t = kirp_hedefe(test_kayit, test_hedef)
    train_kayit.extend(iade_v)
    train_kayit.extend(iade_t)

    # Çıktı bazlı çapraz sızıntıyı temizle
    vt_cikti = {norm_lean(x["cikti"]) for x in val_kayit + test_kayit}
    train_kayit_son = [x for x in train_kayit if norm_lean(x["cikti"]) not in vt_cikti]
    elenen_vt_cikti = len(train_kayit) - len(train_kayit_son)
    train_kayit = train_kayit_son

    v_cikti = {norm_lean(x["cikti"]) for x in val_kayit}
    test_kayit = [x for x in test_kayit if norm_lean(x["cikti"]) not in v_cikti]

    rng.shuffle(train_kayit)
    rng.shuffle(val_kayit)
    rng.shuffle(test_kayit)

    # 6) ChatML messages paketleme (~%22 çıplak, ~%78 yönergeli)
    ISPAT_IPUCU_RE = re.compile(r"\b(ispat|kanıt|kanit|prove|proof|sorry\s*olmadan|tam\s+kanıt)", re.I)

    def paketle(liste: list[dict], split_ad: str) -> list[dict]:
        out = []
        for idx, r in enumerate(liste, 1):
            # Çıplak girdi yalnız niyet metinden anlaşılabiliyorsa seçilsin:
            # ispat modunda kullanıcı metninde ispat/kanıt ipucu yoksa çıplak yapma!
            oran = 0.12 if r["kategori"] == "onarim" else args.ciplak_oran
            ciplak = rng.random() < oran
            if ciplak and r["mod"] == "ispat" and not ISPAT_IPUCU_RE.search(r["girdi"]):
                ciplak = False
            if ciplak and r["mod"] == "ifade" and ISPAT_IPUCU_RE.search(r["girdi"]):
                ciplak = False
            m = mesajlar(r["girdi"], mod=r["mod"], yonerge=not ciplak, cevap=r["cikti"])
            out.append(
                {
                    "id": f"{split_ad}_{idx:05d}",
                    "messages": m,
                    "meta": {
                        "kaynak_id": r["id"],
                        "mod": r["mod"],
                        "kategori": r["kategori"],
                        "stil": r.get("stil", "sozel"),
                        "ciplak": ciplak,
                        "kaynak": r.get("kaynak", "bilinmiyor"),
                        "yapi_hash": r["yapi_hash"],
                    },
                }
            )
        return out

    train_out = paketle(train_kayit, "tr")
    val_out = paketle(val_kayit, "va")
    test_out = paketle(test_kayit, "te")

    yaz_jsonl(out_dir / "train.jsonl", train_out)
    yaz_jsonl(out_dir / "val.jsonl", val_out)
    yaz_jsonl(out_dir / "test.jsonl", test_out)

    # Kör test SHA-256 dondurma
    kor_sha = hashlib.sha256(kor_yol.read_bytes()).hexdigest()
    (kor_yol.parent / "kor_test.sha256").write_text(f"{kor_sha}  {kor_yol.name}\n", encoding="utf-8")

    def ozet_split(liste):
        uz = sorted(len(x["messages"][-2]["content"]) + len(x["messages"][-1]["content"]) for x in liste)
        return {
            "toplam": len(liste),
            "mod": dict(Counter(x["meta"]["mod"] for x in liste)),
            "kategori": dict(Counter(x["meta"]["kategori"] for x in liste)),
            "stil": dict(Counter(x["meta"]["stil"] for x in liste)),
            "kaynak_tipi": dict(
                Counter("dogal" if str(x["meta"]["kaynak"]).startswith("dogal_") else "ast" for x in liste)
            ),
            "ciplak": sum(1 for x in liste if x["meta"]["ciplak"]),
            "benzersiz_yapi_hash": len({x["meta"]["yapi_hash"] for x in liste}),
            "karakter_p50": uz[len(uz) // 2] if uz else 0,
            "karakter_p95": uz[int(len(uz) * 0.95)] if uz else 0,
            "karakter_max": uz[-1] if uz else 0,
        }

    rapor = {
        "seed": args.seed,
        "ham_dosyalar": dosya_sayilari,
        "ham_toplam": len(ham_tum),
        "elenen": {
            "lean": elenen_lean,
            "ic_kopya": elenen_kopya,
            "kor_girdi": elenen_kor_girdi,
            "kor_cikti": elenen_kor_cikti,
            "kor_yakin": elenen_kor_yakin,
            "vt_cikti_train": elenen_vt_cikti,
        },
        "ilk_lean_hatalari": hatali_ornekler,
        "kor_test_sha256": kor_sha,
        "kor_test_sayi": len(kor_kayitlar),
        "train": ozet_split(train_out),
        "val": ozet_split(val_out),
        "test": ozet_split(test_out),
    }
    (out_dir / "veri_raporu.json").write_text(json.dumps(rapor, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[5/5] Tamamlandı! Özet:")
    print(json.dumps({k: v for k, v in rapor.items() if k != "ilk_lean_hatalari"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
