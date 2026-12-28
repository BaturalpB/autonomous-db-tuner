# v4.2.9 yerel değerlendirmesi

Karşılaştırma noktası [v4.1.9](https://github.com/BaturalpB/autonomous-db-tuner/tree/v4.1.9), 3c42f02. [Önceden belirlenen ölçütler](ROADMAP-v4.2.md) yerel kabul içindir. v4.1.9 için [ilk ko?u](https://github.com/BaturalpB/autonomous-db-tuner/actions/runs/52346546365) ve [diğer koşu](https://github.com/BaturalpB/autonomous-db-tuner/actions/runs/52346546549) başarılı. v4.2 uzak depoya gönderilmedi.

## Karar

Gölge raporu salt okunur pilotta kullanılabilir. Gerçek zaman aralıklarına ait toplam süreler önceliklidir. Yeni model yalnız çevrimdışı değerlendirmede kullanıldı. Öğrenen iki politika referansları geçemedi. Ayrı deneydeki seçici kural da canlı uygulamaya bağlanmadı. Kalibrasyon yalnız açık seçenekle, yalıtılmış kopyada çalışır.

## 4.2.0 ve 4.2.8 | İzleme ve kesinti

İki ayrı geçici PostgreSQL 16 kümesi aynı makinede, her biri 2 CPU, 768 MiB ve 20 bağlantıyla çalıştı. Her hedefte 60.000 satır ve beş SQL kalıbı kullanıldı. 12 ısınma turundan sonra her sürüm ve hedef için 600 gözlem alındı. Sürümler sırayla AB ve BA, hedefler paralel çalıştı. 2.400 ölçümde hata yok. Bunlar havuz ve rapor maliyetidir. HTTP ve yeni gölge uç noktası bu ölçüme dahil değildir.

| Hedef | P50 önce → sonra (ms) | P95 önce → sonra (ms) | P95 fark | Farkın %95 aralığı (ms) |
|---|---:|---:|---:|---:|
| Sales | 18,755 → 18,791 | 30,651 → 29,900 | −%2,45 | [−4,035, +1,267] |
| Logistics | 18,588 → 18,572 | 31,437 → 30,872 | −%1,80 | [−3,629, +1,908] |

[Süreler](evidence42/comparison.json). P95 sıralı 570. ölçümdür. İkişer turluk eşleşmiş bloklar 2.000 kez örneklendi. İki fark aralığı da sıfır içeriyor. %10 gerileme sınırı aşılmadı. Kalıcı hızlanma iddiası yok.

[Dayanıklılık](evidence42/soak.json). Ayrı testte dört istemci 300,05 saniyede 34.428 başarılı rapor üretti. Dokuz boş bağlantı sonlandırıldı. Beklenmeyen hata yok. Sonunda dört farklı PID ile kapasite ve kapanış denetlendi. Zaman pencerelerinin P95 değerleri 32,7–65,1 ms arasında değişti. Uzun süreli bellek sızıntısını veya tam sunucu kaybını bu beş dakika dışlamaz.

## 4.2.1–2 | Gerçek yazma yükü ve boyut

[Ham ölçümler](evidence42/storage.json). 50.000 siparişten her kol için tekrar oluşturulan tabloda ek (customer_id, status, created_at DESC) B-tree ile yalnız mevcut indeksleri içeren durum karşılaştırıldı. Dört istemci, dört eşleştirilmiş tur, dönüşümlü sıra, kol başına 4.000 işlem. Her yazma bir satır ve synchronous_commit açık. İlk küçük denemede kol başına dört DELETE vardı. Son deneyde en düşük sayı 40 oldu. Toplam 64.000 işlem. Değerler dört turun medyanlarıdır.

| SELECT / INSERT / UPDATE / DELETE | TPS | Okuma P95 ms | Yazma P95 ms | WAL bayt |
|---|---:|---:|---:|---:|
| 90 / 5 / 4 / 1 | 441 → 1.918 | 17,42 → 3,66 | 12,80 → 9,25 | 77.464 → 120.556 |
| 50 / 20 / 20 / 10 | 489 → 1.122 | 18,38 → 2,30 | 15,35 → 8,08 | 368.300 → 566.224 |

WAL, PostgreSQL'in işlem günlüğüdür. Küme genelindeki WAL ekleme konumlarının farkı %55,63 ve %53,74 arttı. Ölçüm aralığı indeks oluşturmayı içermez, arka plan yazmaları dahil olabilir. Okuma yükünün azalması diğer işlemlerin beklemesini de azaltabilir. İlk profilde bir turda yazma P95 %6,3 arttı. İki profil yalnız insan incelemesine uygun. Bu sonuçları başka portföye taşımayın.

**Boyut kalibrasyonu.** 9 eğitim ve 6 ayrı test tablosu. Farklı değer oranı ≤%2, ≤%25 ve üstü için ayrı gerçek / tahmini boyut medyanı hesaplandı. Tahmin bir üst 8 KiB sayfaya yuvarlanır. Altı test tablosunda medyan mutlak yüzde hata %134,58 → %2,31. 60.000 satır ve 50 farklı anahtarda tahmin 1.392.640 bayttan 475.136 bayta indi, gerçek 425.984 bayttı. Bu son örnekte hâlâ yaklaşık %11,5 fazla tahmin var.

Yalnızca PG16, 8 KiB, tek int4 anahtar, en az 10.000 tahmini satır, NULL oranı sıfır ve uygun istatistiklerde uygulanır. Diğer durumlarda ham değer korunur. Laboratuvar fiziksel boyutu da doğrular. Kendi kopyanızın dağılımıyla sınamadan katsayıları canlı karar için kullanmayın.

## 4.2.3–5 | Zaman tahmini ve sıralama

[Eğitim ve ayrılmış sonuçlar](evidence42/learning.json). Commerce ve network şemalarında 96 eğitim, library şemasında 48 seçim, freight ve metering şemalarında 96 dış gözlem. Bölümler ayrı SQL şablonları kullanıyor. Sentetik tablolar benzer yapıda, aynı aile içindeki parametreler ilişkili. Model seçimi dış ölçüm başlamadan donduruldu. Önce bir ısınma, sonra üç EXPLAIN ANALYZE süresinin medyanı. 12 plan özelliği kullanıldı. Gerçek süre, buffer ve filtre sayaçları girdilerde yok.

Ridge seçim MAE 1,913 ms, Random Forest 1,856 ms. Seçilen orman eğitim medyanıyla karşılaştırıldı.

| Dış grup | MAE (ms) | Medyan referans MAE (ms) | RMSE (ms) | R² |
|---|---:|---:|---:|---:|
| Freight | 3,222 | 8,375 | 5,822 | 0,717 |
| Metering | 0,838 | 2,577 | 1,433 | 0,851 |
| Birlikte | 2,030 | 5,476 | 4,240 | 0,767 |
| Ek campus deneyi | 4,259 | 10,334 | 5,701 | 0,723 |

[Campus](evidence42/campus.json) ayrı bir sağlamlık kontrolüdür. Önceki 80 sorgu tekrar ölçüldü. Tarihsel −0,042 başka model ve ölçüm koşullarından geldi. Yeni toplam R² olumlu olsa da lookup, group, join ve anti ailelerinde ayrı R² negatif. Örneğin lookup MAE yalnız 0,405 ms ama aile içi varyans çok düşük. Model her ailedeki ince farkları öğrenmiş sayılmaz.

İlk 20 sorgunun çağrı ağırlıklı gerçek süre payı modelle %64,68, plan maliyetiyle %64,97, gerçek süre bilinse %67,29. Çağrı sayıları deney için deterministik üretildi. Model referansın 0,29 puan gerisinde. Canlı gölge raporu son iki örnekteki ölçümü kullanır. Örneğin 10 çağrı × 10 ms, tek 50 ms çağrıdan önce gelir. Belirsiz satırlar dışarıda kalır ve eksik aralıkta karar verilmez.

Somut sıralama hatası — freight-2-9 için model 6,671 ms bekledi. Gerçek medyan 14,513 ms. Dokuz çağrı 60,04 ms yerine 130,62 ms yük getirdi. Bu sorgu modelin ilk 20 listesine giremedi. Gerçek ilk 20 ile model listesi 16 sorguda kesişti.

## 4.2.6–7 | Ajan ve gölge raporu

İlk deneyde her politika için üç tohum, sekiz eğitim geçişi ve 96 ayrılmış karar kullanıldı. Bunlar 288 farklı karar değildir. Denenen kollar ek segment indeksi, work_mem 16 MB ve eylemsizlik. Ödül okuma kazancından 5 MiB bütçeye göre depolama payı ile 64 satırlık UPDATE gecikme cezasını düşürür. Ceza şema ve kol başına ölçüldü. Bu işlem geri alınır. Karma yük deneyindeki commit dahil P95 ayrı ölçüdür.

| Politika | Ödül | En iyi gözlenen koldan fark |
|---|---:|---:|
| Eylemsizlik | 0 | 0,209 |
| Rastgele | −0,141 | 0,350 |
| Sabit öncelik | −0,215 | 0,423 |
| UCB1 | −0,253 | 0,462 |
| Epsilon greedy | −0,166 | 0,374 |

Şema bazında bakıldığında sabit önceliğin ödülü freight üzerinde +0,277, metering üzerinde −0,707. Metering için 64 satırlık UPDATE medyanı indeksle 0,275 ms'den 0,666 ms'ye çıktı. Bu artış ödüldeki yazma cezasını 1 üst sınırına taşıdı. Aynı yazma ölçümünün o şemadaki tüm kararlarda kullanılması belirsizlik yaratır. 96 karar, 96 bağımsız yazma deneyi anlamına gelmez.

[Ek deney](evidence42/challenge.json) ilk sonuç görüldükten sonra ayrı courier ve energy şemalarında yapıldı. İlk çalışmada ayrım denetimi yanlış etiketlenen dış grubu reddetti. Etiket düzeltildi ve deney baştan yapıldı. Eğitimde en az 10 uygun örnek ve pozitif ortalama ödül gerekiyor. 24 uygun eğitim gözlemi vardı. HypoPG kazancı ≥%50 ve bütçeye sığma koşulu ile yeni 96 kararın 24'ünde indeks, 72'sinde eylemsizlik seçildi. Ödül 0,163, aynı deneyde sabit öncelik 0,075 ve eylemsizlik 0. Bu ayrı bir kuraldır. İlk deneydeki banditlerin başarısı olarak yorumlanamaz.

Courier üzerinde kural +0,223, sabit öncelik +0,341. Energy üzerinde kural +0,103, sabit öncelik −0,192. Toplam iyileşmenin önemli kısmı Energy'de gereksiz eylemlerden kaçınmaktan geliyor. Bir sonraki denemede farklı günlerde bağımsız yazma ve okuma pencereleri toplayıp bu farkın korunup korunmadığını kontrol edin.

Gölge raporu /profiles/{name}/shadow üzerinden son iki kaydı okur. Profil izni ve hedef kimliği gerekir. DDL, yeni snapshot, geri bildirim veya model güncellemesi üretmez. `inspect` inceleme önceliğidir. `abstain` yeterli kanıt yok demektir. Laboratuvarın `manual_review` sonucu da yürütme yetkisi vermez. Commit içermeyen eski indeks deneyi tek başına yeterli sayılmaz.

## 4.2.9 | Sürüm kontrolü

| Yerel kontrol | v4.1.9 | v4.2.9 |
|---|---:|---:|
| Test | 332/332 | 357/357 |
| Atlanan / başarısız | 0 / 0 | 0 / 0 |
| JUnit süresi | 190,08 s | 251,28 s |
| Satır | 3572/3756 (%95,10) | 4033/4221 (%95,55) |
| Dal | 1157/1282 (%90,25) | 1313/1434 (%91,56) |
| Birleşik | %93,87 | %94,54 |
| Modül / bağlantı / döngü | 57 / 191 / 0 | 60 / 201 / 0 |

[Dosya bazlı test sonuçları](evidence42/checks.json) ve [bağımlılık grafiği](evidence42/architecture.json). İlk 352 testlik koşuda dal kapsamı %89,40 idi. Deney sırası, eksik sonuç, aynı küme, kesinti, temizleme ve eksik istatistik kontrolü eklendi. Son koşuda önceki 332 test kimliği korundu. CI eşikleri satır %93, dal %90 ve sıfır atlamaya ayarlandı. Eşik kodu yerelde geçti. Starlette TestClient ile httpx kullanımına ilişkin bir uyarı devam ediyor. İki kümeli GitHub iş akışı elle tetiklenebilir. v4.2 uzak doğrulaması yapılmadı.

## Tekrar ve kod okuma

Gölge raporu için [v4.1 metadata kurulumu](ROADMAP-v4.1.md#metadata) ve en az iki kayıt gerekir. Aynı hedef kimliğine ait son iki kayıt kullanılır. İki kaydı ayrı iş yükü aralıklarında alın.

~~~powershell
python monitor_cli.py --profile sales --shadow
~~~

Deneyler için 3.11 ve requirements-win-py311.lock ile temiz sanal ortam kullanıldı. Test ortamını [önceki sürümdeki gibi](RELEASE-v4.1.md) kurun. LAB_A ve LAB_B birbirinden farklı, atılabilir, yalıtılmış PostgreSQL 16 kümelerinin yönetim DSN'leri olmalı. HypoPG kurulu ve pg_stat_statements önceden yüklenmiş olmalı. Deneyler veritabanı ve geçici rol oluşturur, oturum sonlandırır, yazma yapar ve veritabanlarını kaldırır. Gerçek sunuculara yöneltmeyin. Yükleri aynı anda çalıştırmayın.

~~~powershell
git archive -o ../baseline419.zip v4.1.9
Expand-Archive ../baseline419.zip ../baseline419
python -m tools.reliability42 compare ../baseline419
python -m tools.reliability42 soak
python -m tools.storage42
python -m tools.learning42
python -m tools.learning42 --challenge
python -m tools.campus42
python -m pip check
python -m coverage run -m pytest -q -rs --tb=short --durations=5 --junitxml=results.xml
python -m coverage json
python tools/import_graph.py
~~~

Komutlar JSON'u standart çıktıya yazar. Kaynak ZIP'ten çalışıyorsanız baseline419 ağacını GitHub'daki etiketten ayrıca edinin. Campus komutu kaydedilmiş eğitim ve seçim satırlarından modeli yeniden kurar. Yeni bir model dosyası için learning42 komutuna kullanılmayan yerel bir joblib dosya yolu verilebilir. Deney modeli mevcut runtime_model dosyasının üzerine yazılmaz. Güvenilmeyen model dosyalarını açmayın.

İzole bir kopyada TUNER_LAB_DSN ve gözden geçirilmiş, sabit değerli bir sorgu listesiyle kalibrasyon denemesi yapılabilir. Kalibrasyon seçeneğini kaldırmak ham HypoPG yoluna döner.

~~~powershell
python index_lab.py workload.json --budget-bytes 3000000 --calibration evidence42/storage.json
~~~

İlk okuma için [shadow.rank ve review](shadow.py), [size_calibration.apply_size](size_calibration.py), [planner_eval.fit ve guarded](planner_eval.py), [regression ve soak](tools/reliability42.py). Kontrol sorusu — model MAE'yi düşürmesine rağmen ilk 20 sorgu seçiminde neden kaybedebilir? MAE her gözlemin hatasını eşit tartar. İlk 20'nin payı ise çağrı sayısı ve sıralama eşiğinin iki yanındaki yer değişimlerine bağlıdır.
