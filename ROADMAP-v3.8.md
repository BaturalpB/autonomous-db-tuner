# v3.8 öğrenme ve geliştirme planı

Başlangıç kaydı [denetim raporu](AUDIT-v3.8.md). Aşağıdaki işler planlandı. Sürüm numaraları iş paketlerini gösterir. Her aşama önceki çıktının üzerine kurulur. Testler ve kod incelemesi her aşamada yapılır.

| Sıra | Öğrenme hedefi ve iş | Tamamlandığını gösteren kanıt |
|---|---|---|
| 3.8.1 | Ajan hangi kararı neden aldı? Öneri, doğrulama ve geri bildirim zincirini izle. | Sabit küçük örnekte ödül ve en iyi uygun seçimden fark elle hesapla uyuşur. Aynı bağlamda işlem yapmama, rastgele, kural ve Bandit karşılaştırılır. Her politika ayrı depoda çalışır. |
| 3.8.2 | Bir indeks yazma maliyetine değer mi? Okuma ve yazma karışımlarını dene. | Aynı başlangıç verisiyle okuma ağırlıklı ve dengeli yükte TPS, P95, yazma gecikmesi, indeks boyutu ve tekrarlar arası fark raporlanır. Deney sırası dönüşümlüdür. |
| 3.8.3 | Model yeni veriye genelleniyor mu? | Model seçimine girmeyen ayrı şema ve şablonlarda plan özellikleriyle MAE, RMSE ve R² hesaplanır. Basit referansla karşılaştırılır. Veri kaynağı ve ayrım kaydedilir. |
| 3.8.4 | Optuna ne zaman deneyimden yararlanıyor? | Üç denemeli başlangıç ile beş başlangıç denemesini aşan arama aynı iş yükünde karşılaştırılır. Arama süresi ve ayrı doğrulama kazancı kaydedilir. 3.8.1 tekrarlanır. |
| 3.8.5 | Hangi koşullar testlerin dışında kaldı? | CLI, karmaşık iş yükü ve simülatör hata yollarına test eklenir. Satır ve dal kapsamı ayrı raporlanır. Satır hedefi %90. |
| 3.8.6 | Hata sonrası sistem toparlanıyor mu? | Zaman aşımı, geri alma, çift geri bildirim ve bağlantı kesilmesi sınanır. Modül bazında bulgular ve çözüm kanıtları listelenir. Kritik açıklar kapatılır. |
| 3.8.7 | Başka biri sonuçları tekrarlayabilir mi? | Temiz kurulumda tam test ve benchmark çalışır. Sürüm notları, bağımlılıklar ve Git değişiklikleri gözden geçirilir. Yayın ayrı karardır. |

Sonraki sürümler — [v3.9 mimari ayrıştırma](ARCHITECTURE-v3.9.md) ve [v4.0 izleme kabul ölçütleri ve deneyleri](MONITOR-v4.0.md).

## İlk ders — öneri ile öğrenme

[run_cycle](orchestrator.py) içinde agent.recommend çağrısından başlayıp verify kontrolünü izle.
Doğrulama kapalıyken bu sorgunun yeni ölçümü ve ödülü oluşturulmaz.
Açıkken verify_action sonuçlarını [Feedback.reward](bandit_agent.py) kullanır.

Örnek değerlerle süre 100 ms'den 70 ms'ye düşsün. İş yükü ağırlığı 1, depolama cezası 0,10, yazma cezası 0,05 olsun.
Ödül = 1 × (1 − 70/100) − 0,10 − 0,05 = 0,15. Kod sonucu [−1, 1] aralığına sınırlar.
Yazma cezası 0,25 olursa hangi aksiyon daha iyi olur?

**Kontrol** Ödül −0,05 olur. Ödülü sıfır olan işlem yapmama seçeneği daha iyidir. Bu iki seçenek için kaçırılan ödül 0,05 olur.

## Deney ilkesi

İlk karşılaştırmada aynı uygun aksiyonların ölçülmüş sonuçlarını kullan. Ajan seçimden önce sonuçları görmemeli ve sadece seçtiği aksiyondan öğrenmeli. Ölçülmemiş aksiyona sıfır yazma. Tüm uygun seçenekler ölçülmediyse en iyi seçime göre farkı eksik işaretle. Ortak bütçenin sonraki kararları değiştirdiği tam döngüyü ayrı ölç. Aynı sorgu sırası ve farklı rastgele tohumlarla tekrarla. Öğrenme iddiası için erken ve geç dönem sonuçlarını ve bağımsız değerlendirmeyi karşılaştır.

