"""Megazeka-Lean Colab Pro L4 defter üreticisi.

Kullanım (veri hazırlandıktan sonra, eğitim zamanı geldiğinde):
  $env:HAFIF="1"; .venv\\Scripts\\python.exe colab/notebook_olustur.py

HAFIF=1: veri ve kod Drive'a (G:/Drive'ım/megazeka-lean-colab) kopyalanır,
defter ~12 KB kalır ve her dosya SHA-256 ile doğrulanır.
NOT: Bu betik yalnız yerel dosya/defter üretir; Colab VM başlatmaz.
"""
import base64
import gzip
import hashlib
import json
import math
import os
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
SURUM = os.environ.get("SURUM", "v1")
AYAR_AD = f"{SURUM.replace('.', '')}-q35-4b"
CIKTI = KOK / "colab" / f"megazeka_lean_{SURUM.replace('.', '')}.ipynb"
HAFIF = os.environ.get("HAFIF", "1") == "1"
DRIVE_KOK = Path(os.environ.get("DRIVE_KOK", "G:/Drive'ım/megazeka-lean-colab"))
DRIVE_KOPYALA = os.environ.get("DRIVE_KOPYALA", "0") == "1"

VERI = [
    "data/processed/train.jsonl",
    "data/processed/val.jsonl",
    "data/processed/test.jsonl",
    "eval/kor_test.jsonl",
]
KOD = [
    "training/train.py",
    "training/export_gguf.py",
    "src/ortak.py",
    "src/lean_derle.py",
    "src/tahmin.py",
    "src/olc.py",
    "tools/lean_verify/lean-toolchain",
    "tools/lean_verify/lakefile.toml",
    "tools/lean_verify/LeanVerify.lean",
]


