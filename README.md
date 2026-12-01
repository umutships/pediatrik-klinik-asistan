# Pediatrik Klinik Asistan

**Pediatrik Klinik Asistan**, seçilmiş pediatrik ilaç kaynaklarını, Retrieval-Augmented Generation (RAG) yaklaşımını ve deterministik Python doz kurallarını bir araya getiren üniversite düzeyinde bir araştırma prototipidir. Flask tabanlı web arayüzünde doz hesaplama ve serbest metinle soru sorma akışları bulunur.

> **Kısa özet:** Uygulama, parasetamol, ibuprofen ve belirli endikasyonlarda amoksisilin için sınırlı kural tabanlı doz hesaplamaları yapar; seçilmiş PDF kaynaklarından metin parçaları getirir ve Gemini ile açıklama üretir. Sistem klinik olarak doğrulanmış değildir ve gerçek hasta bakımında kullanılmamalıdır.

## Proje hakkında

Proje, pediatrik ilaç bilgisi sorularına yanıt üretirken dil modelinin serbest hesaplama yapması yerine şu bileşenlerin birlikte kullanılmasını araştırır:

- PDF kaynaklarından çıkarılmış metinler üzerinde anlamsal arama (Semantic Search),
- yaş, kilo ve ilaç bilgilerinin doğrulanması,
- doz aralıklarının Python kurallarıyla hesaplanması,
- Gemini’nin hesaplama sonucunu değiştirmemesi için kısıtlanan açıklama üretimi,
- seçilmiş Türkiye İlaç ve Tıbbi Cihaz Kurumu (TİTCK) ürün bilgileriyle karşılaştırma.

Kaynakların bulunması veya bir yanıtın kaynak alıntısı içermesi, yanıtın klinik olarak doğru ya da kapsamlı olduğunu tek başına kanıtlamaz.

## Problem tanımı

Pediatrik doz soruları yaş, kilo, endikasyon, ilaç formu ve günlük üst sınırlar gibi değişkenlere bağlıdır. Büyük dil modellerinin (Large Language Model, LLM) ürettiği sayılar ve açıklamalar hata veya kaynak dışı bilgi içerebilir. Proje, bu riskleri araştırma kapsamında ele almak için metin tabanlı kaynak erişimini deterministik hesaplamalardan ayıran bir prototip sunar.

## Projenin amacı

Amaç, dar kapsamlı bir pediatrik ilaç senaryosunda kaynak getirimi, yapılandırılmış bilgi çıkarımı, Python hesaplaması ve dil modeli açıklamasının nasıl birleştirilebileceğini göstermek ve bu davranışları kod içindeki değerlendirme vakalarıyla incelemektir. Proje klinik bir karar motoru veya tıbbi ürün olarak tasarlanmamıştır.

## Temel özellikler

- Türkçe web arayüzünde doz hesaplama ve sohbet sekmeleri.
- `/hesapla` ve `/soru` uç noktaları üzerinden Flask ile JSON iletişimi.
- Sorgu niyetinin doz, güvenlik veya araştırma olarak yönlendirilmesi.
- Kilo ve yaşın metinden bağımsız olarak çıkarılan değerlerle çapraz kontrolü.
- Seçilmiş kaynaklara dayalı parasetamol, ibuprofen ve amoksisilin hesaplamaları.
- Klinik ve yapay zekâ/RAG PDF kaynak kümelerinde yoğun embedding araması.
- Gemini ile yapılandırılmış alan çıkarımı ve kaynakla sınırlı açıklama üretimi.
- Kodda tanımlanmış TİTCK KÜB/KT karşılaştırma ve uyarıları.
- Şüpheli gerçek ilaç maruziyeti ve genel güvenlik soruları için ayrı akışlar.
- `Proje.py` içinde doz, doğrulama, çoklu ilaç, aşırı doz kontrolü ve embedding değerlendirme rutinleri.

## Kullanılan teknolojiler

| Alan | Kullanılan teknoloji |
| --- | --- |
| Sunucu tarafı | Python ve Flask |
| Kullanıcı arayüzü | HTML, CSS ve JavaScript |
| PDF metin çıkarma | `pypdf` |
| Embedding ve anlamsal arama | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, NumPy |
| Üretken model | Google Gen AI SDK ve Gemini |
| Eksik klinik PDF’leri edinme | PMC açık erişim S3 kovasına imzasız erişim için `boto3` |
| Değerlendirme raporu | Python ve JSON |

## Sistem mimarisi

![Pediatrik Klinik Asistan sistem mimarisi](docs/mimari.jpg)

Görsel; kullanım ortamı, ajan/LLM orkestrasyonu, işlem akışı, araçlar, veri kaynakları ve akademik prototip sınırlarını özetler. Bu, kodun birebir servis/topoloji diyagramı değil, kavramsal bir mimari görünümüdür. Kod PDF’leri yerel kaynak kümelerinden okur; eksik dosyalar `sources.json` içindeki resmi yayıncı veya PMC açık erişim kaynaklarından edinilir. Canlı PubMed/PMC araması yoktur. TİTCK katmanı çevrimiçi servis değil, kodda tanımlı ürün KÜB/KT özetleri ve bağlantılarıdır. PDF dosyaları indirme sırasında edinilir ve Git dışında tutulur.

## Ajan ve orkestrasyon katmanı