## v3.8.1 — Kontrollü karşılaştırma tamamlandı

[Deney](agent_eval.py) · [54 ölçüm ve kararlar](agent-v381.json) · [Testler](tests/test_agent_eval.py)

Python ortamında kayıtlı ölçümleri tekrar değerlendirmek için `python agent_eval.py` çalıştırın.
İlk deneyin sonuç dosyasını yenilemek için yerel Compose ortamında `python agent_eval.py --collect` çalıştırın. Bu işlem geçici veritabanı kullanır ve agent-v381.json üzerine yazar.
`python -m pytest -q tests/test_agent_eval.py tests/test_bandit_agent.py tests/test_orchestrator.py` ile 18 test geçti.

Q1, Q3 ve Q5 için ilk indeks adayı, üç denemeli ayar araması ve işlem yapmama ayrı ayrı ölçüldü. Her deneme geri alındı. Sorgu başına 5 MiB bütçe, birim ağırlık ve sabit düşük bütçe payı etiketi kullanıldı. Kural, uygunluk listesinin ilk seçeneğini alır. Burada üçünde de indeks seçer. Her yönteme aynı ölçümler verildi. İlk dört turdaki 12 karar sekiz kez oynatıldı. Son iki turdaki altı kararda politika güncellenmedi. Sonuçlar 7, 42, 101 tohumlarının ortalamasıdır. UCB1 deterministiktir. Tohum sayısı bağımsız PostgreSQL ölçümü sayısını artırmaz.

| Yöntem | İlk eğitim | Son eğitim | Ayrılan ölçüm | Ortalama kaçırılan ödül |
|---|---:|---:|---:|---:|
| İşlem yapma | −0,0254 | −0,0254 | 0,0050 | 0,1468 |
| Rastgele | 0,0406 | 0,0678 | −0,0681 | 0,2199 |
| Öncelik kuralı | 0,0771 | 0,0771 | −0,0689 | 0,2207 |
| UCB1 | 0,0352 | 0,0576 | −0,0332 | 0,1850 |
| Epsilon-Greedy | 0,1370 | 0,1522 | −0,0764 | 0,2282 |

Ödüller birimsizdir. İşlem yapılmadığında bile iki zaman ölçümü farklı çıkabilir.
En iyi gözlenen sonuca göre fark ölçüm gürültüsünden etkilenir. Yeni şablonlar, ortak bütçe, SQL dönüşümü ve istatistik güncellemesi bu deneyin dışında kaldı. Ajan üstünlüğü gösterilemedi. 3.8.4 sonrasında aynı protokolü yeni verilerle tekrarla.

Kod okuma alıştırması — replay içinde frozen koşulunu incele. 12 × 8 + 6 karar için kaç geri bildirim olmalı? Öğrenen yöntem başına ve tohum başına 96. Son altı karar yalnızca değerlendirme içindir.

## v3.8.2 — Karışık iş yükü karşılaştırması tamamlandı

[Motor](mixed_bench.py) · [16 fazın ham verisi](mixed-v382.json) · [Testler](tests/test_mixed_bench.py)

Yerel Compose ortamında proje sanal ortamından `python mixed_bench.py` çalıştırmak ölçüm dosyasını yeniler. Geçici veritabanında her faz için orders tablosunun 50.000 satırı ve birincil anahtarı kopyalanır. Dış anahtarlar kopyalanmaz. Ek B-tree anahtarı (customer_id, status, created_at DESC). 4 bağlantı × 100 autocommit işlemi × 16 faz. Tur içinde aynı işlem listeleri, ayrı yazma anahtarları ve ısınma sorgusu kullanılır. İndeksli faz çift numaralı turlarda ikinci, tek numaralılarda ilk çalışır (0–3).

| SELECT/INSERT/UPDATE/DELETE | Ek indeks | TPS (4 tur) | Medyan TPS | Genel P95 ms | Okuma P95 ms | Yazma P95 ms |
|---|---|---|---:|---:|---:|---:|
|90/5/4/1|yok|546,441,520,535|527|12,95|13,43|9,56|
|90/5/4/1|var|1496,2017,461,2762|1757|6,07|3,06|10,44|
|50/20/20/10|yok|478,474,450,626|476|14,71|15,94|13,48|
|50/20/20/10|var|812,965,1055,1082|1010|7,80|2,72|8,37|

