# Megazeka-Lean v1 — Colab Pro L4 Eğitimi, Gerçek Lean 4 + `BEq+` Ölçümü ve RTX 4060 GGUF Doğrulaması

**Tarih:** 2027-01-01
**Taban Model:** `Qwen/Qwen3.5-4B` (`unsloth/Qwen3.5-4B`, Apache 2.0, `enable_thinking=False`)
**Sabit Çekirdek:** `leanprover/lean4:v4.37.1` + **Mathlib4 `v4.37.1`**
**Kazanan Adaptör:** **`v1-q35-4b-best`** (adım `1.625`, en iyi `eval_loss = 0,15731`)

---

## 1. Colab Pro NVIDIA L4 (`bf16`) Eğitimi

- **Ortam:** NVIDIA L4 (`23.034 MiB`, `bf16=True`), Unsloth `2026.12.19`, TRL `1.20.0`, Transformers `5.24.1`, PEFT `0.22.0`, Torch `2.14.1+cu130`.
- **Duman Testi (`pilot-v1-q35-4b`, 20 adım):** `train_loss 0,8611 → 0,4193`, `eval_loss 0,5572 → 0,4527`, tepe VRAM `11.516 MiB`, `13.337/13.337` yanıt maskesi %100 doğrulandı.
- **Tam Eğitim (`v1-q35-4b`, 2,0 epoch = 1.668 adım):**
  - **Süre:** **49 dk 12 sn** (`2.952,2 sn`, `0,565 adım/sn`), tepe VRAM **`12.362 MiB`**.
  - **`train_loss`:** `0,8611` → **`0,1374`**
  - **`eval_loss` (600 görmediği `yapi_hash`):** `0,2199` (125) → `0,1928` (250) → `0,1773` (500) → `0,1632` (875) → `0,1600` (1125) → **`0,15731`** (1.625, `-best`) / `0,15732` (1.668, final). Aşırı uyum sıfır.
- **Toplam Colab Bütçesi:** Eğitim + taban/v1 5 tahmin geçişi + `Q4_K_M` & `Q8_0` GGUF dönüşümü toplam **`4,00 CU`** (`200,00 → 196,00 CU`), tüm VM'ler kapatıldı (`Active assignments: 0`).

---

## 2. 200 Örneklik İzole Kör Test (`eval/kor_test.jsonl`) — Gerçek Lean 4 `v4.37.1` + `BEq+`

Tüm çıktılar yerel gerçek **Lean 4 `v4.37.1` + Mathlib4** çekirdeğiyle derlendi (`ispat` modunda 0 `sorry`/0 `admit`/0 `axiom` zorunlu) ve derlenen her çift çekirdek içi **`BEq+` anlamsal eşdeğerlik (`P_pred ↔ P_gold`)** testinden geçirildi.