def md(m: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": m.strip("\n").splitlines(True)}


def kod(m: str) -> dict:
    return {
        "cell_type": "code",
        "metadata": {},
        "execution_count": None,
        "outputs": [],
        "source": m.strip("\n").splitlines(True),
    }


def main():
    dosyalar = {}
    for y in KOD + VERI:
        yol = KOK / y
        if not yol.is_file():
            raise FileNotFoundError(f"Eksik dosya: {yol}")
        b = yol.read_bytes()
        sha = hashlib.sha256(b).hexdigest()
        if HAFIF:
            if DRIVE_KOPYALA:
                hedef = DRIVE_KOK / y
                hedef.parent.mkdir(parents=True, exist_ok=True)
                hedef.write_bytes(b)
            dosyalar[y] = sha
        else:
            dosyalar[y] = {"sha": sha, "veri": base64.b64encode(gzip.compress(b, 9)).decode()}

    ayar = json.loads((KOK / "configs" / f"{AYAR_AD}.json").read_text(encoding="utf-8-sig"))
    n_train = sum(1 for s in open(KOK / ayar["train"], encoding="utf-8-sig") if s.strip())
    adim = math.ceil(math.ceil(n_train / ayar["batch_size"]) / ayar["gradient_accumulation"]) * ayar["epochs"]
    pilot = {**ayar, "warmup_steps": 5, "eval_steps": 10, "save_steps": 10, "not": "Duman testi: 20 adim."}

    hucreler = [
        md(
            f"""
# Megazeka-Lean {SURUM} · Qwen3.5-4B QLoRA (Colab Pro **L4**)

- **Çalışma zamanı:** NVIDIA **L4 GPU (`bf16`)**, Python 3. T4 seçme (`bf16` yok).
- **Sabit Lean Çekirdeği:** `leanprover/lean4:v4.37.1` + Mathlib4 `v4.37.1`.
- **Sıra:** 1–3 hazırlık → 4 eğitimsiz taban kör test ölçümü → 5 duman testi (20 adım) → 6 tam eğitim ({adim} adım) → 7 v1 ölçüm ve kıyaslama → 8 Colab içi GGUF dönüşümü (`Q4_K_M` + `Q8_0`).
- **Kopma olursa:** 1–3'ü yeniden çalıştır, 6. hücrede `DEVAM = True` yap.
- **Çıktılar:** `MyDrive/megazeka-lean-colab/`. Bu defter `colab/notebook_olustur.py` ile üretildi.
"""
        ),
        kod(
            """
# 1) GPU + Drive
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
import os
from google.colab import drive
drive.mount('/content/drive')
KOK = '/content/drive/MyDrive/megazeka-lean-colab'
for d in ('training', 'src', 'configs', 'data/processed', 'eval', 'tools/lean_verify', 'models', 'reports'):
    os.makedirs(f'{KOK}/{d}', exist_ok=True)
os.environ['UNSLOTH_COMPILE_LOCATION'] = '/content/unsloth_compiled_cache'
os.environ['TOKENIZERS_PARALLELISM'] = 'false'
os.environ['PYTHONUTF8'] = '1'
os.chdir(KOK)
print('KOK =', KOK)
"""
        ),
        kod(
            """
# 2) Kurulum (Unsloth + FLA + opsiyonel Lean 4 v4.37.1 + Mathlib4 cache)
!pip install -q --upgrade unsloth
!pip install -q flash-linear-attention
# Gerçek Lean 4 + BEq+ ölçümü Colab içinde yapılmak istenirse:
# !curl https://elan.lean-lang.org/elan-init.sh -sSf | sh -s -- -y --default-toolchain leanprover/lean4:v4.37.1
# !export PATH="$HOME/.elan/bin:$PATH" && cd tools/lean_verify && lake update && lake exe cache get
import importlib.metadata as im
for p in ('unsloth', 'trl', 'transformers', 'peft', 'bitsandbytes', 'torch'):
    try: print(f'{p:16s}', im.version(p))
    except Exception as e: print(f'{p:16s} YOK ({e})')
"""
        ),
        kod(
            f"""
# 3) Kod, ayar ve veri SHA-256 doğrulaması
import hashlib, json, time
SHA = {json.dumps(dosyalar)}
for deneme in range(30):
    eksik = [y for y, h in SHA.items() if not os.path.exists(f'{{KOK}}/{{y}}') or hashlib.sha256(open(f'{{KOK}}/{{y}}', 'rb').read()).hexdigest() != h]
    if not eksik: break
    print('Drive senkronu bekleniyor:', eksik, flush=True); time.sleep(20)
assert not eksik, eksik
for y in SHA:
    n_line = open(f'{{KOK}}/{{y}}', 'rb').read().count(bytes([10]))
    print(f"{{y:42s}} OK ({{n_line}} satir)")
json.dump({ayar!r}, open(f'{{KOK}}/configs/{AYAR_AD}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
json.dump({pilot!r}, open(f'{{KOK}}/configs/pilot.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
"""
        ),
        kod(
            """
# 4) EĞİTİMSİZ TABAN TAHMİNİ (Qwen3.5-4B baseline, kor_test 200 örnek)
!python -X utf8 src/tahmin.py --model unsloth/Qwen3.5-4B --kume eval/kor_test.jsonl --cikti reports/tahmin-taban-kor.jsonl --batch 16
!python -X utf8 src/olc.py --kume eval/kor_test.jsonl --tahmin reports/tahmin-taban-kor.jsonl --rapor reports/olcum-taban-kor.json
"""
        ),
        kod(
            f"""
# 5) DUMAN TESTİ: 20 adım, 16 val örneği (VRAM + hız + %100 maske kontrolü)
!rm -f reports/gecmis-pilot-{AYAR_AD}.jsonl
!python -X utf8 training/train.py --config configs/pilot.json --ad pilot-{AYAR_AD} --max-steps 20 --max-val-examples 16 2>&1 | tee reports/pilot.log | grep -v -E "^\\s*$|it/s\\]$"
a = json.load(open('models/pilot-{AYAR_AD}/egitim_ayari.json'))
print(f"VRAM tepe {{a['vram_tepe_mib']}} MiB · {{1/a['adim_per_sn']:.1f}} sn/adim · tam egitim ~ {{{adim}/a['adim_per_sn']/3600:.2f}} saat")
"""
        ),
        kod(
            f"""
# 6) TAM EĞİTİM (L4 bf16, {n_train} örnek, {adim} adım)
import subprocess, time, json
DEVAM = False
ad = '{AYAR_AD}'
log, gecmis = f'reports/{{ad}}.log', f'reports/gecmis-{{ad}}.jsonl'
komut = f"python -X utf8 training/train.py --config configs/{{ad}}.json --ad {{ad}}" + (" --resume" if DEVAM else "")
p = subprocess.Popen(f"{{komut}} >> {{log}} 2>&1", shell=True)
print(time.strftime('%H:%M'), 'basladi:', komut, flush=True)
t0 = time.time()
while p.poll() is None:
    time.sleep(180)
    try:
        s = [json.loads(x) for x in open(gecmis, encoding='utf-8') if x.strip()]
        tr = [x for x in s if x.get('loss') is not None]
        ev = [x for x in s if x.get('eval_loss') is not None]
        print(time.strftime('%H:%M'),
              (f"adim {{tr[-1]['adim']}}/{adim} loss {{tr[-1]['loss']:.4f}}" if tr else 'hazirlaniyor'),
              (f"| eval {{ev[-1]['eval_loss']:.4f}}" if ev else ''),
              f"| {{(time.time()-t0)/60:.0f}} dk", flush=True)
    except Exception as e:
        print('izleme:', e, flush=True)
print('BITTI, cikis kodu:', p.returncode)
!grep -E "^\\[(bitti|vram|kayit|en iyi)\\]|HATA|Error" {{log}} | tail -15
"""
        ),
        kod(
            f"""
# 7) TAHMİN VE ÖLÇÜM (kor_test + iç test; yerel Lean 4 çekirdeğiyle de ölçülebilir)
import os
for etiket in ('{AYAR_AD}-best', '{AYAR_AD}'):
    m_yol = f'models/{{etiket}}'
    if not os.path.isdir(m_yol): continue
    for k_ad, k_yol in (('kor', 'eval/kor_test.jsonl'), ('test', 'data/processed/test.jsonl')):
        out_t = f'reports/tahmin-{{etiket}}-{{k_ad}}.jsonl'
        out_r = f'reports/olcum-{{etiket}}-{{k_ad}}.json'
        !python -X utf8 src/tahmin.py --model {{m_yol}} --kume {{k_yol}} --cikti {{out_t}} --batch 16
        !python -X utf8 src/olc.py --kume {{k_yol}} --tahmin {{out_t}} --rapor {{out_r}}
"""
        ),
        kod(
            f"""
# 8) COLAB İÇİ GGUF DÖNÜŞÜMÜ (Q4_K_M + Q8_0)
!python -X utf8 training/export_gguf.py --adaptor models/{AYAR_AD}-best --cikti /content/gguf_out --quant q4_k_m q8_0 --drive-hedef {{KOK}}/models/gguf_export
"""
        ),
    ]

    nb = {
        "nbformat": 4,
        "nbformat_minor": 0,
        "metadata": {
            "colab": {"provenance": [], "gpuType": "L4", "name": CIKTI.name},
            "kernelspec": {"name": "python3", "display_name": "Python 3"},
            "language_info": {"name": "python"},
            "accelerator": "GPU",
        },
        "cells": hucreler,
    }
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    if HAFIF and DRIVE_KOPYALA:
        (DRIVE_KOK / CIKTI.name).write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[notebook] yazildi: {CIKTI} ({CIKTI.stat().st_size / 1024:.1f} KB) · train={n_train}, adim={adim}")


if __name__ == "__main__":
    main()
