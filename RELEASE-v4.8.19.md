# v4.8.19 · Stabilizasyon ve optimizasyon

[Ön kayıt](STABILIZATION-v4.8.md) · [İşletim ve kurulum](OPERATOR-v4.8.md) · [Önceki sürüm](RELEASE-v4.8.md) · [v4.9](ROADMAP-v4.9.md)

**Karar** · Yerel stabilizasyon kabul edildi. v4.9 sürüm adayı hazırlığına geçilebilir. 24 saatlik koşu başlamadı. Bu deneylerle pilot veya üretim yetkisi verilmez.

## 4.8.10 · Karşılaştırma zemini

Kontrol, Git arşivi `0b9f16b17fc1dad1f33c71e18c6f7526e96a8d03`. Eşikler `a7c3da1` ile değişikliklerden önce kaydedildi. Windows, Python 3.11, Docker üzerinde atılabilir PostgreSQL 16, HypoPG, pg_stat_statements.max 20.000, küme başına iki CPU, 768 MiB, max_connections 20. Aynı fiziksel makinede farklı PostgreSQL süreçleri ve veri dizinleri kullanıldı. İş yükü sentetik, süre, SQL, HTTP, hata ve kurtarma gerçek. Kollar aynı veri ve SQL tarifini kullanıyor. Ölçümün sınırı, fiziksel sunucu bağımsızlığının ve saha trafiğinin sınanmamış olması.

[Kaynak kimlikleri](evidence4819/identity.json) satır sonları LF'ye çevrildikten sonra hesaplandı. Üç geçerli provadaki ürün, SQL ve yük üreticisi son sürümle eşleşiyor. Sonradan sıkılaştırılan çevrimdışı doğrulayıcı aynı ham dosyaları tekrar değerlendirdi ve üç özeti bire bir üretti. Kodu sonradan değişen testler yük üretiminde kullanılmadı. Dosya özetleri değişimi denetlemek içindir. Harici imza ve bağımsız zaman damgası yok.

## 4.8.11 · Onayın ölçüme bağlanması

v4.8.9'da başarısız girişimi yalnız toplayıcı belleği biliyordu. İkinci süreç depodaki önceki iki başarılı kayıttan tam dönem çıkardı ve onayı PostgreSQL'e yazdı. [Önceki deney ve yeni sonuç](evidence4819/operator.json) şu ayrımı gösteriyor.

| Kopmadan sonra sağlıklı ölçüm | v4.8.9 | v4.8.19 | Yorum |
|---|---:|---:|---|
| 0 | 200 | 409 | Önceki ölçüm artık kullanılamaz |
| 1 | 409 | 409 | Tek ölçümden dönem oluşmaz |
| 2 | 200 | 200 | Tam ve güncel çiftle izin döner |

[Toplayıcı](monitor_history.py) ölçümden önce [hedefteki işareti](continuity48.sql) değiştirir. İşlem kilidi onay ve uygulama ile ortaktır. Başarılı kayıt ancak girişim kimliği değişmediyse tamamlanır. Eski bitiş mesajı yeni girişimi tamamlayamaz. [Panel](desk48.py) görünümün UUID'sini kontrol eder. [SQL](execution46.sql) karar anında tekrar kontrol eder. Yeni girişim araya girerse önceki onay düşer. Bu muhafazakâr tercih, sağlıklı bir ölçümde bile geciken bir onayın yeniden istenmesi anlamına gelir.

- Ayrı süreçte metadata bağlantısını kesme, başlangıç işareti sonrasında ani süreç çıkışı, eskimiş ekran, iki eşzamanlı onay ve fiziksel uygulama sınandı. Yarış sonucu 200 ve 409. Sonraki kopmada olaylar pending → approved → denied. Hedefte ilgili indeks sayısı 0. Sağlıklı uygulama ve telafi talebi tarayıcı testlerinde ayrı doğrulandı.
- Eski konsol SQL'inden geçiş provasında kurulum işlemi geri alınınca eski imza ve nesil korundu. Kalıcı kurulum nesli 5'ten 6'ya çıkardı ve çalışmayı durdurdu. Bu sınırlı şema deneyi tüm eski kurulumların geri yüklenmesi anlamına gelmez.
- Ölçümü başlatan çağrı hedefe hiç ulaşmazsa hedef bunu anında öğrenemez. İki veritabanı arasında atomik teslim garantisi yok. Ayrı rol, tek toplayıcı ve operatör durdurma prosedürü gerekli. [Kurulum](OPERATOR-v4.8.md) uygulanmadan eski bir hedefte bu güvence yok.

