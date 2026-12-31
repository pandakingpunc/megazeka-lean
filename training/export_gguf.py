"""Colab'da LoRA birleştirme + GGUF dönüşümü (Q4_K_M & Q8_0) + SHA-256 özet.

Kural: GGUF üretimi ve HF yüklemesi PC'de değil Colab VM içinde yapılır (PC SSD temiz kalır).
HF_TOKEN asla koda yazılmaz; ortam değişkeni / Colab Secrets üzerinden okunur.
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path


def sha256_dosya(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def bul_gguf(cikti_kok: Path, hedef_dir: Path, quant: str) -> Path:
    aday_klasorler = [
        hedef_dir,
        hedef_dir.parent / f"{hedef_dir.name}_gguf",
        cikti_kok,
    ]
    q_up = quant.upper()
    bulunanlar = []
    for k in aday_klasorler:
        if not k.is_dir():
            continue
        for g in sorted(k.rglob("*.gguf")):
            ad = g.name.upper()
            if q_up in ad and "MMPROJ" not in ad:
                bulunanlar.append(g)
    if not bulunanlar:
        tum = [str(x) for x in cikti_kok.rglob("*.gguf")]
        raise FileNotFoundError(f"Quant={quant} icin GGUF bulunamadi! Mevcut gguf dosyalari: {tum}")
    bulunanlar.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return bulunanlar[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adaptor", required=True, help="Egitilmis LoRA klasoru")
    ap.add_argument("--cikti", default="/content/gguf_out", help="Gecici yerel VM cikti klasoru")
    ap.add_argument("--quant", nargs="+", default=["q4_k_m", "q8_0"])
    ap.add_argument("--max-seq", type=int, default=2048)
    ap.add_argument("--drive-hedef", default=None, help="Kuantize GGUF dosyalarini ve ozeti kopyalar")
    args = ap.parse_args()

    from unsloth import FastLanguageModel

    cikti = Path(args.cikti)
    cikti.mkdir(parents=True, exist_ok=True)
    dh = Path(args.drive_hedef) if args.drive_hedef else None
    if dh:
        dh.mkdir(parents=True, exist_ok=True)

    print(f"[gguf] adaptor yukleniyor: {args.adaptor}", flush=True)
    model, tok = FastLanguageModel.from_pretrained(args.adaptor, max_seq_length=args.max_seq, load_in_4bit=True)
    tok = getattr(tok, "tokenizer", tok)

    ozet = []
    for q in args.quant:
        hedef_dir = cikti / q
        print(f"[gguf] donusturuluyor: {q} -> {hedef_dir}", flush=True)
        model.save_pretrained_gguf(str(hedef_dir), tok, quantization_method=q)
        g = bul_gguf(cikti, hedef_dir, q)
        sha = sha256_dosya(g)
        boyut_mb = round(g.stat().st_size / (1024 * 1024), 1)
        hedef_ad = f"megazeka-lean-v1-{q.lower()}.gguf"
        print(f"  OK {g} ({boyut_mb} MiB) sha256={sha}", flush=True)
        if dh:
            shutil.copy2(g, dh / hedef_ad)
            print(f"  -> Kopyalandi: {dh / hedef_ad}", flush=True)
        ozet.append({"quant": q, "dosya": hedef_ad, "kaynak": str(g), "boyut_mib": boyut_mb, "sha256": sha})

    assert len(ozet) == len(args.quant), f"Eksik GGUF: {len(ozet)} != {len(args.quant)}"
    ozet_json = json.dumps(ozet, ensure_ascii=False, indent=2)
    (cikti / "gguf_ozet.json").write_text(ozet_json, encoding="utf-8")
    if dh:
        (dh / "gguf_ozet.json").write_text(ozet_json, encoding="utf-8")
    print(f"[gguf] tamamlandi ({len(ozet)} dosya).", flush=True)


if __name__ == "__main__":
    main()