Ajan işlevi `Proje.py` içindeki `academic_pediatric_agent` fonksiyonudur. Akış sırası özetle şöyledir:

1. Metin gerçek bir yanlışlıkla ilaç alımına benziyorsa, doz hesabından ve Gemini niyet çıkarımından önce uyarı ve uygun güvenlik profili döndürülür.
2. Genel yan etki/aşırı kullanım soruları, doz hesaplamasından ayrı güvenlik yanıtına yönlendirilir.
3. Diğer sorularda Gemini’den JSON biçiminde niyet, ilaç, endikasyon, kilo ve yaş bilgileri istenir.
4. Sayısal alanlar, kullanıcı metninden regex ile bağımsız çıkarılan yaş ve kilo değerleriyle doğrulanır.
5. Araştırma niyetinde `ai_evidence`; doz niyetinde desteklenen ilaç ve endikasyona göre klinik kaynak kümesi kullanılır.
6. Doz sayıları Python kurallarında hesaplanır. Gemini yalnızca hesap sonucu ve getirilen kaynaklarla sınırlı açıklama üretmek üzere çağrılır.

Gemini model seçimi modül yüklenirken aday modelleri deneyerek yapılır. Kullanılan adaylar kaynak kodda sabit listelenmiştir; API erişimi ve model kullanılabilirliği sağlayıcı hesabına bağlıdır.

## İş akışı

### Web arayüzü

- `GET /` `templates/index.html` sayfasını döndürür.
- `POST /hesapla`, `yas` (yıl), `kilo` (kg) ve `ilac` alanlarını alır; bunlardan Türkçe bir doz sorusu oluşturup ajana iletir.
- `POST /soru`, `soru` alanındaki serbest metni ajana iletir.
- Yanıt JSON’dur. Arayüz `answer` veya `error` alanını gösterir.

Ön uç yaş ve kilo için temel kontroller yapar. Flask uç noktaları ise `request.json` ve gerekli alanların bulunduğunu varsayar; kapsamlı sunucu tarafı giriş doğrulaması yoktur.

### Veri işleme ve RAG akışı

1. `pediatrik_rag/clinical_dosing/` altındaki PDF’ler klinik kaynak kümesi; `pediatrik_rag/` kök dizinindeki PDF’ler `ai_evidence` kaynak kümesi olarak taranır.
2. `pypdf.PdfReader` sayfa metinlerini çıkarır. Kodda OCR yoktur; çıkarılamayan sayfa boş kabul edilir.
3. Null karakterleri ve fazla boşluklar normalize edilir. Her sayfa yaklaşık 1.200 karakterlik parçalara, 200 karakter örtüşmeyle bölünür. Parçalama cümle, noktalı virgül veya boşluk sınırını tercih eder; parçalar sayfa sınırını geçmez.
4. Her parçaya kaynak dosya, sayfa, parça, kaynak kümesi (corpus) ve varsa klinik ilaç/PMCID/başlık bilgisi eklenir.
5. `paraphrase-multilingual-MiniLM-L12-v2` metinleri normalize embedding’lere çevirir. Doğrulanmış korpus embedding’leri yerel önbelleğe yazılır ve RAM'e alınır.
6. Sorgu embedding’i ile doküman embedding’leri NumPy nokta çarpımıyla sıralanır. Klinik arama ilaç adına göre filtrelenebilir.
7. Getirilen parçalar, araştırma yanıtı veya doz açıklaması için Gemini’ye bağlam olarak verilir.

Uygulama yüklendiğinde PDF’leri okur ve NumPy cosine similarity için bellek içi matrisleri kurar. Korpus içeriği veya embedding modeli değişmedikçe `pediatrik_rag/.cache/embeddings/` altındaki doğrulanmış embedding önbellekleri tekrar kullanılır.

## Akademik literatür ve kaynaklar

15 PDF'nin başlık, yazar, yayın yılı, projedeki kullanım amacı ve yerel dosya yollarını içeren ayrıntılı envanter: [Literatür kaynakları](docs/literatur-kaynaklari.md).

Kaynaklar `sources.json` içinde belge başlığı, yayıncı, DOI/PMCID, resmi kaynak, yerel yol, dosya biçimi ve edinim/izin durumuyla listelenir. PDF dosyaları depoya eklenmez. Başlık ve bibliyografik bilgi envanteri: [Literatür kaynakları](docs/literatur-kaynaklari.md).

### A. Pediatrik doz çalışmaları — 6 makale

Bu altı PDF `clinical_dosing` kaynak kümesine dahildir. Kod bunları `clinical_docs` listesine ve `clinical_embeddings` indeksine yüklemeyi hedefler. Dosyalar mevcut ve metin çıkarımı Poppler ile okunabilir; bu Python ortamında `pypdf` olmadığı için kodun gerçek parçalama ve embedding adımları doğrulanamamıştır.

#### Parasetamol — 2