## 4.8.12 · Günlük kopyası

[Denetçi](watchdog47.py) aynı süreçte tek SQLite yazıcısı kullanıyor. Mevcut satırları 2.048'lik bloklarla karşılaştırıyor. İlk, orta ve son satırdaki değişiklik, kısalan günlük ve geçersiz yeni olaylar güvenli başarısızlık testlerinde. Yalnız eklemeler toplu yazılıyor. Yeni dosyalarda WITHOUT ROWID kullanılıyor. Eski tablo otomatik dönüştürülmüyor. PostgreSQL geçmişi hâlâ tümüyle okunuyor. Zaman ve kaynak satır listesi O(n).

| Olay / hedef | v4.8.9 medyan ms | v4.8.19 medyan ms | Fark |
|---:|---:|---:|---:|
| 100 | 39,29 | 40,51 | +%3,1 |
| 10.000 | 90,91 | 98,85 | +%8,7 |
| 100.000 | 486,56 | 425,08 | −%12,6 |
| 250.000 | 1.182,51 | 1.000,84 | −%15,4 |

[Ölçüm](evidence4819/journal.json) her boyutta ilk eşitlemeden sonra değişikliksiz 10 gerçek PG → SQLite taramasının medyanı. Küçük günlükteki maliyet artışı açık. Tekrarlı taramada tek bir sabit hızlanma oranı yok.

Ayrı SQLite deneyi, hedef başına 10 bin ve 250 bin satırda 1/4/8/8/4/1 çağrı. Adayda her boyutta 26/26 başarılı. 250 bin × 8 grubunda eski sürümdeki 16 çağrının 9'unda SQLite hatası vardı, adayda 0. Ön incelemedeki 1/16 farklı bir koşu. Aynı hatanın görülme sıklığı zamanlamaya bağlı. Dört eşzamanlı çağrıda medyan 2.391 → 1.065 ms. Sekiz çağrıda en uzun süre 3.725 → 6.834 ms. Eski sürümde erken hatalar olduğu için 8'li süreden hızlanma iddiası çıkarmıyoruz. Bu zorlama deneyi çok süreçli SQLite yazıcı desteği vermiyor. Bir dosya için tek denetçi süreci çalıştırılmalı.

## 4.8.13–14 · Kota ve havuz

[İzolasyon](resilience47.py) en az üç farklı uçta hedef başına kotayı havuz boyutuna göre sınırlar. Boyut 3 olduğunda bir hedef bir yer tutabilir. İki geciken hedef varken üçüncü hedef hizmet alır. 1 veya 2 bağlantılı havuz üç eşzamanlı hedefi garanti edemez. Bağlantı hesabı tüm süreçler, metadata, işaretleyici, reviewer ve yönetim oturumları dahil küme bazında yapılmalı.

| Hedef | İki süreçte başarılı rapor | Beklenen kapasite reddi | En yüksek hedef p95 ms |
|---:|---:|---:|---:|
| 1 | 22 | 2 | 74,12 |
| 4 | 84 | 4 | 92,76 |
| 8 | 164 | 4 | 144,00 |
| 10 | 204 | 4 | 107,07 |

[Ölçek deneyi](evidence4819/scale.json) sonunda kalan okuyucu oturumu 0. Retler bilinçli doygunluk denemeleri. Ölçüm sayısı hedef başına düşük olduğundan p95 değerleri kapasite taahhüdü sağlamaz. 20 bağlantı örneğinde dört süreç × üç yer + sekiz sabit yer = 20. Ek işaretleyici bağlantısı için bu örnek bütçede pay yok.

[Havuz](monitor_pool.py) yeniden kullanımda ayrı SELECT 1 ağ turunu kaldırır. Salt okunur REPEATABLE READ başlangıcı ve oturum sınırları aynı komuttadır. Yalnız bağlantı teslim edilmeden önceki kopuklukta yeniden bağlantı kurulur. Sorgu hatası tekrar oynatılmaz. Çıkışta ROLLBACK ve DISCARD ALL uygulanır. Hata alan bağlantı kapanır. Eski bir test kaldırılan transaction çağrısına hata bağlıyordu. BEGIN, ROLLBACK ve DISCARD için ayrı ayrı kapatma hatası eklenip havuzun boşaldığı doğrulandı.

## 4.8.15 · Panel ve HTTP

