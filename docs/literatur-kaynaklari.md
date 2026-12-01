# Pediatrik Klinik Asistan — Literatür Kaynakları

Bu envanter, depoda bulunan 15 PDF'yi bibliyografik başlıkları ve yazar bilgileriyle listeler. Başlık, yazar ve yayın yılı bilgileri PDF'lerin kendi yayın künyeleriyle karşılaştırılmış; DOI/PMC bağlantıları PDF metni, proje metaverisi ve erişilebilir yayıncı/PubMed kayıtlarıyla kontrol edilmiştir. Belirli bir bilginin doğrulanamadığı durumda bu açıkça belirtilmiştir.

## Korpus ve indeksleme notu

- `pediatrik_rag/` kök dizinindeki **9 akademik PDF**, kaynak kodda `ai_evidence` korpusu için taranır.
- `pediatrik_rag/clinical_dosing/` altındaki **6 klinik PDF**, ilaç metaverisiyle birlikte `clinical_dosing` korpusuna alınır.
- Kod, PDF sayfalarını çıkarıp parçalayarak iki bellek içi embedding indeksi oluşturmayı hedefler. PDF'lerin depoda bulunması, bu indekslerin her çalışma ortamında başarıyla oluşturulduğunu tek başına doğrulamaz. Kodun ilgili akışı `Proje.py` içindedir; çalışma zamanı bağımlılıkları ve model erişimi gerekir.
- AI/RAG ve ilaç hataları kaynakları araştırma korpusundadır; doğrudan klinik doz hesaplama kuralları olarak kullanılmaz. Doz hesaplama akışı klinik korpusu ve `DOSE_RULES` kaynak eşlemesini kullanır.

## A. Akademik literatür — AI, RAG ve LLM (5 PDF)

Bu kaynaklar RAG, biyomedikal LLM'ler, üretim hataları ve güvenli yapay zekâ geliştirme konularındaki araştırma sorularına bağlam sağlar. Projede `ai_evidence` araması için yer alırlar; çalışma zamanında getirilmeleri, içeriklerinin doz hesabı kuralı olarak uygulandığı anlamına gelmez.

### 1. Biyomedikal RAG geliştirme kılavuzları

