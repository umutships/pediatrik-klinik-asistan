# Kaynaklar, lisanslar ve dağıtım

`open_access`, manifestteki edinim kategorisidir; tek başına yeniden dağıtım izni değildir. Kaynakların bibliyografik künyeleri ve 15 PDF'nin tam envanteri için [literatür listesine](literatur-kaynaklari.md) bakın.

**PDF dosyaları GitHub deposuna veya release arşivine eklenmez.** `pediatrik_rag/` altındaki PDF'ler yerel edinim/kullanım içindir. Her makalenin lisansı ayrıca değerlendirilmelidir.

## Kaynak edinim ve dağıtım envanteri

| ID | PDF yolu (`pediatrik_rag/` dizinine göre) | Edinim durumu | Lisans / yeniden dağıtım notu |
| --- | --- | --- | --- |
| ACAD-01 | `Can large language models assist with pediatric dosing_accuracy_.pdf` | PMC OA, PMCID `PMC12602315` | Makale lisansı ayrıca kontrol edilmeli. |
| ACAD-02 | `Comparative evaluation of artificial intelligence systems_ accuracy in_providing medical drug dosages_ A methodological study.pdf` | Resmi yayıncı URL’si; yerel indirme | Yayıncı lisans koşulları doğrulanmadan PDF yeniden dağıtılmamalı. |
| ACAD-03 | `Factors contributing to medication errors made when_using computerized order entry in pediatrics_ a systematic_review.pdf` | PMC OA, PMCID `PMC7646858` | Makale lisansı ayrıca kontrol edilmeli. |
| ACAD-04 | `Improving large language model applications in_biomedicine with retrieval-augmented generation_ a_systematic review, meta-analysis, and clinical_development guidelines.pdf` | PMC OA, PMCID `PMC12005634`; yerel erişim kategorisi | Manifest CC BY-NC 4.0 olarak kaydediyor. Lisans atıf ve ticari olmayan kullanım koşulları içerir. |
| ACAD-05 | `Mitigating hallucinations in healthcare_AI_ a systematic review of evidence-based_strategies.pdf` | Resmi BioMed Central PDF URL’si | Açık erişim olarak işaretli; makalenin kesin lisansı doğrulanmadan PDF yeniden dağıtılmamalı. |
| ACAD-06 | `Prompt Engineering of Large Language Models_for Medication Dose Calculation.pdf` | PMC OA, PMCID `PMC13454412` | Makale lisansı ayrıca kontrol edilmeli. |
| ACAD-07 | `Retrieval augmented generation for large_language models in healthcare_ A_systematic review.pdf` | Resmi PLOS PDF uç noktası; otomatik edinim etkin | CC BY; makale başlığı/DOI ve tam atıf manifestte. |
| ACAD-08 | `Retrieval-augmented generation in medicine_ A_scoping review of technical implementations,_clinical applications, and ethical considerations.pdf` | Resmi ScienceDirect URL’si; yerel indirme kategorisi | Manifest CC BY-NC-ND 4.0 kaydediyor; proje PDF’yi dağıtmaz veya uyarlamaz. Yerel dosya pypdf metin çıkarımı hata verdiğinde `pdftotext` ile içerik ve başlık eşleşmesi denetlenir. |
| ACAD-09 | `Unlocking the potential of advanced large language models in medication_review and reconciliation_ A proof-of-concept investigation.pdf` | PMC OA, PMCID `PMC11385755` | Makale lisansı ayrıca kontrol edilmeli. |
| CLIN-01 | `clinical_dosing/amoxicillin/01_amoxicillin_pediatric_CAP.pdf` | PMC OA, PMCID `PMC10950989` | Makale lisansı ayrıca kontrol edilmeli. |
| CLIN-02 | `clinical_dosing/amoxicillin/02_amoxicillin_otitis_media.pdf` | PMC OA, PMCID `PMC3410229` | Makale lisansı ayrıca kontrol edilmeli. |
| CLIN-03 | `clinical_dosing/ibuprofen/01_ibuprofen_children_evidence_review.pdf` | PMC OA, PMCID `PMC5529476` | Makale lisansı ayrıca kontrol edilmeli. |
| CLIN-04 | `clinical_dosing/ibuprofen/02_pediatric_pain_ibuprofen.pdf` | PMC OA, PMCID `PMC10378137` | Makale lisansı ayrıca kontrol edilmeli. |
| CLIN-05 | `clinical_dosing/paracetamol/01_pediatric_pain_paracetamol.pdf` | PMC OA, PMCID `PMC10459115` | Makale lisansı ayrıca kontrol edilmeli. |
| CLIN-06 | `clinical_dosing/paracetamol/02_paracetamol_pediatric_review.pdf` | PMC OA, PMCID `PMC4676765` | Makale lisansı ayrıca kontrol edilmeli. |

PMC, kendi Open Access alt kümesinde bile yeniden kullanım koşullarının makaleye göre değiştiğini belirtir; her makalenin lisans beyanı ayrıca kontrol edilmelidir ([PMC OA lisans açıklaması](https://pmc.ncbi.nlm.nih.gov/tools/openftlist)). CC BY-NC 4.0 ticari olmayan paylaşım/uyarlamaya atıf koşuluyla izin verir ([lisans metni](https://creativecommons.org/licenses/by-nc/4.0/legalcode.en)); CC BY-NC-ND 4.0 ticari olmayan paylaşımı atıf ve değişiklik yapmama koşuluyla sınırlar ([lisans metni](https://creativecommons.org/licenses/by-nc-nd/4.0/legalcode.en)). Tablodaki notlar hukuki inceleme yerine geçmez.

## Edinim hataları, önbellek ve dağıtım

Kaynak edinimi `source_manager.py` tarafından yalnızca manifestteki dosya adı ve izin verilen resmi hostlarla yapılır. Başarısızlık çıktısı kaynak ID’sini, tam yerel PDF yolunu, kullanılan URL/PMC OA S3 liste endpoint’ini, hata nedenini ve düzeltme adımını içerir. İnternet/DNS erişimini ve kaynak erişimini kontrol edip yeniden deneyin. Elle edinimde aynı makalenin resmi PDF’sini, belirtilen tam yola yerleştirin; uygulama geçersiz mevcut dosyayı silmez veya üzerine yazmaz. Başka bir yayınla ikame yapmaz.

Başarılı indirme tekrar kullanılabilir: doğrulamayı geçen yerel PDF sonraki çalıştırmalarda indirilmez. Embedding önbellek anahtarı model adı ve korpus metninden türetilir; eşleşen, şekli doğru `.npy` dosyası kullanılır. PDF/korpus veya model değişirse yeni embedding hesaplanır. Başarısız indirme kalıcı başarı olarak önbelleğe alınmaz; sonraki çalıştırmada yeniden denenir. `sources.json` içinde `ACAD-07` için `automatic_download` etkindir; resmi PLOS PDF uç noktası manifestte tanımlıdır.

Kaynak metaverisi `sources.json` ve [literatür envanterinde](literatur-kaynaklari.md) tutulur. Açık erişim etiketi tek başına PDF’nin GitHub’da yeniden dağıtılmasına izin vermez; manifestteki ve yukarıdaki tablodaki makale bazlı lisans sınırlamalarına uyun.