[Canlı sonuçlar](evidence4819/operator.json) · 100 seri GET, 5 ısınma hariç p50 70,56 ms, p95 83,70 ms, hata 0. Önceki kayıtlı p95 85,97 ms. Ayrı koşular olduğundan küçük farkı hızlanma kanıtı saymıyoruz. 10 bin olay, 3 eşzamanlı okuyucu ve 30 istekle p95 169,00 ms. Yarışan POST süreleri 141 ve 153 ms. İki yavaş hedefin üçüncüye yer bıraktığı ayrı deneyde 36 günlük taraması ve 30 canlı HTTP okumasıyla p95 186,61 ms. Hepsi 1.000 ms sınırının altında. Üç okuyuculu tek profil deneyi ile üç profilli deneyin kotaları farklıdır.

Ek olarak aynı kümede v4.8.9 / v4.8.19 / v4.8.19 / v4.8.9 sırasıyla yeni kurulumlarda 100'er okuma yaptık. [Dört blok](evidence4819/http-abba.json) p95 değerleri sırayla 215,31 / 89,54 / 86,41 / 90,91 ms. İki kontrol bloğu arasında büyük fark var. Gecikme sınırı dört ölçümde de karşılandı. Bu oynaklıkla kalıcı bir HTTP hızlanma yüzdesi vermiyoruz.

## 4.8.16 · Test ve kapsam

[İki platform, paydalar, modül eşikleri ve JUnit sayımları](evidence4819/quality.json) · [Önceki kapsam](evidence48/coverage_split.json)

| Ölçüm | v4.8.9 kayıtlı | Windows | Linux | Alt sınır |
|---|---:|---:|---:|---:|
| Genel satır | %94,69 | %97,04 | %97,04 | %96 |
| Genel dal | %92,74 | %95,93 | %95,93 | %95 |
| Uygulama satır | %98,16 | %98,25 | %98,25 | %98 |
| Uygulama dal | %97,21 | %97,56 | %97,56 | %97 |
| Araçlar satır | %87,38 | %94,91 | %94,91 | %90 |
| Araçlar dal | %81,05 | %92,25 | %92,25 | %90 |
| Doğrulayıcı satır | — | %100,00 | %100,00 | %95 |
| Doğrulayıcı dal | — | %100,00 | %100,00 | %95 |

- Önceki Windows kaydı 539 test, 429,29 sn. Aday iki platformda da 572 test, 0 hata, 0 atlama. Pytest konsolunda Windows 763,24 sn, Linux 593,68 sn. JUnit iç ölçümü sırasıyla 762,175 ve 593,674 sn. Windows koşusu daha uzun sürdü. Yeni uçtan uca senaryolar ve eşzamanlı test işleri var. Duvar süresi uygulama gecikmesini ölçmez.
- Genel satır 7.227/7.632 → 7.930/8.172. Dal 2.298/2.478 → 2.496/2.602. Test edilmeyen dal 180 → 106. Genel paydada %95 için 2.472 dal gerekiyor. Ölçüm 24 dal yukarıda. Uygulama satırında %98 için 5.099 gerekiyor, ölçüm 5.112. Bu pay yeni ve kapsanmamış kodla daralabilir.
- 74 uygulama modülü, 233 bağımlılık, döngü 0. Dal içeren her uygulama modülünde kritik grupta %95, diğerlerinde %90 alt sınırı aşıldı. Araç dizini paket olarak tanımlanarak içe aktarılmayan dosyalar da rapora dahil edildi. Alt süreçlerin çalıştırdığı satırlar ana süreç kapsamına otomatik eklenmedi. SQL ve JavaScript bu Python oranlarına dahil değildir.
- `node --check operator48/desk.js`, Windows Chrome ve Linux Chromium ile tarayıcı senaryoları, iki ortamda pip check geçti. FastAPI test istemcisinde Starlette'in httpx kullanımı için bir kullanım dışı bırakma uyarısı var. İstemci geçişi ayrıca doğrulanmalı. Linux yerel imajı CPU paketini (xgboost-cpu) kullanıyor. Uzak GitHub Actions koşusu bu teslimde çalıştırılmadı.
- İlk Linux denemesinde eksik test politikası, Windows denemesinde eski transaction hata taklidi düzeltildi. Sınırdaki dosyalara boş tablo, mevcut şemayı koruma, model önbelleği, eğitimde sorgu ailesi sızıntısı ve JOIN yükü senaryoları eklendi. Geçiş kararı yalnız tam son paketlerden üretildi.

## 4.8.17 · Ham veriden kabul