- **Başlık:** *Improving large language model applications in biomedicine with retrieval-augmented generation: a systematic review, meta-analysis, and clinical development guidelines*
- **Yazarlar:** Siru Liu, Allison B. McCoy ve Adam Wright.
- **Yıl:** 2025.
- **Projede kullanım amacı:** Sağlık ve biyomedikal alanda RAG yöntemleri ve geliştirme yönergeleri hakkındaki araştırma sorularına kanıt parçaları sağlamak.
- **Yayıncı/DOI:** [Journal of the American Medical Informatics Association — 10.1093/jamia/ocaf008](https://doi.org/10.1093/jamia/ocaf008).
- **Yerel dosya:** `pediatrik_rag/Improving large language model applications in_biomedicine with retrieval-augmented generation_ a_systematic review, meta-analysis, and clinical_development guidelines.pdf`

### 2. Sağlıkta halüsinasyon azaltma

- **Başlık:** *Mitigating hallucinations in healthcare AI: a systematic review of evidence-based strategies*
- **Yazarlar:** Sanjay Basu ve Benjamin Huynh.
- **Yıl:** 2026.
- **Projede kullanım amacı:** Sağlıkta üretken yapay zekâ hatalarını azaltma stratejileri hakkındaki araştırma sorgularını desteklemek.
- **Yayıncı/DOI:** [BMC Health Services Research — 10.1186/s12913-026-14851-1](https://doi.org/10.1186/s12913-026-14851-1).
- **Yerel dosya:** `pediatrik_rag/Mitigating hallucinations in healthcare_AI_ a systematic review of evidence-based_strategies.pdf`

### 3. İlaç dozu çıkarmada istem tasarımı

- **Başlık:** *Prompt Engineering of Large Language Models for Medication Dose Calculation*
- **Yazarlar:** Max Weaver, Natasha J. Petry, Jeremy Cauwels, Roxana A. Lupu ve Amanda Massmann.
- **Yıl:** 2026.
- **Projede kullanım amacı:** LLM istemleriyle ilaç doz bilgilerinin çıkarılmasına ilişkin araştırma sorgularına bağlam sağlamak. Bu makale projenin Python doz kurallarının kaynağı değildir.
- **Yayıncı/DOI:** [Clinical Pharmacology & Therapeutics — 10.1002/cpt.70421](https://doi.org/10.1002/cpt.70421).
- **Yerel dosya:** `pediatrik_rag/Prompt Engineering of Large Language Models_for Medication Dose Calculation.pdf`

### 4. Sağlıkta RAG sistematik incelemesi

- **Başlık:** *Retrieval augmented generation for large language models in healthcare: A systematic review*
- **Yazarlar:** Lameck Mbangula Amugongo, Pietro Mascheroni, Steven Brooks, Stefan Doering ve Jan Seidel.
- **Yıl:** 2025.
- **Projede kullanım amacı:** Sağlık alanındaki RAG yöntemleri, veri kümeleri ve değerlendirme yaklaşımları hakkındaki araştırma sorularına bağlam sunmak.
- **Yayıncı/DOI:** [PLOS Digital Health — 10.1371/journal.pdig.0000877](https://doi.org/10.1371/journal.pdig.0000877).
- **Yerel dosya:** `pediatrik_rag/Retrieval augmented generation for large_language models in healthcare_ A_systematic review.pdf`

### 5. Tıpta RAG kapsam incelemesi

- **Başlık:** *Retrieval-augmented generation in medicine: A scoping review of technical implementations, clinical applications, and ethical considerations*
- **Yazarlar:** Rui Yang, Matthew Yu Heng Wong, Huitao Li, Xin Li, Wentao Zhu, Jingchi Liao, Kunyu Yu, Jonathan Chong Kai Liew, Weihao Xuan, Yingjian Chen, Yuhe Ke, Jasmine Chiat Ling Ong, Douglas Teodoro, Chuan Hong, Daniel Shu Wei Ting ve Nan Liu.
- **Yıl:** 2026.
- **Projede kullanım amacı:** Tıbbi RAG uygulamalarının teknik, klinik ve etik yönleriyle ilgili araştırma sorgularına kaynak bağlamı sağlamak.
- **Yayıncı/DOI:** [Cell Reports Medicine — 10.1016/j.xcrm.2026.102927](https://doi.org/10.1016/j.xcrm.2026.102927).
- **Yerel dosya:** `pediatrik_rag/Retrieval-augmented generation in medicine_ A_scoping review of technical implementations,_clinical applications, and ethical considerations.pdf`

## B. Akademik literatür — ilaç hataları ve karar desteği (4 PDF)

Bu kaynaklar pediatrik dozlama doğruluğu, elektronik istem sistemleri, ilaç hataları ve LLM destekli ilaç incelemesi konularında araştırma sorgularını destekler. Kodda ayrı bir ilaç hataları indeksi yoktur; bu PDF'ler diğer AI/RAG yayınlarıyla aynı `ai_evidence` korpusuna girer.

### 6. Pediatrik doz doğruluğunda LLM değerlendirmesi

- **Başlık:** *Can large language models assist with pediatric dosing accuracy?*
- **Yazarlar:** Chedva Levin, Brurya Orkaby, Erika Kerner ve Mor Saban.
- **Yıl:** 2025.
- **Projede kullanım amacı:** Pediatrik doz hesabı bağlamında LLM performansı ve sınırlılıklarıyla ilgili araştırma sorgularına kaynak sağlamak; projedeki hesaplama kuralı olarak kullanılmaz.
- **Yayıncı/DOI:** [Pediatric Research — 10.1038/s41390-025-03980-8](https://doi.org/10.1038/s41390-025-03980-8); [PMC12602315](https://pmc.ncbi.nlm.nih.gov/articles/PMC12602315/).
- **Yerel dosya:** `pediatrik_rag/Can large language models assist with pediatric dosing_accuracy_.pdf`

### 7. Yapay zekâ sistemlerinin ilaç dozu doğruluğu

- **Başlık:** *Comparative evaluation of artificial intelligence systems' accuracy in providing medical drug dosages: A methodological study*
- **Yazarlar:** Swaminathan Ramasubramanian, Sangeetha Balaji, Tejashri Kannan, Naveen Jeyaraman, Shilpa Sharma, Filippo Migliorini, Suhasini Balasubramaniam ve Madhan Jeyaraman.
- **Yıl:** 2024.
- **Projede kullanım amacı:** Yapay zekâ ile ilaç dozu yanıtlarının değerlendirilmesine ilişkin araştırma bağlamı sağlamak; klinik hesaplama kuralı değildir.
- **Yayıncı/DOI:** [World Journal of Methodology — 10.5662/wjm.v14.i4.92802](https://doi.org/10.5662/wjm.v14.i4.92802).
- **Yerel dosya:** `pediatrik_rag/Comparative evaluation of artificial intelligence systems_ accuracy in_providing medical drug dosages_ A methodological study.pdf`

### 8. Pediatride elektronik istem kaynaklı ilaç hataları

- **Başlık:** *Factors contributing to medication errors made when using computerized order entry in pediatrics: a systematic review*
- **Yazarlar:** Clare L. Tolley, Niamh E. Forde, Katherine L. Coffey, Dean F. Sittig, Joan S. Ash, Andrew K. Husband, David W. Bates ve Sarah P. Slight.
- **Yıl:** 2018 (çevrimiçi ilk yayın: 2017).
- **Projede kullanım amacı:** Pediatrik elektronik istem, karar destek ve ilaç hatası riskleri hakkındaki araştırma sorularına kaynak sağlamak.
- **Yayıncı/DOI:** [Journal of the American Medical Informatics Association — 10.1093/jamia/ocx124](https://doi.org/10.1093/jamia/ocx124); [PMC7646858](https://pmc.ncbi.nlm.nih.gov/articles/PMC7646858/).
- **Yerel dosya:** `pediatrik_rag/Factors contributing to medication errors made when_using computerized order entry in pediatrics_ a systematic_review.pdf`

### 9. İlaç inceleme ve uzlaştırmada LLM kavram kanıtı

- **Başlık:** *Unlocking the potential of advanced large language models in medication review and reconciliation: A proof-of-concept investigation*
- **Yazarlar:** Kannan Sridharan ve Gowri Sivaramakrishnan.
- **Yıl:** 2024.
- **Projede kullanım amacı:** LLM'lerin ilaç inceleme ve ilaç uzlaştırma araştırmalarına ilişkin sorulara kaynak bağlamı sağlamak. İlaç uzlaştırma özelliği projede uygulanmış değildir.
- **Yayıncı/DOI:** [Exploratory Research in Clinical and Social Pharmacy — 10.1016/j.rcsop.2024.100492](https://doi.org/10.1016/j.rcsop.2024.100492); [PMC11385755](https://pmc.ncbi.nlm.nih.gov/articles/PMC11385755/).
- **Yerel dosya:** `pediatrik_rag/Unlocking the potential of advanced large language models in medication_review and reconciliation_ A proof-of-concept investigation.pdf`

## C. Klinik pediatrik doz kaynakları (6 PDF)

Bu makaleler `clinical_dosing` korpusunda ilaç adına göre aranır ve doz açıklamalarına bağlam sağlar. `Proje.py` içindeki `CLINICAL_ARTICLES`/`CLINICAL_FILE_METADATA` kayıtları bu PDF'leri PMCID ve başlıkla eşler. Kodun hesaplama kuralları kaynak PMCID'leriyle ayrıca eşleştirilmiştir; bu envanter klinik doğrulama veya güncellik garantisi değildir.

### Parasetamol — 2 PDF

#### 10. Acil serviste çocuklarda ağrı yönetimi

- **Başlık:** *Pain Management in Children Admitted to the Emergency Room: A Narrative Review*
- **Yazarlar:** Daniela Cunico, Arianna Rossi, Matteo Verdesca, Nicola Principi ve Susanna Esposito.
- **Yıl:** 2023.
- **Projede kullanım amacı:** Parasetamol için seçilmiş pediatrik ağrı/ateş kaynak kümesinde yer alır; kodda PMC10459115 olarak `paracetamol` doz kuralıyla ilişkilendirilmiştir.
- **Yayıncı/DOI:** [Pharmaceuticals — 10.3390/ph16081178](https://doi.org/10.3390/ph16081178); [PMC10459115](https://pmc.ncbi.nlm.nih.gov/articles/PMC10459115/).
- **Yerel dosya:** `pediatrik_rag/clinical_dosing/paracetamol/01_pediatric_pain_paracetamol.pdf`

#### 11. Çocuklarda oral parasetamolün güncel kullanımı

- **Başlık:** *Recent Advances in Pediatric Use of Oral Paracetamol in Fever and Pain Management*
- **Yazarlar:** Maurizio de Martino ve Alberto Chiarugi.
- **Yıl:** 2015.
- **Projede kullanım amacı:** Parasetamol kuralının klinik kaynaklarından biridir; kodda PMC4676765 ile doz kuralı kaynak listesinde eşleştirilmiştir.
- **Yayıncı/DOI:** [Pain Therapy — 10.1007/s40122-015-0040-z](https://doi.org/10.1007/s40122-015-0040-z); [PMC4676765](https://pmc.ncbi.nlm.nih.gov/articles/PMC4676765/).
- **Yerel dosya:** `pediatrik_rag/clinical_dosing/paracetamol/02_paracetamol_pediatric_review.pdf`

### İbuprofen — 2 PDF

#### 12. Çocuklarda ibuprofenin uygun kullanımı

- **Başlık:** *Working Towards an Appropriate Use of Ibuprofen in Children: An Evidence-Based Appraisal*
- **Yazarlar:** Maurizio de Martino, Alberto Chiarugi, Attilio Boner, Giovanni Montini ve Gianluigi L. de' Angelis.
- **Yıl:** 2017.
- **Projede kullanım amacı:** İbuprofen için seçilmiş klinik kanıt ve doz kaynağı; kodda PMC5529476 ile ibuprofen kuralı kaynaklarında eşleştirilmiştir.
- **Yayıncı/DOI:** [Drugs — 10.1007/s40265-017-0751-z](https://doi.org/10.1007/s40265-017-0751-z); [PMC5529476](https://pmc.ncbi.nlm.nih.gov/articles/PMC5529476/).
- **Yerel dosya:** `pediatrik_rag/clinical_dosing/ibuprofen/01_ibuprofen_children_evidence_review.pdf`

#### 13. Çocuklarda ağrı değerlendirme ve tedavisi

- **Başlık:** *Pain Evaluation and Treatment in Children: A Practical Approach*
- **Yazarlar:** Lorenzo Sansone, Cristina Gentile, Eleonora Agata Grasso, Armando Di Ludovico, Saverio La Bella, Francesco Chiarelli ve Luciana Breda.
- **Yıl:** 2023.
- **Projede kullanım amacı:** İbuprofen dahil pediatrik ağrı yönetimi için klinik arama kaynağı; kodda PMC10378137 ile ibuprofen kuralı kaynaklarında eşleştirilmiştir.
- **Yayıncı/DOI:** [Children — 10.3390/children10071212](https://doi.org/10.3390/children10071212); [PMC10378137](https://pmc.ncbi.nlm.nih.gov/articles/PMC10378137/).
- **Yerel dosya:** `pediatrik_rag/clinical_dosing/ibuprofen/02_pediatric_pain_ibuprofen.pdf`

### Amoksisilin — 2 PDF

#### 14. Çocuklarda toplum kökenli pnömoni

- **Başlık:** *Childhood community-acquired pneumonia*
- **Yazar:** Patrick M. Meyer Sauteur.
- **Yıl:** 2024.
- **Projede kullanım amacı:** CAP (toplum kökenli pnömoni) bağlamındaki amoksisilin hesaplama kaynağı; kodda PMC10950989 ile `amoxicillin_cap` kuralına eşlenmiştir.
- **Yayıncı/DOI:** [European Journal of Pediatrics — 10.1007/s00431-023-05366-6](https://doi.org/10.1007/s00431-023-05366-6); [PMC10950989](https://pmc.ncbi.nlm.nih.gov/articles/PMC10950989/).
- **Yerel dosya:** `pediatrik_rag/clinical_dosing/amoxicillin/01_amoxicillin_pediatric_CAP.pdf`

#### 15. Çocuklarda otitis media klinik uygulama kılavuzu

- **Başlık:** *Korean Clinical Practice Guidelines: Otitis Media in Children*
- **Yazarlar:** Hyo-Jeong Lee, Su-Kyoung Park, Kyu Young Choi, Su Eun Park, Young Myung Chun, Kyu-Sung Kim, Shi-Nae Park, Yang-Sun Cho, Young-Jae Kim ve Hyung-Jong Kim.
- **Yıl:** 2012.
- **Projede kullanım amacı:** AOM (akut otitis media) bağlamında amoksisilin klinik arama ve kural kaynağı; kodda PMC3410229 ile `amoxicillin_aom` kuralına eşlenmiştir.
- **Yayıncı/DOI:** [Journal of Korean Medical Science — 10.3346/jkms.2012.27.8.835](https://doi.org/10.3346/jkms.2012.27.8.835); [PMC3410229](https://pmc.ncbi.nlm.nih.gov/articles/PMC3410229/).
- **Yerel dosya:** `pediatrik_rag/clinical_dosing/amoxicillin/02_amoxicillin_otitis_media.pdf`

## Sayı ve dosya kontrolü

Bu envanter **5 AI/RAG/LLM + 4 ilaç hataları/karar desteği + 6 klinik PDF = 15 kaynak** içerir. Yerel dosya adları depodaki halleriyle verilmiştir; PDF'ler taşınmamış veya yeniden adlandırılmamıştır. Kaynaklar ve yazar/yıl bilgileri bibliyografik dokümantasyon içindir, klinik öneri değildir.
