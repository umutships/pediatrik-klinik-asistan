# Doğrulama kayıtları

Bu dosya belirli bir çalışma ortamındaki doğrulama sonuçlarını kaydeder. Kayıtlar temiz klon veya farklı bir bilgisayardaki kurulumu garanti etmez.

## 2026-12-02

- Önceki README doğrulama notunda 15 PDF'nin içerik çıkarımı ve başlık eşleşmesini geçtiği; klinik, araştırma ve güvenlik indekslerinin 401, 528 ve 10 vektör oluşturduğu; ikinci başlangıçta üç embedding önbelleğinin yeniden kullanıldığı yazıyordu. Bu eski vektör/önbellek sonucu bu düzenlemede yeniden üretilemedi.
- Sistem Python'ında `python Proje.py --eval` komutu `pypdf` bulunmadığı için PDF okumasından önce durdu.
- Yerel sanal ortamla yapılan tekrar denemesinde 15 PDF bulundu ve okundu; klinik korpusta 401, araştırma korpusunda 528 metin parçası üretildi. Bu sayılar parça sayısıdır, tamamlanmış embedding indeksi değildir.
- Model dosyalarının bir kısmı yerelde yüklendi; Hugging Face model metadata isteklerinde DNS çözümleme hataları tekrarlandı. Deneme değerlendirme raporu/doz çıktısı oluşmadan durduruldu. Bu nedenle README'ye gerçek örnek sonuç eklenmedi.
- Önceki kayıt, bu yerel PDF'lerin yeniden indirilmediğini ve yeni indirme ile temiz klon kurulumunun doğrulanamadığını belirtiyordu; bunlar bu düzenlemede de doğrulanmadı.

Bu kayıtlar klinik geçerlilik kanıtı değildir. Değerlendirme vakalarının beklenen sonuçları kodda tanımlı kurallardan türetilmiştir; bağımsız klinik doğrulama değildir.