[Doğrulayıcı](tools/audit48.py) UTC ve monoton süreyi, sıra numaralarını, pencere başına yükü, iki kolun sayılarını, ham özet tutarlılığını, arıza türü ve sonucunu, taramaları ve kaynak serisini birlikte kontrol eder. İki isteklik turlar yaklaşık saniyede bir. Kısa son tur dahil pencere başına kol başına 540–610 kayıt kabul edilir. Kaynak serilerinde en büyük izinli boşluk 30 saniyedir. Kayıp, negatif sayaç, yanlış karar ritmi ve değişmiş özet testleri var. Eski 8 saatlik kanıtın orijinali geçti. Tek pencerenin veri kaybı ve yük seyreltilmesi reddedildi. 24 saat için 86.400 gerçek saniye ve 288 pencere gerekir. Kısa rapor bu kontrolden geçmez.

## 4.8.18 · Üç ardışık prova

[Ham veriden üretilen sonuçlar ve beş dakikalık medyanlar](evidence4819/rehearsal.json) · [Deney sürücüsü](tools/rehearse48.py)

| Süre | Ölçüm / sürüm | Arıza | v4.8.9 p95 ms | Aday p95 ms | Değişim | Üst sınır | GET / POST p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| İlk 15 dk, reddedildi | 1.806 | 3 | 49,202 | 54,833 | +%11,44 | +%10 | — |
| 900,20 sn | 1.806 | 3 | 20,171 | 18,744 | −%7,07 | +%10 | 94,45 / 142,67 |
| 3.600,21 sn | 7.224 | 12 | 18,921 | 17,231 | −%8,93 | +%10 | 92,72 / 144,82 |
| 7.200,20 sn | 14.448 | 24 | 19,515 | 18,085 | −%7,33 | +%5 | 95,18 / 116,13 |

İlk prova sırasında makinede ağır hazırlık ve test işleri de vardı. Panel sürecinde açık tanıtıcı medyanı 328,5'ten 509'a yükseldi. Ölçüm istemcisi artık yanıtları açıkça kapatıyor, 10 saniyelik sorgu ritmi için bağlantıyı 20 saniye açık tutuyor. Havuz düzeltildi. Tekrar sırasında ağır işler ayrıldı. Birden fazla etken değiştiği için ilk başarısızlığa tek bir kesin neden atamıyoruz. İlk koşu kabul toplamına katılmadı.

Üç kabul koşusunda kol başına 23.478 başarılı ölçüm, sıfır normal hata, 39/39 arıza kurtarması, 1.173 panel kontrolü ve 48 ret kararı var. Her beş dakikada bir aktif sorgu bağlantısı sonlandırıldı, boş bağlantı kesildi veya metadata bağlantıları geçici kapatıldı. Her tür 13 kez uygulandı. En uzun arıza ve toparlanma işlemi 190,50 ms. En uzun ölçüm turu aralığı 1,013 sn. Isınma sonrasında arıza yolları bir kez kontrol edilir. Kapanışta kalan oturumlar ve kilitler ayrıca sayılır. Son ölçümde iki kolda da kalan izleme bağlantısı ve kilidi 0.

İki saatlik koşuda 23/24 pencere iyileşti. 22. pencerede 20,784 → 21,114 ms, +%1,59. Beşer dakika kaydırılan 15 dakikalık ve 60 dakikalık aralıkların en kötü farkları −%2,99 ve −%6,47. Örtüşen pencereler bağımsız deney değildir. Birleşik p95 tüm geçerli ham sürelerden hesaplanır, pencere p95'lerinin ortalaması alınmaz.

| Son provada ilk → son 5 dk medyanı | İzleme | Panel | İzin verilen artış |
|---|---:|---:|---:|
| RSS, MiB | 62,47 → 25,13 | 76,01 → 45,59 | 32 |
| Açık tanıtıcı | 278 → 278 | 280 → 280 | 8 |
| İş parçacığı | 4 → 4 | 4 → 4 | 4 |

720 tur sonrası kaynak örneği, yük sürerken 698 ayrı gözlem ve 721 panel kontrolü alındı. En yüksek etkin havuz kullanımı 2. İlk beş dakikanın yüksek belleği farkı olumlu etkiliyor. İkinci pencereden sonra izleme medyanları çoğunlukla 25–26 MiB. Panelde ara sıçramalar var, son bölüm tekrar 45–46 MiB düzeyinde. İlk 15 dakikalık tekrarda izleme tanıtıcı medyanı +7 ile +8 sınırına yaklaştı. İki uzun provada fark 0. Kalıcı tek yönlü büyüme gözlenmedi. Bu veri daha uzun süreli sızıntıyı dışlamaz.

