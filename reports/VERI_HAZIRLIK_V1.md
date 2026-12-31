# Megazeka-Lean v1 — Veri Hazırlık ve Gerçek Lean 4 Denetim Raporu

**Tarih:** 2026-12-31
**Hedef Taban Model:** `Qwen/Qwen3.5-4B` (`unsloth/Qwen3.5-4B`, Apache 2.0, `enable_thinking=False`)
**Sabit Çekirdek:** `leanprover/lean4:v4.37.1` + **Mathlib4 `v4.37.1`**
**Kapsam:** İki modlu Türkçe → Lean 4 uzman (`ifade` [Autoformalization, `:= by sorry`] + `ispat` [tam makine doğrulamalı kanıt, 0 `sorry`/0 `admit`/0 `axiom`])
**Lisans:** Kodlar **MIT**, özgün veri kümesi ve ağırlıklar **CC BY-NC-SA 4.0** (0 `CC BY-SA` kaynağı; Apache 2.0 taban bildirimi `LICENSE.Qwen3.5` içinde korunur).

## 1. Ham Veri Kaynakları (Toplam 14.707 ham + 200 izole kör test = 14.907 kayıt)

Tüm 8 el yapımı doğal dosya (Helium alt ajanlar) ve 200 örneklik izole kör test (Neon alt ajan) önce ilk Lean 4 `v4.37.1` taramasından geçirildi (2.016/2.040 ilk geçiş; kalan 24 Mathlib4 `v4.37.1` ince ayarı düzeltildi → **2.040/2.040 = %100**), ardından tüm 14.907 kayıt gerçek Lean 4 + Mathlib4 çekirdeğiyle derlendi.

| Dosya | Kaynak Tipi | Ham Adet | Kapsam | Gerçek Lean 4 `v4.37.1` |
|---|---|---:|---|---:|
| `data/raw/ast_uretilen.jsonl` | Programatik AST (`src/ast_uret.py`) | 12.867 | 11 kategori, 6.361 `ifade` + 6.506 `ispat`, 6.850 `yapi_hash` | 12.781/12.867 *(86 elendi)* |
| `data/raw/dogal_p01.jsonl` | El yapımı (Helium) | 230 | Cebir: polinomlar, sistemler, Vieta, rasyonel cebir, `ℂ` | 230/230 |
| `data/raw/dogal_p02.jsonl` | El yapımı (Helium) | 230 | Eşitsizlikler: AM-GM, Cauchy-Schwarz, Schur, Nesbitt, mutlak değer | 230/230 |
| `data/raw/dogal_p03.jsonl` | El yapımı (Helium) | 230 | Sayılar teorisi: bölünebilme `∣`, mod, `Even`/`Odd`, asal, EBOB/EKOK | 230/230 |
| `data/raw/dogal_p04.jsonl` | El yapımı (Helium) | 230 | Mantık (`Prop`, `∀`/`∃`) + Kümeler & Fonksiyonlar (`Set`, `Injective`/`Surjective`) | 230/230 |
| `data/raw/dogal_p05.jsonl` | El yapımı (Helium) | 230 | Diziler/Toplamlar (`∑ ∈`, tümevarım) + Analiz (`Continuous`, `HasDerivAt`, `Tendsto`) | 230/230 |
| `data/raw/dogal_p06.jsonl` | El yapımı (Helium) | 230 | Lineer/Karmaşık (`ℂ`, `Matrix`) + Soyut Cebir (`Group`/`Ring`) + Kombinatorik/Liste | 230/230 |
| `data/raw/dogal_p07.jsonl` | El yapımı (Helium) | 230 | Olimpiyat (TÜBİTAK/AMC/IMO) & lisans tarzı çok koşullu problem çevirileri | 230/230 |
| `data/raw/dogal_p08.jsonl` | El yapımı (Helium) | 230 | Bozuk Lean 3→4 göçü, tip/hipotez, operatör ve taktik onarımı (`onarim`) | 230/230 |
| `eval/kor_test.jsonl` | İzole Kör Test (Neon) | 200 | 11/11 kategori, 110 `ifade` (25 çıplak) + 90 `ispat` (20 çıplak) | **200/200** |

