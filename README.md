# Megazeka-Lean (v1.0)

Türkçe matematik ifadelerini, eşitsizliklerini ve teoremlerini doğrudan derlenebilir **Lean 4 (`v4.37.1`) + Mathlib4** koduna dönüştüren (`ifade` / Autoformalization) ve temel/orta düzey önermeleri `sorry` kullanmadan makine doğrulamalı kanıtlayabilen (`ispat`) yerel uzman model.

## Temel Sonuçlar (`eval/kor_test.jsonl`, 200 İzole Kör Örnek)

Tüm çıktılar gerçek **Lean 4 `v4.37.1` + Mathlib4** çekirdeğiyle derlenmiş ve çekirdek içi **`BEq+` anlamsal eşdeğerlik (`P_pred ↔ P_gold`)** ile ölçülmüştür.

| Metrik (200 izole kör test) | Taban `Qwen3.5-4B` (Sıkı) | Taban `Qwen3.5-4B` (Ayıklanmış*) | **`Megazeka-Lean v1` (`v1-best` LoRA)** | **`v1` GGUF `Q4_K_M` (RTX 4060, `62,9 tok/sn`)** |
|---|---:|---:|---:|---:|
| **Genel Lean 4 Derleme** | `%0,0` | `%47,0` (94/200) | **`%87,0` (174/200)** | **`%81,0` (162/200)** |
| **Genel `BEq+` Anlamsal Denklik** | `%0,0` | `%37,5` (75/200) | **`%74,0` (148/200)** | **`%70,0` (140/200)** |
| **`ifade` (Autoformalization, 110)** | `%0,0` | `%60,9` (67/110) | **`%96,36` (106/110)** | **`%94,55` (104/110 · `BEq+ %75,45`)** |
| **`ispat` (0-`sorry` Tam Kanıt, 90)** | `%0,0` | `%30,0` (27/90) | **`%75,56` (68/90)** | **`%64,44` (58/90)** |
| **Çıplak Türkçe Girdi (45)** | `%0,0` | `%15,6` (7/45) | **`%91,11` (41/45)** | **`%84,44` (38/45)** |
| **Saf Çıktı Disiplini / Döngü** | `%0,0` / `%0,5` | — | **`%100,0` / `%0,0`** | **`%100,0` / `%0,5`** |
| **Token F1** | `%52,45` | — | **`%87,85`** | **`%88,12`** |

*\*Ayıklanmış taban: eğitimsiz modelin çıktısından markdown ```` ```lean4 ```` sarması ve `import Mathlib` satırı çıkarılarak yapılan hoşgörülü kıyas. `Megazeka-Lean v1` sonuçları 0 ayıklama (sıkı ham çıktı) skorlarıdır.*

- **İç test (`data/processed/test.jsonl`, 600 görmediği `yapi_hash`):** Gerçek Lean 4 **`%96,83`** (`ifade %99,0`, `ispat %94,67`), Saf Disiplin **`%100,0`**, Token F1 **`%95,36`**, EM **`%91,33`**.
- **Ayrıntılı raporlar:** [`reports/VERI_HAZIRLIK_V1.md`](reports/VERI_HAZIRLIK_V1.md) · [`reports/EGITIM_VE_OLCUM_V1.md`](reports/EGITIM_VE_OLCUM_V1.md) · [`docs/SPEC.md`](docs/SPEC.md).

## Mimari ve Eğitim Özeti

- **Taban Model:** `Qwen/Qwen3.5-4B` (`unsloth/Qwen3.5-4B`, Apache 2.0, `enable_thinking=False`)
- **Sabit Lean Çekirdeği:** `leanprover/lean4:v4.37.1` + Mathlib4 `v4.37.1`
- **Veri Kümesi:** **13.337** eğitim / **600** doğrulama / **600** iç test / **200** izole kör test (**14.737** kayıt, tamamı gerçek Lean 4 `v4.37.1` + Mathlib4 derlemeli, 0 çapraz sızıntı)
- **Eğitim:** Colab Pro NVIDIA L4 (`bf16`), QLoRA `r=32 / alpha=64`, 2 epoch (`1.668` adım, 49 dk 12 sn, tepe VRAM `12.362 MiB`, `eval_loss 0,15731`)
- **GGUF:** `Q4_K_M` (`2.685,4 MiB`, RTX 4060 `62,9 tok/sn`) + `Q8_0` (`4.397,0 MiB`, maksimum `ispat` doğruluğu için önerilir)

## Bağlantılar

- **Masaüstü Uygulaması:** [pandakingpunc/megazeka-lean-app](https://github.com/pandakingpunc/megazeka-lean-app) (sıfır dış bağımlılık, yerel `llama-server` + canlı Lean 4 çekirdek doğrulama + 1 tıkla onarım)
- **Hugging Face LoRA:** [pandakingpunc/megazeka-lean-tr](https://huggingface.co/pandakingpunc/megazeka-lean-tr)
- **Hugging Face GGUF (`Q4_K_M` & `Q8_0`):** [pandakingpunc/megazeka-lean-tr-GGUF](https://huggingface.co/pandakingpunc/megazeka-lean-tr-GGUF)
- **Hugging Face Veri Kümesi (14.737 Lean 4 doğrulamalı kayıt):** [pandakingpunc/megazeka-lean-tr-pairs](https://huggingface.co/datasets/pandakingpunc/megazeka-lean-tr-pairs)
- **Mega Zeka Ailesi:** [pandakingpunc.github.io/megazeka-site](https://pandakingpunc.github.io/megazeka-site/)

## Lisans

- **Kodlar:** [MIT License](LICENSE)
- **Özgün veri kümesi ve eğitilen ağırlıklar:** **CC BY-NC-SA 4.0** (0 `CC BY-SA` kaynağı)
- **Taban model bildirimi:** [Apache License 2.0 (`Qwen/Qwen3.5-4B`)](LICENSE.Qwen3.5)

## Yazar

Mustafa Karatüm — ORCID: [0009-0006-7053-2872](https://orcid.org/0009-0006-7053-2872)