1. **Pain Management in Children Admitted to the Emergency Room: A Narrative Review.** Daniela Cunico, Arianna Rossi, Matteo Verdesca, Nicola Principi ve Susanna Esposito. *Pharmaceuticals*, 2023, 16, 1178. [DOI: 10.3390/ph16081178](https://doi.org/10.3390/ph16081178). Pediatrik ağrı ve parasetamol bağlamı sağlar. Dosya: `clinical_dosing/paracetamol/01_pediatric_pain_paracetamol.pdf`.
2. **Recent Advances in Pediatric Use of Oral Paracetamol in Fever and Pain Management.** Maurizio de Martino ve Alberto Chiarugi. *Pain Therapy*, 2015, 4, 149–168. [DOI: 10.1007/s40122-015-0040-z](https://doi.org/10.1007/s40122-015-0040-z). Kodda parasetamol doz kuralları için kaynak gösterilir. Dosya: `clinical_dosing/paracetamol/02_paracetamol_pediatric_review.pdf`.

#### İbuprofen — 2

3. **Working Towards an Appropriate Use of Ibuprofen in Children: An Evidence-Based Appraisal.** Maurizio de Martino, Alberto Chiarugi, Attilio Boner, Giovanni Montini ve Gianluigi L. de’ Angelis. *Drugs*, 2017, 77, 1295–1311. [DOI: 10.1007/s40265-017-0751-z](https://doi.org/10.1007/s40265-017-0751-z). Kodda ibuprofen klinik kural kaynaklarından biridir. Dosya: `clinical_dosing/ibuprofen/01_ibuprofen_children_evidence_review.pdf`.
4. **Pain Evaluation and Treatment in Children: A Practical Approach.** Lorenzo Sansone, Cristina Gentile, Eleonora Agata Grasso, Armando Di Ludovico, Saverio La Bella, Francesco Chiarelli ve Luciana Breda. *Children*, 2023, 10, 1212. [DOI: 10.3390/children10071212](https://doi.org/10.3390/children10071212). Pediatrik ağrı yönetimi ve ibuprofen kaynak bağlamını destekler. Dosya: `clinical_dosing/ibuprofen/02_pediatric_pain_ibuprofen.pdf`.

#### Amoksisilin — 2

5. **Childhood community-acquired pneumonia.** Patrick M. Meyer Sauteur. *European Journal of Pediatrics*, 2024, 183, 1129–1136. [DOI: 10.1007/s00431-023-05366-6](https://doi.org/10.1007/s00431-023-05366-6). Kodun CAP (toplum kökenli pnömoni) kural kaynağıdır. Dosya: `clinical_dosing/amoxicillin/01_amoxicillin_pediatric_CAP.pdf`.
6. **Korean Clinical Practice Guidelines: Otitis Media in Children.** Hyo-Jeong Lee, Su-Kyoung Park, Kyu Young Choi, Su Eun Park, Young Myung Chun, Kyu-Sung Kim, Shi-Nae Park, Yang-Sun Cho, Young-Jae Kim ve Hyung-Jong Kim. *Journal of Korean Medical Science*, 2012, 27, 835–848. [DOI: 10.3346/jkms.2012.27.8.835](https://doi.org/10.3346/jkms.2012.27.8.835). Kodun AOM (akut otitis media) kural kaynağıdır. Dosya: `clinical_dosing/amoxicillin/02_amoxicillin_otitis_media.pdf`.

### B. RAG, LLM ve yapay zekâ — 5 makale

Bu beş dosya `pediatrik_rag/` kökünde bulunur; kodun `PROJECT_DIR.glob('*.pdf')` taraması bunları tek `ai_evidence` kaynak kümesine almayı hedefler. Klinik doz kaynak kümesine eklenmezler.

7. **Improving large language model applications in biomedicine with retrieval-augmented generation: a systematic review, meta-analysis, and clinical development guidelines.** Siru Liu, Allison B. McCoy ve Adam Wright. *Journal of the American Medical Informatics Association*, 2025, 32(4), 605–615. [DOI: 10.1093/jamia/ocaf008](https://doi.org/10.1093/jamia/ocaf008). Biyomedikal RAG literatürü ve geliştirme yönergeleri açısından araştırma corpus’una katkı sağlar.
8. **Mitigating hallucinations in healthcare AI: a systematic review of evidence-based strategies.** Sanjay Basu ve Benjamin Huynh. *BMC Health Services Research*, 2026, 26, 1115. [DOI: 10.1186/s12913-026-14851-1](https://doi.org/10.1186/s12913-026-14851-1). Sağlıkta halüsinasyon azaltma yaklaşımlarını araştırma corpus’una ekler.
9. **Prompt Engineering of Large Language Models for Medication Dose Calculation.** Max Weaver, Natasha J. Petry, Jeremy Cauwels, Roxana A. Lupu ve Amanda Massmann. *Clinical Pharmacology & Therapeutics*, 2026, 120(4). [DOI: 10.1002/cpt.70421](https://doi.org/10.1002/cpt.70421). LLM ile doz bilgisi çıkarımını inceler; bu projedeki Python doz kurallarının kaynağı olarak kullanılmaz.
10. **Retrieval augmented generation for large language models in healthcare: A systematic review.** Lameck Mbangula Amugongo, Pietro Mascheroni, Steven Brooks, Stefan Doering ve Jan Seidel. *PLOS Digital Health*, 2025. [DOI: 10.1371/journal.pdig.0000877](https://doi.org/10.1371/journal.pdig.0000877). Sağlıkta RAG uygulamalarının sistematik incelemesidir.
11. **Retrieval-augmented generation in medicine: A scoping review of technical implementations, clinical applications, and ethical considerations.** Rui Yang, Matthew Yu Heng Wong, Huitao Li ve diğer yazarlar (PDF’de listede devamı kısaltılmıştır). *Cell Reports Medicine*, 2026, 7, 102927. [DOI: 10.1016/j.xcrm.2026.102927](https://doi.org/10.1016/j.xcrm.2026.102927). Tıbbi RAG uygulamaları ve etik konular için araştırma corpus’unda yer alır.

### C. İlaç hataları ve karar desteği — 4 makale

Bu dört dosya da `ai_evidence` kaynak kümesine girer. Mevcut kod ilaç hataları için ayrı bir indeks tanımlamaz; beş RAG/LLM makalesiyle aynı araştırma indeksini paylaşırlar.

12. **Can large language models assist with pediatric dosing accuracy?** Chedva Levin, Brurya Orkaby, Erika Kerner ve Mor Saban. *Pediatric Research*, 2025, 98, 1760–1765. [DOI: 10.1038/s41390-025-03980-8](https://doi.org/10.1038/s41390-025-03980-8). Pediatrik doz hesaplamasında LLM değerlendirmesiyle projeye konu bağlamı sağlar.
13. **Comparative evaluation of artificial intelligence systems' accuracy in providing medical drug dosages: A methodological study.** Swaminathan Ramasubramanian, Sangeetha Balaji, Tejashri Kannan, Naveen Jeyaraman, Shilpa Sharma, Filippo Migliorini, Suhasini Balasubramaniam ve Madhan Jeyaraman. *World Journal of Methodology*, 2024, 14(4), 92802. [DOI: 10.5662/wjm.v14.i4.92802](https://doi.org/10.5662/wjm.v14.i4.92802). Yapay zekâ sistemlerinin doz yanıtlarını değerlendirme yöntemleri hakkında kaynak sağlar.
14. **Factors contributing to medication errors made when using computerized order entry in pediatrics: a systematic review.** Clare L. Tolley, Niamh E. Forde, Katherine L. Coffey, Dean F. Sittig, Joan S. Ash, Andrew K. Husband, David W. Bates ve Sarah P. Slight. *Journal of the American Medical Informatics Association*, 2018, 25(5), 575–584. [DOI: 10.1093/jamia/ocx124](https://doi.org/10.1093/jamia/ocx124). Pediatrik ilaç hataları ve karar destek bağlamını kapsar.
15. **Unlocking the potential of advanced large language models in medication review and reconciliation: A proof-of-concept investigation.** Kannan Sridharan ve Gowri Sivaramakrishnan. *Exploratory Research in Clinical and Social Pharmacy*, 2024, 15, 100492. [DOI: 10.1016/j.rcsop.2024.100492](https://doi.org/10.1016/j.rcsop.2024.100492). İlaç inceleme ve uzlaştırma alanındaki LLM araştırmalarını kapsar; bu işlevler projede uygulanmış değildir.

### İndeks durumu ve kaynak sınırları

| Kaynak grubu | Dosya durumu | Kodun hedeflediği kaynak kümesi | Embedding durumu |
| --- | --- | --- | --- |
| 6 pediatrik doz PDF’si | `sources.json` ile edinilir; `clinical_dosing/` altına yazılır | `clinical_docs` → `clinical_embeddings` | Bağımlılıklar kurulunca oluşturulur |
| 5 RAG/LLM/yapay zekâ PDF’si | `sources.json` ile edinilir; `pediatrik_rag/` köküne yazılır | `ai_docs` → `ai_embeddings` | Bağımlılıklar kurulunca oluşturulur |
| 4 ilaç hatası/karar destek PDF’si | `sources.json` ile edinilir; `pediatrik_rag/` köküne yazılır | Aynı `ai_docs` → `ai_embeddings` | Bağımlılıklar kurulunca oluşturulur |

Bu çalışma ortamında `pypdf` kurulu değildir. Bu nedenle Python PDF okuma ve embedding akışı henüz doğrulanamadı. Korpus embedding'leri içerik/model özetiyle önbelleğe alınır; uygulama her başladığında vektör matrisi RAM'e alınır.

Klinik kaynak kümesindeki altı makale proje dosyalarıdır. Ayrıca `Proje.py` TİTCK ürün KÜB/KT özetlerini ve bağlantılarını sabit değerler olarak içerir; bu ürün PDF’leri depoya dahil değildir ve TİTCK’den canlı veri çekilmez. Ürünler arasındaki farklar nedeniyle bu karşılaştırma eksiksiz veya güncel bir resmî ürün veritabanı değildir.

## Pediatrik doz hesaplama mekanizması

Desteklenen kapsam kodda sınırlıdır:

| İlaç / endikasyon | Kodda tanımlı hesaplama | Kodun uyguladığı ek sınırlar |
| --- | --- | --- |
| Parasetamol, ağızdan ağrı/ateş | 10–15 mg/kg/doz; 4–6 saat aralık; en çok 60 mg/kg/gün | TİTCK karşılaştırması en az 4 saat aralık ve günde en fazla 4 doz bilgisini ekler. 30 kg üzeri için 500 mg tek doz ve 2.000 mg günlük tavan uyarısı; bir ürün için 4 kg altı uyarısı da kodlanmıştır. |
| İbuprofen, akut ağrı | 5–10 mg/kg/doz; 6–8 saat aralık; en çok 30 mg/kg/gün | TİTCK notları 20–30 mg/kg/gün bölünmüş doz aralığını, en az 6 ay ve 7 kg sınırını, 6 saat aralık ve günde en fazla 4 doz bilgisini içerir. |
| Amoksisilin, CAP | 40–45 mg/kg/doz, günde 2 doz; günlük mutlak üst sınır 3.000 mg | TİTCK katmanı 40 kg ve üzeri için ürün KÜB’ündeki erişkin dozu uyarısını gösterir. |
| Amoksisilin, AOM | Standart 40–50 mg/kg/gün ve yüksek 80–90 mg/kg/gün aralığı | İki aralık birlikte sunulur; sistem klinik risk faktörlerine göre birini seçmez. |

Doz aralıkları `DOSE_RULES` içindeki sabit değerlerden Python ile hesaplanır. Gemini’nin kilo ve yaşı çıkarması istenir; metindeki sayılarla uyuşmazlık veya belirsizlik varsa değer düzeltilir, uyarı verilir veya hesaplama durdurulur. Yıl, ay, kilogram ve gram ifadeleri için kodda metin çıkarımı ve dönüştürme kontrolleri vardır. Bu, tüm olası yazım biçimlerini kapsayan genel bir birim dönüştürme sistemi değildir.

Yaş 3 aydan küçükse veya 18 yaş ve üzerindeyse otomatik doz hesabı engellenir. Amoksisilin için CAP veya AOM endikasyonu gerekir. Çoklu ilaç sorgularında her ilaç ayrı hesaplanır; ilaçlar birleştirilmez ve etkileşim değerlendirilmez. Kod, formülasyon/hacim hesabı, alerji, kontrendikasyon, böbrek/karaciğer işlevi veya hasta özelindeki klinik değerlendirmeyi kapsamaz.

## TİTCK entegrasyonu ve kaynak karşılaştırmaları

TİTCK katmanı, kod içine elle girilmiş ürün KÜB/KT özetlerini ve bağlantılarını kullanır. Bu bir API entegrasyonu veya otomatik güncellenen kaynak taraması değildir. Kod, bazı parasetamol üst sınırlarını hesaplama sonucuna uygular ya da uyarı olarak ekler; ibuprofen ve amoksisilin için yaş, kilo, doz aralığı veya günlük aralık uyarıları üretir. Uygulama çıktısındaki kaynak bağlantıları, ürünün güncel ve tüm formülasyonlara genellenebilir olduğu anlamına gelmez. İlgili ürün belgesi ve güncel klinik kaynak ayrıca kontrol edilmelidir.

## Güvenlik mekanizmaları

- Gerçek bir yanlışlıkla ilaç alımına benzeyen sorgu, doz hesaplamasından önce ayrı uyarı yoluna yönlendirilir. Tespit, Türkçe sözcük kalıplarına dayanır ve her olayı yakalayacağı garanti edilmez.
- Teorik yan etki/aşırı kullanım soruları, kodda tutulan sınırlı güvenlik profilleri ve ayrı güvenlik kanıtı özetleriyle yanıtlanır.
- Desteklenmeyen ilaçlar hesaplanmaz; küçük bebek, yetişkin yaş sınırı, eksik/belirsiz kilo-yaş ve endikasyon durumlarında kontrol veya hata yanıtı vardır.
- Gemini’nin yaş/kilo çıkarımı kullanıcı metninden regex ile elde edilen sayılarla çapraz kontrol edilir.
- Sayısal doz aralıklarını Python hesaplar. Gemini’ye sayıları değiştirmemesi talimatı verilir; bu talimat model davranışı için mutlak garanti değildir.
- Doz açıklamalarına kaynak parçaları ve eğitim/araştırma uyarısı eklenir.
- Çoklu ilaç yanıtında her ilacın ayrı hesaplandığı ve etkileşim/ortak kullanım değerlendirmesi yapılmadığı belirtilir.

Bu kontroller klinik doğrulama, eksiksiz güvenlik katmanı veya tıbbi cihaz sertifikasyonu yerine geçmez.

## Proje klasör yapısı

```text
.
├── app.py
├── Proje.py
├── requirements.txt
├── README.md
├── docs/
│   └── mimari.jpg
├── templates/
│   └── index.html
├── static/
│   ├── script.js
│   └── style.css
└── pediatrik_rag/
    ├── *.pdf                         # 9 RAG/LLM/karar destek PDF'si
    └── clinical_dosing/
        ├── amoxicillin/               # 2 PDF
        ├── ibuprofen/                 # 2 PDF
        └── paracetamol/               # 2 PDF
```

Birim testleri `tests/` altındadır; ek değerlendirme işlevleri `Proje.py` içindedir. Sistem görseli `docs/mimari.jpg` konumundadır.

## Kurulum ve gereksinimler

Python 3.11 veya üzerini kullanın. Proje kökünde sanal ortam oluşturup bağımlılıkları kurun:

```bash
python -m venv .venv
```

Ortamı etkinleştirin:

```bash
# Linux veya macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Bağımlılıkları kurun:

```bash
python -m pip install -r requirements.txt
```

Kurulumun geri kalanı için aşağıdaki iki yoldan birini seçin. Her iki yolda da `requirements.txt` ve embedding modelinin bulunması gerekir. Bağımlılıkların kurulumu ve uygulamanın açılması, Python sürümüne, ağ erişimine, kaynak dosyalarına ve Gemini API erişimine bağlıdır; her ortamda başarılı olacağı garanti edilmez.

### Senaryo A: internet erişimiyle otomatik kaynak edinme

İlk başlatmada uygulama `sources.json` içindeki indirmeye açık ve eksik PDF’leri güncel PMC OA S3 nesne yapısından veya manifestteki resmi yayıncı adreslerinden edinir. PMC PDF nesne yolu PMCID sürümüne göre bulunur. Önceki indirme işlemi tamamlanamamışsa sonraki başlatmada tekrar dener. ACAD-07 için resmi PLOS kaydı ve PDF uç noktası kullanılır; CC BY lisans ve atıf bilgisi manifestte tutulur.

```bash
# macOS/Linux
export GEMINI_API_KEY="your-key"
python app.py
```

```powershell
# Windows PowerShell
$env:GEMINI_API_KEY = "your-key"
python app.py
```

Bu senaryo PMC/yayıncı adreslerine, Hugging Face model indirmesine ve Gemini model kontrolüne ağ erişimi ister. İnternet erişimi olsa bile yayıncı, PMC ve Gemini hizmetlerinin kullanılabilirliği garanti edilmez.

### Senaryo B: PDF’ler önceden yerel olarak mevcut

`sources.json` içindeki `current_local_path` alanlarında belirtilen **tam dosya adları ve dizinlerle** resmi PDF’leri `pediatrik_rag/` altına yerleştirin. 15 dosyanın envanteri aşağıdaki tabloda ve [literatür listesinde](docs/literatur-kaynaklari.md) bulunur. Uygulama PDF imzasını, minimum dosya boyutunu, ilk sayfalardaki başlık eşleşmesini ve tanımlanmışsa SHA-256 değerini doğrular. Geçersiz yerel PDF silinmez veya üzerine yazılmaz; hata ile korunur.

```bash
python app.py
```

Yerel PDF’ler yalnızca kaynak indirme ihtiyacını kaldırır. Sentence Transformers modeli ilk kullanımda yerel önbellekte bulunmalı veya Hugging Face’ten indirilebilmelidir. Flask uygulaması başlarken Gemini model kontrolü yaptığı için Gemini anahtarı ve servis erişimi de gerekir. Tamamen çevrimdışı kullanım yalnızca bu dosyalar ve modeller zaten önbellekteyse ve Gemini çağrısı gerektirmeyen bir akış seçilmişse mümkündür; web uygulamasının çevrimdışı açılması doğrulanmış değildir.

### `sources.json` içindeki 15 kaynağın edinim ve dağıtım durumu

`open_access`, manifestteki **edinim kategorisidir**, tek başına her türlü yeniden dağıtım izni anlamına gelmez. `permissioned_local_download` kaynakları manifest gereği bu depoya eklenemez. PDF’ler `.gitignore` ile Git dışında tutulur.

| ID | PDF yolu (`pediatrik_rag/` dizinine göre) | Edinim durumu | Lisans / yeniden dağıtım notu |
| --- | --- | --- | --- |
| ACAD-01 | `Can large language models assist with pediatric dosing_accuracy_.pdf` | PMC OA, PMCID `PMC12602315` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| ACAD-02 | `Comparative evaluation of artificial intelligence systems_ accuracy in_providing medical drug dosages_ A methodological study.pdf` | Resmi yayıncı URL’si; yerel indirme | Yayıncı lisans koşulları doğrulanmadan PDF yeniden dağıtılmamalı. |
| ACAD-03 | `Factors contributing to medication errors made when_using computerized order entry in pediatrics_ a systematic_review.pdf` | PMC OA, PMCID `PMC7646858` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| ACAD-04 | `Improving large language model applications in_biomedicine with retrieval-augmented generation_ a_systematic review, meta-analysis, and clinical_development guidelines.pdf` | PMC OA, PMCID `PMC12005634`; yerel erişim kategorisi | Manifest CC BY-NC 4.0 olarak kaydediyor; bu proje PDF’yi depoda dağıtmaz. Lisans atıf ve ticari olmayan kullanım koşulları içerir. |
| ACAD-05 | `Mitigating hallucinations in healthcare_AI_ a systematic review of evidence-based_strategies.pdf` | Resmi BioMed Central PDF URL’si | Açık erişim olarak işaretli; makalenin kesin lisansı doğrulanmadan PDF yeniden dağıtılmamalı. |
| ACAD-06 | `Prompt Engineering of Large Language Models_for Medication Dose Calculation.pdf` | PMC OA, PMCID `PMC13454412` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| ACAD-07 | `Retrieval augmented generation for large_language models in healthcare_ A_systematic review.pdf` | Resmi PLOS PDF uç noktası; otomatik edinim etkin | CC BY; makale başlığı/DOI ve tam atıf manifestte. PDF GitHub’a eklenmemeli. |
| ACAD-08 | `Retrieval-augmented generation in medicine_ A_scoping review of technical implementations,_clinical applications, and ethical considerations.pdf` | Resmi ScienceDirect URL’si; yerel indirme kategorisi | Manifest CC BY-NC-ND 4.0 kaydediyor; proje PDF’yi dağıtmaz veya uyarlamaz. Yerel dosya pypdf metin çıkarımı hata verdiğinde `pdftotext` ile içerik ve başlık eşleşmesi denetlenir. |
| ACAD-09 | `Unlocking the potential of advanced large language models in medication_review and reconciliation_ A proof-of-concept investigation.pdf` | PMC OA, PMCID `PMC11385755` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| CLIN-01 | `clinical_dosing/amoxicillin/01_amoxicillin_pediatric_CAP.pdf` | PMC OA, PMCID `PMC10950989` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| CLIN-02 | `clinical_dosing/amoxicillin/02_amoxicillin_otitis_media.pdf` | PMC OA, PMCID `PMC3410229` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| CLIN-03 | `clinical_dosing/ibuprofen/01_ibuprofen_children_evidence_review.pdf` | PMC OA, PMCID `PMC5529476` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| CLIN-04 | `clinical_dosing/ibuprofen/02_pediatric_pain_ibuprofen.pdf` | PMC OA, PMCID `PMC10378137` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| CLIN-05 | `clinical_dosing/paracetamol/01_pediatric_pain_paracetamol.pdf` | PMC OA, PMCID `PMC10459115` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |
| CLIN-06 | `clinical_dosing/paracetamol/02_paracetamol_pediatric_review.pdf` | PMC OA, PMCID `PMC4676765` | Makale lisansı ayrıca kontrol edilmeli; PDF GitHub’a eklenmemeli. |

PMC, kendi Open Access alt kümesinde bile yeniden kullanım koşullarının makaleye göre değiştiğini belirtir; her makalenin lisans beyanı ayrı kontrol edilmelidir ([PMC OA lisans açıklaması](https://pmc.ncbi.nlm.nih.gov/tools/openftlist)). CC BY-NC 4.0 ticari olmayan paylaşım/uyarlamaya atıf koşuluyla izin verir ([lisans metni](https://creativecommons.org/licenses/by-nc/4.0/legalcode.en)); CC BY-NC-ND 4.0 ticari olmayan paylaşımı atıf ve değişiklik yapmama koşuluyla sınırlar ([lisans metni](https://creativecommons.org/licenses/by-nc-nd/4.0/legalcode.en)). Yukarıdaki tablo hukuki inceleme yerine geçmez. Kaynak lisansları doğrulanmadan PDF’leri GitHub release, repository veya başka bir dağıtım paketine eklemeyin.

**Doğrulama kaydı:** 2026-12-02'de 15 yerel PDF'nin tamamı içerik çıkarma ve makale başlığı eşleşmesi kontrolünden geçti; mevcut dosyalar yeniden indirilmedi. Bu ortamda dış DNS erişimi olmadığından yeni indirme ve temiz klon kurulumu doğrulanamadı. Bu yerel kontrol başka kurulumlardaki dosya erişilebilirliğini kanıtlamaz.

## API anahtarı yapılandırması

Web uygulaması ve Gemini kullanan akışlar için `.env.example` dosyasını `.env` olarak kopyalayıp kendi anahtarınızı ekleyin. Uygulama proje kökündeki `.env` dosyasını okur. `.env` git tarafından yok sayılır; gerçek anahtarı depoya eklemeyin.

```bash
# Linux veya macOS
export GEMINI_API_KEY="API_ANAHTARINIZ"

# Windows PowerShell
$env:GEMINI_API_KEY = "API_ANAHTARINIZ"
```

Anahtar bulunamazsa uygulama `.env.example` dosyasını işaret eden anlaşılır bir hata verir.

## Uygulamayı çalıştırma

Repository kök dizininde:

```bash
python app.py
```

Flask varsayılan olarak `http://127.0.0.1:5000/` adresinde başlar. `app.py`, doğrudan çalıştırıldığında `debug=True` kullanır; bu ayar yalnızca yerel geliştirme içindir ve uygulama genel ağa açılmamalıdır.

`app.py`, `Proje.py` içindeki agent’ı import eder. Bu nedenle web sunucusu açılırken Gemini model kontrolü, klinik PDF kontrolü, PDF metin çıkarımı ve embedding modeli/index hazırlığı da başlar. Sadece web arayüzünün açılmasını beklemek bağımlılıklardan, Gemini erişiminden veya model dosyalarının hazır olmasından bağımsız değildir.

## Test ve değerlendirme

`tests/` altında birim testleri bulunur; `python -m unittest discover -s tests` komutuyla çalıştırılabilir. `Proje.py`, ek assertion’lar ve değerlendirme fonksiyonları içerir. Dosya yorumlarındaki `pediatrik_rag.py` komutu mevcut değildir; gerçek modül adı `Proje.py`’dir.

```bash
# Gemini anahtarı istemeyen değerlendirme modu
python Proje.py --eval

# RAG kontrolleri, hesaplayıcı örnekleri, Gemini örnekleri ve değerlendirme
python Proje.py --test

# Etkileşimli terminal soru-cevap döngüsü
python Proje.py
```

`--eval` Gemini istemcisini atlar; ancak embedding modelini yükler, gerekli klinik PDF’leri kontrol eder ve kaynak getirme değerlendirmelerini çalıştırır. Bu nedenle tamamen çevrimdışı olduğu garanti edilmez. Doz vakaları, önerilen rejim/aşırı doz sınır kontrolleri, yaş-kilo doğrulama, çoklu ilaç akışı, Türkçe-İngilizce embedding araması ve TİTCK karşılaştırmasını kapsar. Varsayılan olarak `pediatrik_rag/degerlendirme_raporu.json` yazar.

Kodun değerlendirme vakalarındaki beklenen değerler, kodda kullanılan aynı kurallara dayanır; bağımsız hekim/eczacı doğrulaması değildir. Bu doğrulamada mevcut 15 PDF üzerinde metin çıkarımı ve embedding oluşturma çalıştı: klinik indeks 401, araştırma indeksi 528 ve güvenlik indeksi 10 vektör içerdi. İkinci başlangıçta üç embedding önbelleği yeniden kullanıldı. Bu sonuç PDF’siz temiz kurulumda kaynak indirme başarısını göstermez.

## Mevcut sınırlamalar

- Sistem klinik olarak doğrulanmamış ve sınırlı sayıda ilaç/endikasyonla kısıtlıdır.
- PDF’den OCR ile görüntü metni çıkarımı yapılmaz.
- Arama NumPy cosine similarity kullanır.
- Doz kuralları ve TİTCK özetleri elle kodlanmıştır; ürün bazında farklılık ve güncellik sorunları olabilir.
- İlk çalıştırmada PDF’ler ve embedding modeli için ağ erişimi gerekir.
- Flask doz/sohbet rotaları test istemcisiyle, Gemini sınırında deterministik bir yanıt adaptörü kullanılarak doğrulanmıştır; canlı Gemini uçtan uca akışı bu ortamda denenmemiştir.
- Kullanıcı arayüzü, model/API yanıtlarını `innerHTML` ile arıtmadan yerleştirir; bu, uygulamayı yayınlamadan önce giderilmesi gereken bir XSS riskidir.
- Flask geliştirme sunucusu `debug=True` ile çalışır; dağıtım/üretim yapılandırması tanımlı değildir.
- Flask/Gemini canlı uçtan uca açılışı bu ortamda doğrulanmamıştır; `GEMINI_API_KEY` ayarlı değildi ve dış ağ erişimi yoktu.

## Proje geliştiricileri

Proje iki öğrenci tarafından **%50 / %50 eşit katkıyla** tasarlanmış, geliştirilmiş ve uygulanmıştır.

- **Umut** — @umutships ([GitHub](https://github.com/umutships)) — %50 katkı
- **Yücesin Türkkuşu** — @yucesin ([GitHub](https://github.com/yucesin)) — %50 katkı

## Akademik ve tıbbi sorumluluk uyarısı

Bu çalışma eğitim ve araştırma amaçlı bir akademik prototiptir. Klinik olarak doğrulanmış bir tıbbi cihaz değildir; tanı koymaz, reçete yerine geçmez ve tedavi önerisi olarak kullanılmamalıdır. Gerçek hasta bakımında tek başına kullanılmamalıdır. Klinik kararlar, güncel ve ürüne özgü kaynakları ve hastanın tüm klinik durumunu değerlendiren yetkin sağlık profesyonelleri tarafından verilmelidir. PDF kaynaklarında eksiklik, çıkarım hatası veya model yanıtında hata bulunabilir.

## Edinim hataları, önbellek ve dağıtım

Kaynak edinimi `source_manager.py` tarafından yalnızca manifestteki dosya adı ve izin verilen resmi hostlarla yapılır. Başarısızlık çıktısı kaynak ID’sini, tam yerel PDF yolunu, kullanılan URL/PMC OA S3 liste endpoint’ini, hata nedenini ve düzeltme adımını içerir. İnternet/DNS erişimini ve kaynak erişimini kontrol edip yeniden deneyin. Elle edinimde aynı makalenin resmi PDF’sini, belirtilen tam yola yerleştirin; uygulama geçersiz mevcut dosyayı silmez veya üzerine yazmaz. Başka bir yayınla ikame yapmaz.

Başarılı indirme tekrar kullanılabilir: doğrulamayı geçen yerel PDF sonraki çalıştırmalarda indirilmez. Embedding önbellek anahtarı model adı ve korpus metninden türetilir; eşleşen, şekli doğru `.npy` dosyası kullanılır. PDF/korpus veya model değişirse yeni embedding hesaplanır. Başarısız indirme kalıcı başarı olarak önbelleğe alınmaz; sonraki çalıştırmada yeniden denenir. `ACAD-07` otomatik indirme dışıdır; manifestteki publisher PDF adresi doğrulanmamıştır.

`pediatrik_rag/` altındaki PDF, `.npy` embedding ve önbellekler Git’e eklenmemelidir. Kaynak metaverisi `sources.json` ve [literatür envanterinde](docs/literatur-kaynaklari.md) tutulur. Açık erişim etiketi tek başına PDF’nin GitHub’da yeniden dağıtılmasına izin vermez; `sources.json` ve yukarıdaki lisans tablosundaki makale bazlı sınırlamaları uygulayın. GitHub dağıtımına yalnızca kod/dokümantasyon ekleyin; PDF’leri release arşivine de eklemeyin.

Testler `python -m unittest discover -s tests` ile çalışır. Kaynak indirme doğrulaması gerçek ağ erişimi gerektirir; Gemini uçtan uca çağrısı da anahtar ve servis erişimi gerektirir. Bu işlemler yerelde doğrulanmadıysa başarılı olarak raporlamayın.