## 2. Sızıntı Duvarı ve Tabakalı Bölünme Özeti

- **Bağımsız Kör Test (`eval/kor_test.jsonl`):** Eğitim verisini ve `ast_uret.py`'yi hiç görmeyen ayrı Neon ajanı tarafından yazıldı; gerçek Lean 4 `v4.37.1` + Mathlib4 çekirdeğinden **200/200** geçti, 0 iç kopya.
  - SHA-256: `d5774e17de159a11d181d717d70dca58c0e8d43ae746b7ca3354291117123d14` (`eval/kor_test.sha256`).
- **Elenenler:** `lean=86` (tümü AST `simp`/`norm_num` sıfır matris uç durumu; doğal dosyalardan **0**), `ic_kopya=0`, `kor_girdi=0`, `kor_cikti=70` (evrensel teorem çakışmaları), `kor_yakin=0`, `vt_cikti_train=14`.

| Küme | Toplam | `ifade` | `ispat` | Çıplak (%) | Doğal / AST | Benzersiz `yapi_hash` | Gerçek Lean 4 | Sızıntı (kor/val/test) |
|---|---:|---:|---:|---:|---|---:|---:|---:|
| `train.jsonl` | **13.337** | 6.750 | 6.587 | 2.827 (%21,2; 1.409/1.418) | 1.616 / 11.721 | 7.794 | **%100** | 0 / 0 / 0 |
| `val.jsonl` | **600** | 309 | 291 | 111 (%18,5) | 67 / 533 | 341 | **%100** | 0 / — / 0 |
| `test.jsonl` | **600** | 300 | 300 | 139 (%23,2) | 87 / 513 | 357 | **%100** | 0 / 0 / — |
| `kor_test.jsonl` | **200** | 110 | 90 | 45 (%22,5; 25/20) | 200 / 0 | — | **%100** | İzole |

- **Uzunluk dağılımı (`train.jsonl`):** `p50 = 185`, `p95 = 294`, `max = 1.193` karakter (`max_seq_length = 1536` token sınırına rahatlıkla sığar).
- **Kategori dağılımı (`train.jsonl`):** `cebir` 2.812, `esitsizlik` 1.968, `sayi_teorisi` 1.883, `analiz` 1.143, `lineer_karmasik` 983, `onarim` 964, `dizi_toplam` 907, `kume_fonksiyon` 901, `mantik` 684, `kombinatorik_liste` 593, `soyut_cebir` 499.
- **Bağımsız tekrar doğrulama (`src/denetle.py`):** `train` 0 sızıntı, `val` **600/600** Lean 4 (24,6 sn), `test` **600/600** Lean 4 (24,5 sn), `kor_test` **200/200** Lean 4 (13,4 sn).
- **Değerlendirme (`src/olc.py`):** Gerçek Lean 4 derleme + çekirdek içi **`BEq+` anlamsal eşdeğerlik (`P_pred ↔ P_gold`)** + Token F1 + Saf Disiplin + Döngü kontrolü (`pytest` ile doğrulandı).

## 3. Colab Pro L4 Eğitim Paketi (Yerelde Hazır — Onay Bekliyor)

- **Defter:** `colab/megazeka_lean_v1.ipynb` (9,7 KB, `HAFIF=1`). Henüz Colab'a veya Drive'a gönderilmedi; Mustafa onay verdiğinde Drive'a senkronlanıp başlatılacak.
- **Planlanan eğitim:** `unsloth/Qwen3.5-4B` QLoRA `r=32/alpha=64`, `batch 8 × 2 = 16`, `2 epoch` = **1.668 optimizer adımı** (Colab Pro L4 `bf16` tahmini ~50–55 dk).
- **Sıra (onay sonrası):** (1) Taban `Qwen3.5-4B` kör test tahmini → (2) 20 adım duman testi → (3) 1.668 adım tam eğitim → (4) Taban vs `v1-q35-4b` / `-best` gerçek Lean 4 + `BEq+` ölçümü → (5) Colab içi GGUF (`Q4_K_M`, `Q8_0`) → (6) yerel RTX 4060 doğrulaması ve ardından ayrı `megazeka-lean-app` masaüstü uygulaması.
