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
   ├─ 3. Deterministik guard/rota sinyalleri + Gemini JSON niyet ve parametre çıkarımı:
   │       dose / safety / research / exposure / unknown
   │
   ├─ research → AI/RAG makalelerinde arama → evidence gate → Gemini ile kaynaklı cevap
   │
   └─ dose → 4. Girdi doğrulama (Gemini çıktısı metindeki sayılarla çapraz kontrol)
             5. Eksik bilgi kontrolü (yaş ve kilo yoksa hesap yapılmaz)
             6. Her ilaç için ayrı: Python doz hesabı → TİTCK KÜB karşılaştırması
             7. Klinik kaynaklarda kanıt araması (RAG)
             8. Gemini ile sınırlandırılmış açıklama + güvenlik profili + kaynak pasajlar
```

Temel tasarım kararı: **LLM doz hesaplamaz.** Sayısal doz Python kurallarında hesaplanır. Gemini isteği yapılandırmaya ve hesaplanmış sonucu kaynaklarla sınırlı biçimde açıklamaya yardımcı olur; Python sonucu değiştirmemesi için açıklama promptu ve çıktı akışı sınırlandırılmıştır. Araştırma rotasında kanıt yetersizse evidence gate kaynaklandırılmamış yanıtı engeller.

## Desteklenen ilaçlar

| İlaç | Endikasyon | Kaynak makale sayısı |
|---|---|---|
| Parasetamol | Ateş / ağrı | 2 |
| İbuprofen | Ateş / ağrı | 2 |
| Amoksisilin | Toplum kökenli pnömoni (CAP), akut otitis media (AOM) | 2 |

## Flask arayüzü ve kullanıcı akışları

Flask uygulaması `app.py` içindedir. `templates/index.html`, `static/style.css` ve `static/script.js` arayüzü oluşturur. Ana sayfada yapılandırılmış doz formu ve serbest metin soru alanı bulunur. `POST /hesapla` yaş, yaş birimi, kilo, ilaç ve amoksisilin için endikasyon verilerini alır; `POST /soru` serbest metin akışını `academic_pediatric_agent` işlevine iletir. `POST /kontrol` (arayüzde "Rejim Kontrolü" bölümü) önerilen tek dozu ve günlük doz sayısını sınırlarla karşılaştırır; geçersiz girdiyi reddeder, yaş/kilo sınırlarında uyarır. Düşük dozu denetlemez. Girdi sınırları yaş için 0–18 yıl (0–215 ay), kilo için 0–150 kg; soru uzunluğu en fazla 2000 karakterdir.

## Sistem mimarisi

![Pediatrik Klinik Asistan sistem mimarisi](docs/mimari.jpg)

Görsel kavramsal mimariyi gösterir; kodun birebir servis/topoloji diyagramı değildir. `app.py` HTTP uç noktalarını ve Flask yanıtlarını yönetir; `Proje.py` ajan yönlendirmesini, PDF hazırlama/aramanın önemli bölümünü, deterministik hesaplamayı ve test kiplerini içerir. PDF'ler yerel klasörden okunur; eksik klinik makaleler ilk çalıştırmada PMC açık veri deposundan indirilebilir. Canlı PubMed/PMC araması yoktur. TİTCK katmanı, kodda seçilmiş ürünler için tanımlı KÜB/KT özetleri ve bağlantılarıdır.

## RAG veri hazırlama ve retrieval

PDF metni `pypdf` ile çıkarılır, metin parçalarına (chunk) ayrılır ve her parçanın kaynak, başlık ve sayfa bilgisi metaveri olarak tutulur. Klinik ve AI/RAG belgeleri ayrı kümelerde işlenir. Çok dilli `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` modeli normalize edilmiş vektörler üretir. Sorgu vektörleriyle benzerlik sıralaması yapılır; sonuçlar kaynak pasajları ve bağlantı bilgileriyle sunulur. AI/RAG kümesinde kaynak çeşitliliği sınırı uygulanır. AI/RAG parçalama token tabanlıdır: güncel raporda en uzun parça 113 token, model sınırı 128 ve sınırı aşan parça oranı %0 ölçülmüştür.

Güncel raporda klinik küme 1.304, AI/RAG kümesi 1.824 chunk olarak verilmiştir; AI/RAG embedding sayısı 1.824'tür. Kod embeddingleri `.npz` dosyalarında önbelleğe alabilir ve çalışma sırasında belleğe yükler. Bu, kalıcı/harici vektör veri tabanı olduğu anlamına gelmez.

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

**AI / RAG / LLM makaleleri (9)** — `pediatrik_rag/` klasörünün köküne konur ve araştırma sorularında (`research` niyeti) kullanılır. Bu küme sağlıkta RAG/LLM, halüsinasyon, ilaç hataları ve karar destek literatürü içindir; klinik kaynaklardan ayrıdır ve doz kurallarının doğrudan kaynağı olarak gösterilmez.

## Pediatrik doz hesaplama

Desteklenen ilaç ve endikasyonlar için doz kuralları Python tarafında uygulanır; yaş/kilo doğrulaması, tek doz ve günlük aralıklar, günlük üst sınırlar ve bazı yaş/kilo kısıtları hesaplama akışının parçasıdır. Amoksisilin için CAP ve AOM ayrımı bulunur. Çoklu ilaç isteğinde her ilaç ayrı değerlendirilir. Gemini sayısal sonucu üretmez veya hesaplama katmanının yerine geçmez.

## TİTCK KÜB/KT karşılaştırması

Hesaplanan aralık, `Proje.py` içindeki seçilmiş ürün bazlı TİTCK KÜB/KT özetleri ve bağlantılarıyla deterministik kurallarla karşılaştırılır; fark veya ürün/yaş/kilo sınırı varsa uyarı döndürülebilir. KÜB/KT bilgisi ürüne özeldir; aynı etkin maddeye ait ürünlerin doz ve yaş sınırları değişebilir. Bu katman tüm ürünleri kapsamaz. 8/8 otomatik test sonucu bağımsız hekim/eczacı onayı değildir; raporda uzman incelemesinin yapılmadığı belirtilir.

## Güvenlik katmanı

Olası gerçekleşmiş maruziyet/aşırı doz anlatımı doz hesaplama akışından önce ele alınır. Guard ve kurala dayalı aşım kontrolleri, test vakalarındaki beklenen sınıflamayı ölçer. Girdi doğrulama Gemini'nin yaş/kilo çıkarımını metindeki sayılarla karşılaştırır; belirsiz ya da eksik alanlarda hesaplama durdurulabilir. Evidence gate, araştırma yanıtı öncesinde kaynak yeterliliğini denetler. Bunlar yazılım kontrolleridir ve klinik güvence sağlamaz.

## Proje yapısı

```
.
├── app.py                 # Flask uygulaması (/, /hesapla, /soru, /kontrol)
├── Proje.py               # RAG, doz hesaplayıcı, TİTCK kontrolü, Gemini ajanı, testler
├── requirements.txt
├── templates/
│   └── index.html
├── static/
│   ├── script.js
│   └── style.css
├── test_research_evidence.py
├── test_faithfulness_audit.py
└── pediatrik_rag/
    ├── degerlendirme_raporu.json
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

