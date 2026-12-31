# Megazeka-Lean (v1.0 — Veri ve Doğrulama Hattı Hazır)

Türkçe matematik ifadelerini, eşitsizliklerini ve teoremlerini doğrudan derlenebilir **Lean 4 (`v4.37.1`) + Mathlib4** koduna dönüştüren (`ifade` / Autoformalization) ve temel/orta düzey önermeleri `sorry` kullanmadan makine doğrulamalı kanıtlayabilen (`ispat`) yerel uzman model projesi.

> **Durum (2026-12-31):** v1 veri kümesi (**13.337** eğitim / **600** doğrulama / **600** iç test / **200** izole kör test = **14.737** örnek) gerçek **Lean 4 `v4.37.1` + Mathlib4** çekirdeğiyle %100 derlenerek hazırlandı ve 0 sızıntıyla donduruldu. Colab Pro L4 eğitimi, ölçümü ve masaüstü uygulaması (`megazeka-lean-app`) bir sonraki aşamada başlatılacaktır.

## Temel Mimari

- **Taban Model:** `Qwen/Qwen3.5-4B` (`unsloth/Qwen3.5-4B`, Apache 2.0, `enable_thinking=False`)
- **Sabit Lean Çekirdeği:** `leanprover/lean4:v4.37.1` + Mathlib4 `v4.37.1`
- **İki Modlu Uzman:**
  - **`ifade` (Autoformalization):** Saf Lean 4 bildirim imzası (`:= by sorry`), `import Mathlib` / markdown fence / sohbet yok.
  - **`ispat` (Formal İspat):** Eksiksiz, makine doğrulamalı Lean 4 ispatı (0 `sorry`, 0 `admit`, 0 `axiom`).
  - **Çıplak Girdi (~%21,2):** Sistem istemi olmadan doğal niyet algılama (`ifade` vs `ispat`).
- **5 Metrikli Değerlendirme (`src/olc.py`):** Gerçek Lean 4 + Mathlib4 derleme geçerliliği, çekirdek içi **`BEq+` anlamsal eşdeğerlik (`P_pred ↔ P_gold`)**, Lean Token F1 / EM, saf çıktı disiplini ve döngü kontrolü.

## Veri ve Doğrulama Özeti

Ayrıntılar için bkz. [`reports/VERI_HAZIRLIK_V1.md`](reports/VERI_HAZIRLIK_V1.md) ve [`docs/SPEC.md`](docs/SPEC.md).

| Küme | Örnek | `ifade` / `ispat` | Çıplak | Gerçek Lean 4 `v4.37.1` | Çapraz Sızıntı |
|---|---:|---|---:|---:|---:|
| `data/processed/train.jsonl` | 13.337 | 6.750 / 6.587 | 2.827 (%21,2) | %100 | 0 |
| `data/processed/val.jsonl` | 600 | 309 / 291 | 111 (%18,5) | %100 | 0 |
| `data/processed/test.jsonl` | 600 | 300 / 300 | 139 (%23,2) | %100 | 0 |
| `eval/kor_test.jsonl` | 200 | 110 / 90 | 45 (%22,5) | %100 | İzole |

## Lisans

- **Kodlar:** [MIT License](LICENSE)
- **Özgün veri kümesi ve eğitilecek ağırlıklar:** **CC BY-NC-SA 4.0** (0 `CC BY-SA` kaynağı)
- **Taban model bildirimi:** [Apache License 2.0 (`Qwen/Qwen3.5-4B`)](LICENSE.Qwen3.5)

## Yazar

Mustafa Karatüm — ORCID: [0009-0006-7053-2872](https://orcid.org/0009-0006-7053-2872)