P95 sütunları faz yüzdeliklerinin medyanı. İki profilde ek indeksin medyan boyutu 2.056.192 bayt. Kısa koşular, tek okuma şablonu ve ilk 500 müşteriye odaklanma genellemeyi sınırlar. Yazma süreleri eşzamanlı okumaların kaynak tüketiminden de etkilenir. İndeks kurulum maliyeti hariçtir. Ajanın seçimi ölçülmedi.

Alıştırma — schedule ve summarize fonksiyonlarını izle. Okuma ağırlıklı fazda yazma P95 hangi örnektir? 40 yazma için artan sırada 38. gözlem.

## v3.8.3 — İlk dış doğrulama tamamlandı

[Deney](external_validation.py) · [Ölçümler](external-v383.json) · [Testler](tests/test_external_validation.py)

Yerel Compose sunucusu, .env, mevcut e-ticaret CSV ve model ile proje ortamında `python external_validation.py` raporu yeniler. Kayıtlı model değişmez. CSV özeti v3.8 deneyiyle aynı. Geçici campus şemasında 10.000 öğrenci, 80.000 kayıt ve 5 şablon × 16 parametre kullanıldı. EXPLAIN planından tahmin üretildikten sonra bir ısınma ve beş çalıştırmanın medyanı alındı. PostgreSQL yürütme süresi ölçüldü.

| Yöntem | MAE ms | RMSE ms | R² |
|---|---:|---:|---:|
| XGBoost planner | 6,106 | 12,385 | −0,042 |
| Eğitim medyanı 4,744 ms | 10,328 | 14,783 | −0,485 |

Şablon MAE değerleri (ms) lookup 0,045, group 3,973, join 5,288, rank 17,526, anti 3,699. Model sabit tahmini geçse de kare hata toplamı test ortalaması referansından %4,2 yüksek. Aynı şema içinde parametreler ilişkili. Tek makine ve tek sentetik şema geniş genelleme kanıtı sağlamaz. Bu sonuçlara göre model ayarlanırsa sonraki nihai test için yeni veri ayır.

Kontrol — rank k=80 için 88,638 ms tahmin ve 49,331 ms ölçüm arasındaki mutlak hata 39,307 ms. Tek büyük hata RMSE üzerinde MAE'ye göre daha etkilidir.
## v3.8.4 — Ayar bütçesi ve ajan tekrarı

[Arama](config_eval.py) · [27 arama](config-v384.json) · [Ajan tekrarı](agent-v384.json)

Q1, Q3 ve Q5 için 42, 7, 101 tohumlarıyla yöntem sırası döndürüldü. Ayarlar seçildikten sonra aynı sorguda yeni yedi ölçümün medyanı karşılaştırıldı. Pozitif fark hızlanmadır. Her satır dokuz aramanın medyanıdır.

| Yöntem | Arama ms | Kazanç ms | Pozitif |
|---|---:|---:|---:|
| Optuna başlangıç 3 |116,48|0,010|5/9|
| Rastgele 8 |258,31|0,006|5/9|
| Optuna 5 başlangıç + 3 TPE |249,32|−0,248|3/9|

run_cycle(db, config_trials=8) ile TPE denenebilir. Varsayılan 3 başlangıç denemesidir. Optuna yoksa rastgele arama yapılır. Küçük örnek ve kısa sorgular nedeniyle genelleme sınırlı. Rastgele yöntem tekrarsız örnekler, Optuna aynı ayarı tekrar seçebilir.

Yerel Compose ve .env ile proje ortamında python config_eval.py ve python agent_eval.py --collect --output agent-v384.json raporları yeniler. Ajan tekrarında 8 deneme kullanıldı. Ayrılan altı kararda ortalama ödül Epsilon-Greedy 0,1134, UCB1 0,0959, işlem yapmama 0,0357. Önceki deneyle ölçümler farklı olduğu için nedensel karşılaştırma yapılamaz. 19 hedefli test geçti.

Kod kontrolü — config_tuner.py içindeki best_ms ile config_eval.py içindeki after_ms farkını incele. İlk değer aday seçimi için kullanılan minimum, ikincisi yeni örneklerden hesaplanan medyandır.

## v3.8.5 — Satır hedefi karşılandı