> **PDF çıkarımı yedeği:** `pip install fonttools` önerilir; bazı PDF'ler için
> Poppler gereklidir (poppler-windows zip → `Library\bin` → PATH).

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

## Test ve değerlendirme altyapısı

`python Proje.py --eval` Gemini anahtarı gerektirmeyen hesaplama, aşırı doz, JSON doğrulama, çoklu ilaç, retrieval, etiketli RAG ve otomatik KÜB karşılaştırma kontrollerini çalıştırıp `pediatrik_rag/degerlendirme_raporu.json` raporunu üretir. `python Proje.py --test` canlı Gemini niyet sınıflandırması ve sayısal sadakat gibi model erişimi gerektiren kontrolleri de çalıştırır. `test_research_evidence.py` evidence gate ve etiketli retrieval ölçüm mantığına yönelik birim testlerini; `test_faithfulness_audit.py` sayısal sadakat denetiminin birim ayrımı ve kategori raporlamasına yönelik birim testlerini içerir.

## API uç noktaları

| Yöntem | Yol | Açıklama |
|---|---|---|
| `GET` | `/` | Web arayüzü |
| `POST` | `/hesapla` | `yas`, `yas_birimi` (`yil`/`ay`), `kilo`, `ilac`, `endikasyon` (amoksisilin için `cap`/`aom`) ile doz hesaplar |
| `POST` | `/soru` | Serbest metin soru (en fazla 2000 karakter) |
| `POST` | `/kontrol` | `drug` (`paracetamol`/`ibuprofen`/`amoxicillin`), `weight_kg`, `age_months`, `single_mg`, `doses_per_day`, `indication` (amoksisilin için `cap`/`aom`) ile önerilen rejimi denetler |

Giriş sınırları: yaş 0–18 yıl (veya 0–215 ay), kilo 0–150 kg.

## Teknolojiler

Python, Flask, Google Gemini (`google-genai`), `sentence-transformers`, PyTorch, `pypdf`, `boto3`, NumPy.

## Değerlendirme Sonuçları (23.12.2026)

| Metrik | Sonuç |
|--------|-------|
| Klinik parça sayısı | 1304 |
| AI/RAG parça sayısı | 1824 |
| AI/RAG gömme sayısı | 1824 (parça = gömme ✅) |
| Token kesilmesi | %0 (ort. 98, maks 113 / 128 token) |
| Etiketlenmiş RAG hit@8 | TR %100 (MRR 0.64), EN %100 (MRR 0.69) |
| AI/RAG araştırma soruları hit@5 | %100 (5/5) |
| Maruziyet guardrail (36 cümle) | TP=17 FP=0 FN=0 TN=19 → %100/%100 |
| Hoca seti (6 pozitif) | Duyarlılık %100 |
| Dış set (23 cümle) | İlk ölçüm %73 → kalıp genişletme sonrası %100 (bağımsız sayılmaz) |
| Bağımsız TİTCK KÜB doğrulama | 8/8 = %100 |
| Niyet sınıflandırma | 36 vaka: guard %100, Gemini ham %100 (17/17), nihai %100 |
| Sayısal sadakat (eski kabul kuralı) | 66/66 = %100 |
| Çoklu ilaç vakaları | 11/11 |
| Benzerlik eşiği kalibrasyonu | 0.10–0.40 arasında sonuç değişmedi, hit@8=%100 (18/18); ayırt edici değil. Kodda kullanılan eşik: 0.25 |
| Bağımsız doz doğrulama (Excel) | 64/64 = %100 |
| Import yan etkisi | 0 (anahtar/print/client yok) |

