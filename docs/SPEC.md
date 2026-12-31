# Megazeka-Lean — Tasarım ve Veri Sözleşmesi (v1.0)

**Amaç:** Türkçe matematik ifadelerini, eşitsizliklerini ve teoremlerini doğrudan derlenebilir **Lean 4 (Mathlib4)** koduna çeviren (`ifade` modu / Autoformalization) ve temel/orta düzey önermeleri `sorry` kullanmadan makine doğrulamalı kanıtlayabilen (`ispat` modu) yerel uzman model.

## Temel Kararlar (Mustafa Karatüm, 2026-12-31)
- **Taban model:** `Qwen/Qwen3.5-4B` (`unsloth/Qwen3.5-4B`, Apache 2.0), `enable_thinking=False`.
- **Sabit Lean Çekirdeği:** **`leanprover/lean4:v4.37.1`** + **Mathlib4 `v4.37.1`**. Ham, işlenmiş ve kör test verisinin tamamı gerçek Lean 4 + Mathlib4 çekirdeğiyle %100 derlenerek doğrulanır.
- **Kapsam:** İki modlu uzman — **`ifade`** (Türkçe → saf Lean 4 formal teorem imzası, `:= by sorry`) + **`ispat`** (Türkçe → saf Lean 4 teorem + eksiksiz makine doğrulamalı ispat, 0 `sorry`/0 `admit`/0 `axiom`).
- **Eğitim ortamı:** Google Colab Pro **NVIDIA L4 (24 GB, `bf16`)**. GGUF (`Q4_K_M`, `Q8_0`) dönüşümü ve HF yüklemesi Colab'da yapılır; yerel RTX 4060'a yalnız test edilecek GGUF çekilir. (Eğitime yalnız Mustafa onayıyla geçilir.)
- **Uygulama:** Model eğitimi sonrasında ayrı repo (`megazeka-lean-app`) — yerel `llama-server` + canlı Lean 4 derleyici doğrulamalı masaüstü uygulama.
- **Lisans:** Kodlar **MIT**, özgün veri kümesi ve eğitilen ağırlıklar **CC BY-NC-SA 4.0** (taban Apache 2.0 `LICENSE.Qwen3.5` korunur; 0 `CC BY-SA` kaynağı).

## Mod ve Biçim Sözleşmesi

### Ortak Saf Çıktı Kuralları
- Çıktı **yalnız saf Lean 4 bildiriminden** oluşur (`theorem`, `lemma`, gerekirse yardımcı `def`/`structure` veya `open ... in`).
- **`import Mathlib` eklenmez** (doğrulayıcı ve uygulama deterministik olarak tek `import Mathlib` başlığı altında derler).
- Markdown kod bloğu (```` ``` ````), sohbet öneki (`İşte`, `Here is`), Türkçe/İngilizce yorum paragrafı eklenmez.
- Her örnek tek başına `import Mathlib` + izole `namespace _Ex ... end _Ex` içinde sıfır hatayla derlenir.

### 1. `ifade` Modu (Autoformalization)
- **Sistem istemi (`SISTEM_IFADE`):** `src/ortak.py` içinde sabit.
- **Girdi:** Sözlü akademik Türkçe, klavye kısaltmalı Türkçe, dikte/yazım gürültülü Türkçe, LaTeX/sembol karışık Türkçe veya bozuk Lean 4 ifade onarım isteği.
- **Çıktı:** Geçerli Lean 4 + Mathlib4 teorem imzası; gövde `:= by sorry` ile biter.
- **Doğrulama:** Gerçek Lean 4 + Mathlib4 çekirdeği **0 hata** verir (yalnız beklenen `sorry` uyarısı).

### 2. `ispat` Modu (Formal İfade + Eksiksiz İspat)
- **Sistem istemi (`SISTEM_ISPAT`):** `src/ortak.py` içinde sabit.
- **Girdi:** Türkçe matematik önermesi / teoremi + ispat isteği, ya da hatalı Lean 4 ispatını düzeltme isteği.
- **Çıktı:** Geçerli Lean 4 + Mathlib4 teorem + eksiksiz taktik ispatı (`ring`, `linarith`, `nlinarith`, `omega`, `norm_num`, `positivity`, `field_simp`, `simp`, `tauto`, `decide`, `rcases`, `obtain`, `intro`, `constructor`, `exact`, `apply`, `rw`, `calc`, `induction`, `ext`, `funext`, `by_contra`, `push_neg`, `use`, `have`, `gcongr`).
- **Doğrulama:** Gerçek Lean 4 + Mathlib4 çekirdeği **0 hata VE 0 `sorry` uyarısı** verir; `sorry`, `admit`, `axiom`, `native_decide` yasaktır.

### 3. Çıplak Girdi (Sistem Mesajı Yok, ~%22)
- Eğitim verisinin ~%22'si sistem mesajı olmadan (`[user, assistant]`) paketlenir.
- Çıplak girdide kullanıcı "ispatla / kanıtla / ispatıyla yaz / kanıtını ver" türü ispat talebi içeriyorsa `ispat`, yalın matematik ifadesi veya çeviri talebi ise `ifade` üretilir.

## JSONL Şeması

Ham veri (`data/raw/*.jsonl`):
```json
{
  "id": "benzersiz_id",
  "mod": "ifade | ispat",
  "kategori": "cebir | esitsizlik | sayi_teorisi | mantik | kume_fonksiyon | dizi_toplam | analiz | lineer_karmasik | soyut_cebir | kombinatorik_liste | onarim",
  "stil": "sozel | klavye | gurultulu | karma | onarim",
  "girdi": "Türkçe kullanıcı girdisi",
  "cikti": "Altın Lean 4 çıktısı",
  "kaynak": "ast | dogal_p01 | ..."
}
```

İşlenmiş veri (`data/processed/{train,val,test}.jsonl`):
```json
{
  "id": "tr_00001",
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "..."}
  ],
  "meta": {
    "kaynak_id": "...",
    "mod": "ifade",
    "kategori": "esitsizlik",
    "stil": "sozel",
    "ciplak": false,
    "kaynak": "ast",
    "yapi_hash": "..."
  }
}
```

## Doğrulama ve 3 Katmanlı Sızıntı Engeli
1. **Gerçek Lean 4 + Mathlib4 Derlemesi (`src/lean_derle.py`):** Toplu önbellekli (`import Mathlib` dosya başına 1 kez) paralel worker'larla tüm `train`, `val`, `test` ve `eval/kor_test.jsonl` örnekleri gerçek Lean 4 `v4.37.1` çekirdeğinden %100 geçirilir.
2. **Anlamsal Eşdeğerlik (`BEq+`, `src/olc.py`):** Değerlendirmede yalnız "derlendi mi?" değil, üretilen teorem önermesiyle referans teorem önermesinin hafif deterministik taktiklerle çift yönlü denkliği (`P_pred ↔ P_gold`) gerçek Lean 4 çekirdeğinde test edilir.
3. **Kör Test İzolasyonu:** `eval/kor_test.jsonl` (200 örnek: 110 `ifade` + 90 `ispat`, ~%22 çıplak) eğitim verisini görmeyen ayrı ajan tarafından yazılır, gerçek Lean 4'te 200/200 doğrulanır, dondurulur (`eval/kor_test.sha256`), ve 3 katmanlı dışlama duvarıyla (birebir girdi, birebir çıktı, 5-gram yakınlık) `train/val/test`'ten %100 yalıtılır.