[28 yeni test](tests/test_v385.py) ile PostgreSQL ve Chrome dahil 159 test geçti, atlanan yok. Süre 119,64 sn. Starlette/httpx uyarısı sürüyor. Satır kapsamı 2274/2501 (%90,92), dal 675/802 (%84,16), birleşik %89,28. CLI 159/164, complex_workload 26/26, simulator 97/101 satır. Önceki sürümde dosya kümesi farklıydı.

README test ortamıyla python -m coverage run -m pytest -q -rs ve python -m coverage json -o coverage.json çalıştırın. CI ayrı oranları gösterir. İki bellek içi mutasyon (sıfır bütçeyi reddetme, orchestrator kilit koşulunu ters çevirme) ilgili testleri düşürdü. Genel mutasyon skoru hesaplanmadı.

Kod incelemesi — test_real_rollback ikinci ölçümde istisna üretir. İndeks listesi geri dönmeli ve kayıt sayısı artmamalı. Sonraki denetimde bağlantı kopması ile normal Python istisnasının kurtarma farkını incele.
## v3.8.6 — Güvenilirlik denetimi

[Regresyonlar](tests/test_v386.py). Tam koşu 162 geçti. Son CLI kilit düzeltmesinden sonra python -m pytest -q tests/test_v385.py tests/test_v386.py ile 35 geçti. İki koşuda da Starlette/httpx uyarısı var. Test bağlantıları ve Chrome için README ayarları gerekir.

| Önem | Modül | Bulgu ve karar |
|---|---|---|
| P1 | history | Eşleşmeyen onay artık ValueError üretir. SQLite kaydı ile PostgreSQL onayı ayrı commit edilir. |
| P1 | orchestrator | Bozuk olayın tüm kuyruğu durdurması giderildi. Payload korunarak policy_status invalid yapılır. Sağlam kayıtlar işlenir, hata raporlanır. Operatör hatayı düzelttikten sonra aynı olay kimliğiyle pending durumuna döndürebilir. |
| P1 | tuner_cli | Varsayılan analiz, verify ve write-overhead artık API ile 603006 kilidini paylaşır. İkinci bağlantıda çakışma testi geçti. |
| P2 | simulator | Dış transaction içinde başarısız plan ölçümü savepoint ile ayrıldı. Sıfıra bölme hatası korunuyor ve HypoPG listesi boş kalıyor. |

Bu kapsamda doğrulanmış açık P0 yok. Ayrı bağlantıdan DDL geri alımı, 50 ms kilit zaman aşımından sonra bağlantı kullanımı, sekiz eşzamanlı teslimde tek politika güncellemesi ve 50 küçük bütçe örneğinde tam arama eşitliği sınandı. SQLite olay kimliği kaybolursa veya iki depodan biri eski yedeğe dönerse bu garanti geçerli değildir. Bağlantı kapatma testi ağ bölünmesini simüle etmez.

İnceleme sınırları — API kilidi, SQL ayrıştırma ve ölçülebilir sorgu filtresi, bütçe seçimi, geçmiş ve politika akışı incelendi. SQL izin listesi için ayrı yetkili rol denetimi, uzun süreli yük, gerçek deadlock ve bağımsız ML doğrulamasındaki negatif R² açık takip konularıdır. Sürüm öncesi son ağaçta tam paket tekrarlanmalı.

Kod okuma noktası — test_disconnect_and_timeout ve test_hypopg_nested_error. İlki ayrı oturumdan kalıcı durumu, ikincisi mevcut oturumun kullanılabilirliğini kontrol eder.

## v3.8.7 — Yerel sürüm doğrulaması

Windows x64, temiz Python 3.11.3 ortamı, Git indeksinden ayrı kaynak kopyası, yerel PostgreSQL 16 ve Chrome. 166 test geçti, 0 atlandı, 1 Starlette/httpx uyarısı, 169,37 saniye. Satır 2301/2531 (%90,91), dal 685/818 (%83,74), birleşik %89,16. Test dosyaları ve paket dışındaki geçici belge yardımcısı hariç tutuldu. pip check geçti. Windows bağımlılıkları requirements-win-py311.lock içinde. Docker imajının yeniden kurulumu, uzak CI ve GitHub yayını yapılmadı. [Teknik özet](TECHNICAL-v3.8.md) ve [değişiklikler](CHANGELOG.md).