Etiketli RAG kümesinde 20 sorunun 18'i değerlendirilebilir: Türkçe 10/11, İngilizce 8/9. İki soru beklenen kaynak etiketi bulunmadığı için puanlanabilir kümenin dışında kalır. Hit@8, beklenen makalenin ilk sekizde bulunup bulunmadığını; MRR (Mean Reciprocal Rank), bulunduğu sıranın tersini ortalama olarak ölçer. %100 hit@8 klinik yanıtların doğruluğunu değil, bu kümedeki kaynak getirimini gösterir.

Sayısal sadakatteki **66/66**, 20 test vakasının Gemini açıklamalarından çıkarılan 66 sayının eski kabul kuralından geçtiğini bildirir. Bu ölçüm klinik doz doğruluğu, kaynak doğruluğu veya bağımsız klinik doğrulama değildir. Birim/kategori ayrımlı yeni denetim mekanizmasıyla ölçülmüş bir oran henüz raporlanmamaktadır. Canlı Gemini sonuçları servis/model yanıtlarına göre tekrar çalıştırmalarda değişebilir.

## Sınırlamalar ve gelecek çalışmalar

- Yalnızca parasetamol, ibuprofen ve amoksisilin ile sınırlı endikasyonlar kapsanır.
- Sistem klinik olarak doğrulanmamıştır; gerçek hasta bakımında kullanılmamalıdır.
- Ürün formülasyonu ve hacim/mL hesabı kapsam dışıdır.
- İlaç etkileşimleri kapsamlı değerlendirilmez; alerji ve hastaya özgü tüm kontrendikasyonlar ele alınmaz.
- TİTCK KÜB/KT özetleri seçilmiş ürünlere aittir; uzman incelemesi yapılmamıştır.
- 40 kg üstü tavanlar (ibuprofen 400/1600 mg, amoksisilin 3000 mg) KÜB ifadelerinden türetilmiştir, doğrudan alıntı değildir. İbuprofen 1600 mg türetmesi juvenil romatoid artrit dozuna (40 mg/kg/gün) dayanır; ağrı/ateş için kullanılan günlük sınır 30 mg/kg'dır.
- RAG ve test sonuçları sınırlı test kümelerine bağlıdır, klinik doğruluk kanıtı değildir.
- Gelecekte kaynak/ilaç kapsamı genişletilebilir; uzman incelemesi ve bağımsız klinik değerlendirme ayrıca gereklidir.

## Akademik ve tıbbi sorumluluk

- Bu proje bir ders projesi ve **eğitim/araştırma prototipidir**; **eğitim ve araştırma amacıyla** hazırlanmıştır.
- Sistem **klinik olarak doğrulanmamıştır** ve hiçbir sağlık kurumu veya hekim tarafından onaylanmamıştır.
- Çıktılar **tıbbi tavsiye, teşhis veya tedavi önerisi değildir**; hekim ya da eczacı görüşünün yerine geçmez.
- **Gerçek hasta bakımında, ilaç dozu belirlemede veya acil durumlarda kullanılmamalıdır.**
- Doz değerleri deterministik kurallarla hesaplansa da kural tabloları ve KÜB özetleri hatalı veya güncelliğini yitirmiş olabilir. Mutlaka ilacın güncel KÜB/prospektüsüyle ve kaynak PDF'lerle doğrulanmalıdır.
- Gemini tarafından üretilen açıklamalar hata içerebilir; canlı serviste geçici 503 hatası görülmüş ve model yanıtlarının değişebileceği kaydedilmiştir.
- TİTCK karşılaştırması seçilmiş ürünlere ait kodlanmış otomatik kaynak değerlerini karşılaştırır; 8/8 geçmesi bağımsız klinik doğrulama veya hekim/eczacı incelemesi değildir. Otomatik testler uzman hekim/eczacı incelemesinin yerine geçmez; uzman incelemesi henüz yapılmamıştır.
- Zehirlenme veya aşırı doz şüphesinde beklemeden bir sağlık kuruluşuna başvurun veya Ulusal Zehir Danışma Merkezi'ni (114) arayın.

## Projeye katkı sağlayanlar

Pediatrik Klinik Asistan projesinin geliştirilmesine iki geliştirici eşit katkı sağlamıştır.

- **Umut Yavuz** — [@umutships](https://github.com/umutships)
- **Yücesin Türkkuşu** — [@yucesin](https://github.com/yucesin)