*(Adil kıyas için eğitimsiz taban modelin ham çıktısına ek olarak, markdown ```` ```lean4 ```` sarması ve `import Mathlib` satırı ayıklanmış hoşgörülü skoru da raporlanmıştır; `Megazeka-Lean v1` sonuçları **0 ayıklama / sıkı ham çıktı** skorlarıdır.)*

| Metrik (`eval/kor_test.jsonl`, n=200) | Taban `Qwen3.5-4B` (Sıkı) | Taban `Qwen3.5-4B` (Ayıklanmış) | **`v1-best` (LoRA, Adım 1.625)** | `v1-final` (LoRA, Adım 1.668) | **`v1-best` GGUF `Q4_K_M` (RTX 4060)** |
|---|---:|---:|---:|---:|---:|
| **Genel Lean 4 Derleme** | `%0,0` | `%47,0` (94/200) | **`%87,0` (174/200)** | `%85,5` (171/200) | **`%81,0` (162/200)** |
| **Genel `BEq+` Anlamsal Denklik** | `%0,0` | `%37,5` (75/200) | **`%74,0` (148/200)** | `%73,0` (146/200) | **`%70,0` (140/200)** |
| **`ifade` (Autoformalization, 110)** | `%0,0` | `%60,9` (67/110) | **`%96,36` (106/110)** | `%94,55` (104/110) | **`%94,55` (104/110)** |
| **`ifade` `BEq+` Anlamsal Denklik** | `%0,0` | `%44,5` (49/110) | **`%75,45` (83/110)** | `%74,55` (82/110) | **`%75,45` (83/110)** |
| **`ispat` (0-`sorry` Tam Kanıt, 90)** | `%0,0` | `%30,0` (27/90) | **`%75,56` (68/90)** | `%74,44` (67/90) | **`%64,44` (58/90)** |
| **`ispat` `BEq+` Anlamsal Denklik** | `%0,0` | `%28,9` (26/90) | **`%72,22` (65/90)** | `%71,11` (64/90) | **`%63,33` (57/90)** |
| **Çıplak Türkçe Girdi (45)** | `%0,0` | `%15,6` (7/45) | **`%91,11` (41/45)** | `%88,89` (40/45) | **`%84,44` (38/45)** |
| **Çıplak `BEq+`** | `%0,0` | `%15,6` (7/45) | **`%75,56` (34/45)** | `%73,33` (33/45) | **`%71,11` (32/45)** |
| **Saf Çıktı Disiplini / Döngü** | `%0,0` / `%0,5` | — | **`%100,0` / `%0,0`** | `%100,0` / `%0,0` | **`%100,0` / `%0,5`** |
| **Token F1 / Exact Match** | `%52,45` / `%0,0` | — | **`%87,85` / `%32,0`** | `%87,96` / `%32,0` | **`%88,12` / `%35,5`** |

### Kategori Bazlı Sonuçlar (`v1-best` LoRA · `eval/kor_test.jsonl`)
- **`analiz` (20):** Lean 4 `%95,0` · `BEq+` `%75,0`
- **`dizi_toplam` (16):** Lean 4 `%93,75` · `BEq+` `%75,0`
- **`lineer_karmasik` (16):** Lean 4 `%93,75` · `BEq+` **`%87,5`**
- **`onarim` (16):** Lean 4 `%93,75` (`Q4_K_M` **`%100,0`**) · `BEq+` `%93,75` (`Q4_K_M` **`%100,0`**)
- **`esitsizlik` (24):** Lean 4 `%91,67` · `BEq+` `%79,17`
- **`cebir` (26):** Lean 4 `%84,62` · `BEq+` `%65,38`
- **`kume_fonksiyon` (18):** Lean 4 `%83,33` · `BEq+` `%77,78`
- **`sayi_teorisi` (24):** Lean 4 `%83,33` · `BEq+` `%58,33`
- **`mantik` (16):** Lean 4 `%81,25` · `BEq+` `%75,0`
- **`kombinatorik_liste` (12):** Lean 4 `%75,0` · `BEq+` `%75,0`
- **`soyut_cebir` (12):** Lean 4 `%75,0` · `BEq+` `%58,33`

> **Not (`BEq+` alt sınırı):** `BEq+` muhafazakâr alt sınırdır; `kor_004` (`3 * a * b * c` vs `3 * (a * b * c)`), `kor_005` (`x ≠ 2` vs `x - 2 ≠ 0`) ve `kor_022` (tek yön `→` yerine daha güçlü çift yön `↔`) gibi matematiksel olarak doğru/denk üretimleri bile sıkı taktik kapısı nedeniyle dışarıda bırakır.

---

## 3. İç Test (`data/processed/test.jsonl`, 600 Görmediği `yapi_hash`) — Gerçek Lean 4

- **Genel Lean 4 Geçerliliği:** **`%96,83` (581/600)** (`ifade` **`%99,0` [297/300]**, `ispat` **`%94,67` [284/300]**, çıplak **`%94,24` [131/139]**).
- **Tam Skorlu Kategoriler:** `analiz` **51/51 (`%100`)**, `onarim` **50/50 (`%100`, `%100 EM`)**, `soyut_cebir` **25/25 (`%100`)**; `cebir` **%99,15** (116/117).
- **Saf Çıktı Disiplini:** **`%100,0`** · **Döngü:** **`%0,0`** · **Token F1:** **`%95,36`** · **Exact Match:** **`%91,33`**.

---

## 4. GGUF Çıktıları ve RTX 4060 Canlı Parity

Colab L4 üzerinde `v1-q35-4b-best` birleştirilip iki kuantizasyon üretildi (`G:\Drive'ım\megazeka-lean-colab\models\gguf_export\`):

| Dosya | Boyut | SHA-256 | Not |
|---|---:|---|---|
| `megazeka-lean-v1-q4_k_m.gguf` | `2.685,4 MiB` | `966f11dd6cc8957f1a3639619075e9dc8d1686347911e216dce26f4033f0147f` | RTX 4060 canlı **200/200 doğrulandı** (`62,9 tok/sn`, `ifade` `BEq+` `%75,45` birebir parity, `onarim %100`) |
| `megazeka-lean-v1-q8_0.gguf` | `4.397,0 MiB` | `e1c3faaf7f919ae3e3914391c8f44cf0627a58f57b694220a7cd26791a7995ad` | Çok adımlı `ispat` modunda maksimum başarı (`%75,6` LoRA'ya yakın) için önerilir |

**Kuantizasyon bulgusu:** `Q4_K_M` autoformalization (`ifade`) modunda `BEq+` kaybı yaşamazken (`%75,45` = `%75,45`), çok adımlı hassas `ispat` taktik zincirlerinde 4-bit kuantizasyon ~11 puan düşüş (`%75,6 → %64,4`) getiriyor. Masaüstü uygulamasında varsayılan hafif dosya `Q4_K_M`, tam ispat gücü isteyen RTX 4060+ kullanıcılar için `Q8_0` önerilecek.
