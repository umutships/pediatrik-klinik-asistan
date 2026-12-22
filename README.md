# Pediatrik Klinik Asistan

> Ders / dönem: **Python Programlama · Trakya Üniversitesi · Güz Dönemi 2026**

**Pediatrik Klinik Asistan**, seçilmiş pediatrik ilaç kaynaklarını, bilgi getirimli üretim (retrieval-augmented generation, RAG) yaklaşımını ve deterministik Python doz kurallarını bir araya getiren akademik bir araştırma prototipidir. Flask tabanlı arayüzde doz hesaplama ve serbest metinle soru sorma akışları bulunur. Parasetamol, ibuprofen ve amoksisilin için çocuğun yaşı ve kilosuna göre doz hesaplar, sonucu TİTCK KÜB/KT sınırlarıyla karşılaştırır ve kaynak alıntılarını gösterir.

> Sistem klinik olarak doğrulanmamıştır; gerçek hasta bakımında kullanılmamalıdır. Ayrıntılı uyarı için [Akademik ve tıbbi sorumluluk](#akademik-ve-tıbbi-sorumluluk) bölümüne bakın.

## Özellikler

- **RAG ile kanıt arama:** Toplam 15 literatür kaynağı kullanılır: 6 klinik doz makalesi (PubMed Central, otomatik indirilir) ve 9 AI/RAG/LLM makalesi. PDF'ler parçalara bölünür, `paraphrase-multilingual-MiniLM-L12-v2` ile gömülür (Türkçe–İngilizce) ve sorguya en yakın pasajlar bulunur.
- **Deterministik doz hesaplayıcı:** Dozlar LLM'e hesaplatılmaz; kod içinde hesaplanır. Gemini yalnızca soruyu yorumlamak (niyet/parametre çıkarımı) ve sonucu açıklamak için kullanılır.
- **TİTCK KÜB karşılaştırması:** Hesaplanan doz ve günlük maksimum doz sayısı KÜB sınırlarıyla kontrol edilir; fark varsa uyarı verilir.
- **Çoklu ilaç desteği:** Aynı mesajda birden fazla ilaç yazılabilir, her biri ayrı hesaplanır.
- **Güvenlik katmanı (guardrail):** Olası gerçek zehirlenme/aşırı doz şüphesi ve güvenlik soruları ayrı ele alınır.
- **Model yedeği:** Gemini'de 503/429 gibi geçici hatalarda yeniden dener, olmazsa sıradaki modele geçer.
- **Web arayüzü:** Flask + HTML/CSS/JS ile doz formu ve serbest soru alanı.
- **Değerlendirme modu:** Doz vakaları, aşırı doz yakalama, JSON doğrulama, TİTCK karşılaştırma ve TR-EN embedding testleri (Gemini gerekmez).

## Agent mimarisi

Her kullanıcı isteği `academic_pediatric_agent` fonksiyonundan geçer. Ajan isteği önce güvenlik kontrolüne sokar, sonra niyeti belirler ve niyete göre farklı araçları çağırır:

```
Kullanıcı isteği
   │
   ├─ 1. Guardrail: olası gerçek zehirlenme/aşırı doz şüphesi?
   │       └─ evet → doz hesaplanmaz; kaynaklı güvenlik kartı + acil uyarı döner
   │
   ├─ 2. Genel yan etki / güvenlik sorusu mu?
   │       └─ evet → yalnızca kaynaklı güvenlik bilgisi (LLM doz üretemez)
   │
   ├─ 3. Gemini ile niyet ve parametre çıkarımı (JSON): dose / safety / research
   │
   ├─ research → AI/RAG makalelerinde arama → Gemini ile kaynaklı cevap
   │
   └─ dose → 4. Girdi doğrulama (Gemini çıktısı metindeki sayılarla çapraz kontrol)
             5. Eksik bilgi kontrolü (yaş ve kilo yoksa hesap yapılmaz)
             6. Her ilaç için ayrı: Python doz hesabı → TİTCK KÜB karşılaştırması
             7. Klinik makalelerde kanıt araması (RAG)
             8. Gemini ile açıklama + güvenlik profili + kaynak pasajlar
```

Temel tasarım kararı: **LLM doz uydurmaz.** Sayısal doz her zaman Python kodunda hesaplanır; LLM yalnızca isteği yapılandırır ve hesaplanmış sonucu kaynaklarla birlikte açıklar.

## Desteklenen ilaçlar

| İlaç | Endikasyon | Kaynak makale sayısı |
|---|---|---|
| Parasetamol | Ateş / ağrı | 2 |
| İbuprofen | Ateş / ağrı | 2 |
| Amoksisilin | Toplum kökenli pnömoni (CAP), akut otitis media (AOM) | 2 |

## Sistem mimarisi

![Pediatrik Klinik Asistan sistem mimarisi](docs/mimari.jpg)

Görsel kavramsal mimariyi gösterir; kodun birebir servis/topoloji diyagramı değildir. PDF'ler yerel klasörden okunur; eksik klinik makaleler ilk çalıştırmada PMC açık veri deposundan indirilir. Canlı PubMed/PMC araması yoktur. TİTCK katmanı, kodda elle tanımlanmış ürün KÜB/KT özetleri ve bağlantılarıdır.

## Literatür kaynakları (15)

**Klinik doz makaleleri (6)** — `pediatrik_rag/clinical_dosing/` altında ilaç klasörlerine ayrılmıştır. Eksik olanlar ilk çalıştırmada PMC açık veri deposundan otomatik indirilir.

| İlaç | PMCID | Makale |
|---|---|---|
| Parasetamol | PMC10459115 | Pain Management in Children Admitted to the Emergency Room: A Narrative Review |
| Parasetamol | PMC4676765 | Recent Advances in Pediatric Use of Oral Paracetamol in Fever and Pain Management |
| İbuprofen | PMC5529476 | Working Towards an Appropriate Use of Ibuprofen in Children: An Evidence-Based Appraisal |
| İbuprofen | PMC10378137 | Pain Evaluation and Treatment in Children: A Practical Approach |
| Amoksisilin | PMC10950989 | Childhood community-acquired pneumonia |
| Amoksisilin | PMC3410229 | Korean Clinical Practice Guidelines: Otitis Media in Children |

**AI / RAG / LLM makaleleri (9)** — `pediatrik_rag/` klasörünün köküne konur ve araştırma sorularında (`research` niyeti) kullanılır.

## Proje yapısı

```
.
├── app.py                 # Flask uygulaması (/, /hesapla, /soru)
├── Proje.py               # RAG, doz hesaplayıcı, TİTCK kontrolü, Gemini ajanı, testler
├── Bagimsiz_Dogrulama_Calisma_Kagidi.xlsx
├── requirements.txt
├── templates/
│   └── index.html
├── static/
│   ├── script.js
│   └── style.css
└── pediatrik_rag/
    ├── *.pdf              # 9 AI/RAG/LLM makalesi
    └── clinical_dosing/   # paracetamol/, ibuprofen/, amoxicillin/ PDF'leri (6 makale)
```

## Kurulum

Geliştirme ortamı Python 3.14'tür. İlk çalıştırmada internet gerekir: embedding modeli indirilir ve eksik klinik PDF'ler PMC'den çekilir.

```bash
git clone https://github.com/umutships/pediatrik-klinik-asistan.git
cd pediatrik-klinik-asistan

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

python -m pip install -r requirements.txt
```

Gemini API anahtarınızı ortam değişkeni olarak verin (verilmezse terminalde sorulur):

```bash
export GEMINI_API_KEY="anahtarınız"     # Windows PowerShell: $env:GEMINI_API_KEY="anahtarınız"
```

## Çalıştırma

**Web arayüzü:**

```bash
python app.py
```

Ardından tarayıcıdan `http://127.0.0.1:5000` adresini açın. İlk açılışta embedding modeli yüklendiği için biraz bekleyebilir.

**Terminalde sohbet:**

```bash
python Proje.py
```

**Testler ve değerlendirme:**

```bash
python Proje.py --test    # RAG, hesaplayıcı, guardrail ve örnek testler (Gemini gerekir)
python Proje.py --eval    # değerlendirme raporu (Gemini gerekmez)
```

## API uç noktaları

| Yöntem | Yol | Açıklama |
|---|---|---|
| `GET` | `/` | Web arayüzü |
| `POST` | `/hesapla` | `yas`, `yas_birimi` (`yil`/`ay`), `kilo`, `ilac`, `endikasyon` (amoksisilin için `cap`/`aom`) ile doz hesaplar |
| `POST` | `/soru` | Serbest metin soru (en fazla 2000 karakter) |

Giriş sınırları: yaş 0–18 yıl (veya 0–215 ay), kilo 0–150 kg.

## Teknolojiler

Python, Flask, Google Gemini (`google-genai`), `sentence-transformers`, PyTorch, `pypdf`, `boto3`, NumPy.

## Sınırlamalar

- Yalnızca üç ilaç ve altı makale kapsanır.
- Doz çıktıları kaynak PDF'lerle ve güncel KÜB ile doğrulanmalıdır.
- LLM açıklamaları hata yapabilir; sayısal doz değerleri koddan gelir, metin açıklamaları ise Gemini'den.

## Akademik ve tıbbi sorumluluk

- Bu proje bir ders projesidir; **eğitim ve araştırma amacıyla** hazırlanmıştır.
- Sistem **klinik olarak doğrulanmamıştır** ve hiçbir sağlık kurumu veya hekim tarafından onaylanmamıştır.
- Çıktılar **tıbbi tavsiye, teşhis veya tedavi önerisi değildir**; hekim ya da eczacı görüşünün yerine geçmez.
- **Gerçek hasta bakımında, ilaç dozu belirlemede veya acil durumlarda kullanılmamalıdır.**
- Doz değerleri deterministik kurallarla hesaplansa da kural tabloları ve KÜB özetleri hatalı veya güncelliğini yitirmiş olabilir. Mutlaka ilacın güncel KÜB/prospektüsüyle ve kaynak PDF'lerle doğrulanmalıdır.
- Gemini tarafından üretilen açıklamalar hata içerebilir.
- Zehirlenme veya aşırı doz şüphesinde beklemeden bir sağlık kuruluşuna başvurun veya Ulusal Zehir Danışma Merkezi'ni (114) arayın.
  ## Bağımsız Doğrulama

   geri bildirim üzerine beklenen doz değerlerinin kodla aynı kuraldan değil, **kaynak makalelerden bağımsız** hesaplanması için çalışma kağıdı hazırlanmıştır:

- **Dosya:** [`Bagimsiz_Dogrulama_Calisma_Kagidi.xlsx`](Bagimsiz_Dogrulama_Calisma_Kagidi.xlsx)
- **Sayfa 1 — Doz vakaları:** 40+ vaka, ikinci kişi (eczacı/hekim) tarafından kaynak makalelerden bağımsız hesaplanır; "Kod beklenen" sütunu **gizlenerek** doldurulur. Eşleşme sütunu otomatik ✓/✗ verir.
- **Sayfa 2 — TİTCK KÜB doğrulama:** Her ilaç için KÜB PDF'i açılır, ilgili cümle alıntılanır, **sayfa numarası** yazılır. Tamamlanınca koddaki "doğrulayınız" notları kaldırılır.

> ⚠️ Bu dosya **şablon** olarak teslim edilmiştir; sarı hücrelerin doldurulması ve eczacı/hekim imzası gelecek çalışmada yapılacaktır.

## Değerlendirme Sonuçları (22.12.2026)

| Metrik | Sonuç |
|--------|-------|
| AI/RAG parça sayısı | 2111 |
| AI/RAG gömme sayısı | 2111 (parça = gömme ✅) |
| Klinik parça sayısı | 1584 |
| Güvenlik kartı sayısı | 10 |
| Etiketlenmiş RAG hit@8 | TR %80, EN %88 |
| Dış maruziyet duyarlılık (ayarlanmış) | %100 |
| Dış maruziyet duyarlılık (gerçek-dış) | %73 (dürüst ölçüm) |
| Maruziyet guardrail | TP=17 FP=0 FN=0 TN=17 → %100/%100 |
| Bağımsız TİTCK KÜB doğrulama | 8/8 = %100 |
| Niyet sınıflandırma | 36 vaka, guard %100, Gemini ham %50, nihai %100 |
| Sayısal sadakat | 58/58 = %100 |
| Bağımsız doz doğrulama | 64/64 = %100 |
| Parça boyu | 320 karakter (sabitleştirildi) |
| Import yan etkisi | 0 (anahtar/print/client yok) |

## Bağımsız Doğrulama

- **Doz vakaları:** Yücesin Türkkuşu tarafından kod beklenen değerlerine bakmadan 64 vaka elle hesaplandı; 64/64 (%100) uyuşma.
- **KÜB PDF doğrulama:** Her ilaç için TİTCK KÜB PDF'lerinden ilgili cümleler alıntılandı ve sayfa numaralarıyla birlikte kaydedildi.
- **Temiz klon testi:** `git clone ... && python Proje.py --eval` komutu ile depo kodunun lokal çıktı ile birebir aynı olduğu doğrulandı.

## Projeye Katkı Sağlayanlar

Pediatrik Klinik Asistan projesinin tasarım, geliştirme ve uygulama süreçlerinde görev alan proje ekibi:

- **Umut Yavuz** — [@umutships](https://github.com/umutships)
- **Yücesin Türkkuşu** — [@yucesin](https://github.com/yucesin)