Denetçi ve panel üçüncü kümedeki aynı yardımcı süreçte çalıştı. 10.000 başlangıç olayı son provada 10.058'e ulaştı. Denetçi tarama p95'i 87,37 ms, en uzunu 295,33 ms. POST işlemi reddetme yolunu kullanır. Onay, iptal ve fiziksel değişiklikler ayrı senaryolarda sınandı. Uzun süreli deney her dakika fiziksel indeks oluşturma, sürekli yazma baskısı veya çok sunuculu saha yükü içermiyor.

## 4.8.19 · İki bağımsız hedef

[600 AB/BA turu](evidence4819/paired.json) · 12 ısınmanın ardından aynı hedefte sürümlerin sırası dönüşümlü değişti. Sınır hedef başına en çok +%5 ve hata 0.

| Hedef | v4.8.9 p95 ms | v4.8.19 p95 ms | Fark | Farkın %95 aralığı, ms |
|---|---:|---:|---:|---:|
| sales | 21,850 | 19,797 | −%9,40 | −3,437 … −0,843 |
| logistics | 22,004 | 20,182 | −%8,28 | −3,599 … −0,795 |

Örnek hesap, sales için 100 × (19,797 / 21,850 − 1) = −%9,40. 2.000 yeniden örneklemede ardışık AB/BA çiftleri korundu. İki hedefin iki sürümünde de 600/600 başarılı istek var. Eşzamanlı ağır iş varken önceki ölçümde −%7,59 ve −%3,89 görülmüştü. O aralıkların ikisi de sıfırı içeriyordu. Son koşu bu makinede tutarlı bir iyileşmeyi destekliyor. Sabit makine ve yük dışına genelleme yapılmamalı.

## Yeniden üretme ve sonraki karar

Yalnız geçici, bağımsız PG16 laboratuvarları kullan. Komutlar rol/veritabanı oluşturur, bağlantı sonlandırır ve geçici veritabanında erişimi değiştirir. Ortamı kullanıcı hedeflerine bağlama. Python 3.11, requirements.txt, requirements-lab.txt, Playwright Chromium ve coverage 7.18.0 kullanıldı. LAB_A ve LAB_B bağımsız kümeler, LAB_C ayrı panel kümesi. V34_TEST_DSN ve DATABASE_URL geçici LAB_A'yı göstermeli. v4.8.9 temiz Git arşivi yan dizinde olmalı. Her deney için yeni ortam ve boş çıktı yolu kullan.

```powershell
python -m pip check
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json
python -m tools.gate419
node --check operator48/desk.js
python -m tools.scale47
python -m tools.journal48 ../v489
python -m tools.bench48
python -m tools.rehearse48 ../v489 ../check15 900
python -m tools.rehearse48 ../v489 ../check60 3600
python -m tools.rehearse48 ../v489 ../check120 7200
python -m tools.reliability42 compare ../v489
python -c "from pathlib import Path; from tools.audit48 import verify; print(verify(Path('../check120/raw'),7200))"
```

Sonraki süreye yalnız önceki adım geçince ilerle. Uzun koşunun yanında derleme ve tam test çalıştırma. Kaynak gözlemi için kullanılan psutil sürümü 7.2.2. Ham arşivdeki `additional4819.py` ek deneyi için V489_ROOT eski dizini göstermeli. Betiği aday kökünde standart girdiden çalıştır.

[v4.9 yol haritası](ROADMAP-v4.9.md) önce kesin aday kimliği, uzak CI, geçiş ve yedekten geri yükleme matrisi, disk ve saklama payı, uçtan uca profil dağılımı ve ayrı denetçi sürecini doğrulamalı. 24 saate geçerken son iki saatlik toplamı doğrudan 12 ile çarpıp garanti verme. Özellikle denetçi tam tarihçe okuması, işaretleyici bağlantısının hedefe ulaşamadığı aralık ve süreçler arasında ortak kapasite bütçesi açık riskler.

**Kod okuma** · `monitor_history.capture` → `mark48` → `Desk.run` → `operation`. Bir iş onaylandıktan sonra yeni ölçüm başlayıp metadata yazımı öncesinde süreç kapanırsa hangi SQL ifadesi işin fiziksel etkisini önler? Yanıtı `tests/test_stabilize48.py` içindeki olay sırasıyla karşılaştır.
