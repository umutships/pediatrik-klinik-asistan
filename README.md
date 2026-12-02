# Pediatrik Klinik Asistan

> Ders / dönem: **Python Programlama · Trakya Üniversitesi · Güz Dönemi 2026**

**Pediatrik Klinik Asistan**, seçilmiş pediatrik ilaç kaynaklarını, bilgi getirimli üretim (retrieval-augmented generation, RAG) yaklaşımını ve deterministik Python doz kurallarını bir araya getiren akademik bir araştırma prototipidir. Flask tabanlı arayüzde doz hesaplama ve serbest metinle soru sorma akışları bulunur.

> Sistem klinik olarak doğrulanmamıştır; gerçek hasta bakımında kullanılmamalıdır. Ayrıntılı uyarı için [Akademik ve tıbbi sorumluluk](#akademik-ve-tıbbi-sorumluluk-uyarısı) bölümüne bakın.

## Hızlı başlangıç

Gereksinim: Python 3.11+.

1. Repository'yi alın:

   ```bash
   git clone https://github.com/umutships/pediatrik-klinik-asistan.git && cd pediatrik-klinik-asistan
   ```

2. Sanal ortamı oluşturup etkinleştirin:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

   Windows PowerShell:

   ```powershell
   .venv\Scripts\Activate.ps1
   ```

3. Bağımlılıkları kurun:

   ```bash
   python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
   python -m pip install -r requirements.txt
   ```

   **Kurulum boyutu ve süresi:** Linux temiz klonunda `.venv` 1.5 GB oldu. İnternet hızına göre kurulum birkaç dakika sürebilir; ilk çalıştırmada embedding modeli indirilir.

4. `.env.example` dosyasını `.env` olarak kopyalayın ve `.env` içindeki `GEMINI_API_KEY` alanına kendi anahtarınızı yazın. Alternatif olarak Linux/macOS'ta `export GEMINI_API_KEY="..."`, Windows PowerShell'de `$env:GEMINI_API_KEY = "..."` kullanabilirsiniz.

   Gemini API anahtarınızı Google AI Studio (aistudio.google.com) üzerinden alabilirsiniz.

   ```bash
   cp .env.example .env
   ```

5. Uygulamayı başlatın:

   ```bash
   python app.py
   ```

   Arayüz: <http://127.0.0.1:5000>. İlk çalıştırmada eksik PDF'lerin ve embedding modelinin edinilmesi için internet erişimi gerekir.

## Proje ve amaç

Proje; PDF kaynaklarından metin getirimi, yaş/kilo doğrulaması, deterministik Python hesaplamaları ve Gemini ile sınırlı açıklama üretiminin dar bir pediatrik ilaç senaryosunda nasıl bir araya gelebileceğini araştırır. Bir klinik karar motoru veya tıbbi ürün olarak tasarlanmamıştır.

### Kullanılan teknolojiler

- Python, Flask
- HTML, CSS ve JavaScript
- `pypdf`, Sentence Transformers ve NumPy
- Google Gen AI SDK ve Gemini
- `sources.json` manifestinden kaynak edinimi için `boto3`

## Sistem mimarisi

![Pediatrik Klinik Asistan sistem mimarisi](docs/mimari.jpg)

Görsel kavramsal mimariyi gösterir; kodun birebir servis/topoloji diyagramı değildir. PDF'ler yerel kaynak kümelerinden okunur, eksik ve edinime açık dosyalar manifestteki resmi kaynaklardan alınır. Canlı PubMed/PMC araması yoktur. TİTCK katmanı, kodda elle tanımlanmış ürün KÜB/KT özetleri ve bağlantılarıdır.

## Ajan (agent) akışı

Ajan işlevi `Proje.py` içindeki `academic_pediatric_agent` fonksiyonudur:

1. Şüpheli gerçek ilaç alımında doz hesabından önce acil güvenlik akışına geçer.
2. Genel güvenlik sorularını doz hesabından ayrı yanıtlar.
3. Diğer sorgularda Gemini'den ilaç, endikasyon, kilo ve yaş alanlarını çıkarır; sayısal alanları kullanıcı metniyle çapraz kontrol eder.
4. Araştırma sorgularında araştırma korpusunda (corpus) arama yapar; doz sorgularında ilaç ve endikasyona uygun klinik kaynakları arar.
5. Doz sayılarını Python kuralları hesaplar. Gemini yalnızca sonucu ve getirilen kaynakları açıklamak üzere çağrılır.

## RAG akışı

PDF sayfalarının metni `pypdf` ile çıkarılır; OCR yoktur. Metinler yaklaşık 1.200 karakterlik, 200 karakter örtüşen parçalara ayrılır. Parçalar Sentence Transformers `paraphrase-multilingual-MiniLM-L12-v2` modeliyle embedding'e çevrilir; NumPy nokta çarpımıyla sıralanır. Klinik kaynak araması ilaç adına göre filtrelenebilir. Korpus ve model özeti eşleşen embedding dosyaları yerel `.cache` dizinlerinde tutulur. Ayrıntılar `Proje.py` ve [doğrulama kayıtlarında](docs/dogrulama.md) bulunur.

## Pediatrik doz hesaplama kuralları

Desteklenen kapsam kodda sınırlıdır:

| İlaç / endikasyon | Kodda hesaplanan aralık | Ek sınırlar ve gerçek davranış |
| --- | --- | --- |
| Parasetamol, ağızdan ağrı/ateş | 10–15 mg/kg/doz; 4–6 saat; en çok 60 mg/kg/gün | TİTCK karşılaştırması en az 4 saat ve en çok 4 doz/gün bilgisini ekler. 30 kg üzerinde tek doz 500 mg ve günlük 2.000 mg tavanı için ürün bazlı kontrol/uyarı vardır; bir ürün için 4 kg altı uyarısı bulunur. |
| İbuprofen, akut ağrı | 5–10 mg/kg/doz; 6–8 saat; en çok 30 mg/kg/gün | Genel kural 3 aydan küçükte hesabı engeller. 3 ay ve üzerinde 6 ay altı veya 7 kg altında hesaplama adayı oluşturulur; mevcut KÜB koşulu uyarısı güvenlik doğrulamasında sonucu bloke eder. Eşik kontrolü `<6 ay` ve `<7 kg` şeklindedir. |
| Amoksisilin, CAP | 40–45 mg/kg/doz, günde 2 doz; mutlak günlük üst sınır 3.000 mg | CAP veya AOM endikasyonu seçilmelidir. 40 kg ve üzerinde KÜB karşılaştırma uyarısı bulunur. |
| Amoksisilin, AOM | Standart 40–50 veya yüksek 80–90 mg/kg/gün | İki aralık birlikte sunulur; sistem klinik risk faktörlerine göre birini seçmez. |

Yaş 3 aydan küçük veya 18 yaş ve üzerindeyse otomatik doz hesabı engellenir. Çoklu ilaç sorgularında ilaçlar ayrı hesaplanır; etkileşim/ortak kullanım değerlendirilmez. Formülasyon ve hacim hesabı, alerji, kontrendikasyon ve hasta özelindeki klinik değerlendirme kapsam dışıdır. Kodda kullanılan TİTCK notları ürün bazlıdır; güncel ve tüm formülasyonlara genellenebilir bir veri tabanı değildir.

## Güvenlik mekanizmaları

- Desteklenmeyen ilaç ve eksik/belirsiz kilo, yaş veya endikasyon durumlarında hesaplama yapılmaz ya da hata döndürülür.
- Gemini'nin kilo/yaş çıkarımları metindeki sayılarla karşılaştırılır.
- Doz aralıklarını Python hesaplar; modelin sayıları değiştirmemesi istenir, ancak bu talimat model davranışı için mutlak garanti değildir.
- Yanıtlara kaynak parçaları ve eğitim/araştırma uyarısı eklenir.
- Arayüz model yanıtlarını güvenli Markdown oluşturucusuyla DOM düğümlerine dönüştürür; yanıt metni HTML olarak çalıştırılmaz.

## Proje dosyaları

```text
.
├── .env.example
├── .gitignore
├── Proje.py
├── README.md
├── app.py
├── configuration.py
├── dose_safety.py
├── requirements.txt
├── source_manager.py
├── sources.json
├── docs/
│   ├── dogrulama.md
│   ├── kaynaklar-ve-lisanslar.md
│   ├── literatur-kaynaklari.md
│   └── mimari.jpg
├── static/
├── templates/
├── tests/
└── pediatrik_rag/ # ilk çalıştırmada oluşur/indirilir, Git dışında
    ├── *.pdf
    └── clinical_dosing/
        ├── amoxicillin/
        ├── ibuprofen/
        └── paracetamol/
```

İndirilen PDF'ler, embedding önbellekleri ve geçici dosyalar Git dışında tutulur. Kaynakların lisans ve edinim bilgileri [Kaynaklar ve lisanslar](docs/kaynaklar-ve-lisanslar.md) belgesindedir. 15 yayının tam künyeleri [literatür envanterindedir](docs/literatur-kaynaklari.md).

### Elle edinilmesi gereken kaynaklar

`ACAD-*` araştırma PDF'leri isteğe bağlıdır. Eksik dosyalar ID ve nedeni içeren tek uyarıyla bildirilir; kullanılabilir araştırma kaynaklarıyla devam edilir ve araştırma yanıtında kaynakların sınırlı olduğu belirtilir. Hiç ACAD PDF'i yoksa araştırma isteği anlaşılır bir yanıtla sonuçlanır. `CLIN-*` klinik doz PDF'leri zorunludur; eksikleri kaynak ID'si ve nedeni ile başlangıcı durdurur. Kaynakların edinim ve hedef yolları için [Kaynaklar ve lisanslar](docs/kaynaklar-ve-lisanslar.md) belgesine bakın.

## Kurulum ve çalıştırma

Hızlı başlangıç tüm temel adımları içerir. Python 3.11 veya üzeri ve `requirements.txt` bağımlılıkları gerekir. Uygulama başlarken `Proje.py` PDF'leri kontrol eder, metinleri okur, embedding modelini hazırlar ve Gemini model erişimini denetler; ilk açılış bu nedenle anlık olmayabilir. Kaynak dosyalarının yerel edinimi ve çevrimdışı sınırlamalar için [Kaynak edinimi](docs/kaynaklar-ve-lisanslar.md) bölümüne bakın.

`/hesapla` JSON gövdesinde yaş, kilo ve desteklenen ilaç alanlarını doğrular; `/soru` boş olmayan bir `soru` alanı ister. Geçersiz veya eksik JSON istekleri HTTP 400 ve `error` alanı döndürür. Yaş/kilo aralıkları istemci ve sunucu tarafında kontrol edilir.

## Örnek kullanım

Gerçek bir değerlendirme çıktısı elde edilemediği için örnek doz sonucu eklenmedi.

> **Ekran görüntüsü eklenecek:** `python Proje.py --eval` başarıyla çalıştırıldıktan sonra gerçek bir doz vakasının çıktısını gösteren görüntüyü buraya ekleyin.

## Test ve değerlendirme

Python birim testleri ve JavaScript testleri şu komutlarla çalıştırılır:

```bash
python -m unittest discover -s tests
node --test tests/test_markdown.js
```

Node.js yalnızca JavaScript testleri için gerekir ve isteğe bağlıdır.

Gemini istemcisi olmadan kural ve kaynak-getirim değerlendirmesi için `python Proje.py --eval`; Gemini içeren örnek akışlar için `python Proje.py --test` kullanılabilir. Değerlendirme raporu varsayılan olarak `pediatrik_rag/degerlendirme_raporu.json` konumuna yazılır. Değerlendirme vakalarının beklenenleri kodda tanımlı kurallara dayanır; bağımsız klinik doğrulama değildir. Ortama özgü kayıtlar için [doğrulama günlüğüne](docs/dogrulama.md) bakın.

## Mevcut sınırlamalar

- Sistem klinik olarak doğrulanmamış ve sınırlı sayıda ilaç/endikasyonla kısıtlıdır.
- PDF'den OCR ile görüntü metni çıkarılmaz; kaynak metni veya getirilen parçalar eksik olabilir.
- Arama NumPy cosine similarity kullanır; kapsamlı klinik bilgi erişim sistemi değildir.
- Doz kuralları ve TİTCK özetleri elle kodlanmıştır; ürün farkları ve güncellik sorunları olabilir.
- İlk çalıştırma PDF, embedding modeli ve Gemini erişimi için ağ bağlantısına bağlıdır.
- Gemini ile canlı uçtan uca akış otomatik testlerde denenmez; testler deterministik yanıt adaptörü kullanır. Bu akış için kendi GEMINI_API_KEY değerinizle uygulamayı çalıştırın.
- Debug modu varsayılan olarak kapalıdır; yalnızca `FLASK_DEBUG=1` ayarıyla açılır. Üretim sunucusu/deployment yapılandırması bu projede tanımlı değildir.

## Projeye Katkı Sağlayanlar

Pediatrik Klinik Asistan projesinin tasarım, geliştirme ve uygulama süreçlerinde görev alan proje ekibi:

- **Umut Yavuz** — [@umutships](https://github.com/umutships)
- **Yücesin Türkkuşu** — [@yucesin](https://github.com/yucesin)

## Akademik ve tıbbi sorumluluk uyarısı

Bu çalışma eğitim ve araştırma amaçlı bir akademik prototiptir. Klinik olarak doğrulanmış bir tıbbi cihaz değildir; tanı koymaz, reçete yerine geçmez ve tedavi önerisi olarak kullanılmamalıdır. Gerçek hasta bakımında tek başına kullanılmamalıdır. Klinik kararlar, güncel ve ürüne özgü kaynakları ve hastanın tüm klinik durumunu değerlendiren yetkin sağlık profesyonelleri tarafından verilmelidir. PDF kaynaklarında eksiklik, çıkarım hatası veya model yanıtında hata bulunabilir.
