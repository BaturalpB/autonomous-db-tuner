# v4.8.9 · Operatör deneyimi ve kabul raporu

[Ön kayıt](PROTOCOL-v4.8.md) · [İşletim](OPERATOR-v4.8.md) · [Kanıtlar](evidence48/) · [v4.9](ROADMAP-v4.9.md)

Başlangıç release/v4.7.9 `4a9e8fdcf78f228f26276d4590454690deafdc98`. [Önceki Python CI](https://github.com/BaturalpB/autonomous-db-tuner/actions/runs/52971359562) başarılı. v4.7 için ayrı GitHub performans işi başlatılmamıştı. Bu sürümün kabul planı deneylerden önce `4956c06` kaydında tanımlandı. Laboratuvar yalnız atılabilir PostgreSQL 16, HypoPG, pg_stat_statements, Python 3.11 ve gerçek Chrome içerir. Kalıcı hedefte işlem veya pilot yapılmadı.

## Karar akışı

| Paket | v4.7.9 | v4.8.9 |
|---|---|---|
| 4.8.0 | Eski demo ve salt okunur monitor API | Bağımsız operatör süreci, örnek rapor, canlı hedefe ayrı giriş |
| 4.8.1 | CLI'da hedef ve roller, izleyicide profil listesi | Profil başına viewer veya reviewer, hedef özeti, ayrı havuz görüntüsü |
| 4.8.2 | Sayaç boşluğu API yanıtında | Son kayıt ve yaş, iki farklı kapsam, LIMIT, gözlem ve kopya durumu |
| 4.8.3 | Öneri ve başvuru farklı görünümlerde | Aynı işte sorgu ailesi özeti, tablo, sıralı anahtarlar ve alternatifler |
| 4.8.4 | Oluşturma WAL ve kilit maliyeti ayrı deneyde | Yeni işte tahmin, klon ve hedef ölçümleri. DDL WAL ile kilit alma ayrı tutulur |
| 4.8.5 | Teknik ret kodları | Gerekçe ve eşik, eksik değerler için boş hücre |
| 4.8.6 | Reviewer CLI | Tarayıcıda onay, ret, onay iptali ve acil durdurma. Worker hakları yok |
| 4.8.7 | Ayrı geçmiş ve denetçi | Son 100 iş ve olay, telafi talebi, kimlik uyuşmazlığında engelleme |
| 4.8.8 | Kanala göre farklı veri yapıları | Tek karar sözleşmesi, CLI, API, ekran ve JSON |
| 4.8.9 | Önceki testler ve uzun dönem raporları | 14 tarayıcı senaryosu, üç ek sunucu testi ve ayrı panel gecikme ölçümü |

[Tarayıcı](operator48/desk.js) → [operatör API](operator_api.py) → [Desk.run](desk48.py) → [ortak görünüm](review48.py) → [PostgreSQL durum kontrolü](console48.sql). Asıl DDL yetkisi [operation](execution46.sql) içindeki ayrı worker kimliğinde kalır. CLI görünümü [report48](tools/report48.py) üzerinden aynı modele bağlanır.

Örneğin aynı iş için iki onay gelirse ilk komut bekleyen satırı approved yapar. İkinci istek eski durum ve olay sırası taşır. Uygulama ön kontrolü ve PostgreSQL hedef kilidi altındaki kontrol bu isteği reddeder. Yanıt kaybı da ikinci etki oluşturmaz. İstemci otomatik yeniden göndermez, operatör yenileyerek kalıcı durumu okur. Acil durdurma işlem sırasını beklemeden izin neslini değiştirir. İşlem ortasında kilitlenmiş sunucuda anında kesme garantisi yoktur.

**Onay sınırı.** Veritabanındaki izin, tablo imzası ve 60 saniyelik kanıt penceresine ek olarak son iki kayıt tutarlı olmalı. Yeni veya eksik ölçüm, hedef uyuşmazlığı, 900 saniyeden eski kayıt, kesilmiş örneklem veya dış günlük uyuşmazlığında onay verilmez. Son ölçümde aynı aday ve ilgili sorgu aileleri ilk sekiz öneri içinde bulunmalıdır. İstisnai düşük kapsamı otomatik yeterli kabul eden bir yüzdelik eşiğimiz yok. Tüm sorguların çözüldüğü iddiası da yok. Sorgu yüzdesi çözülen kayıt sayısını, iş yükü yüzdesi bu kayıtların süre payını gösterir.

**Gözlem ve izin farklı zaman pencereleridir.** Panel, son hedef gözlemini ve seçilen işin sabit ölçümlerini aynı ekranda gösterir. Eski başvurunun tahmini güncel yükten yeniden hesaplanmaz. Tahmin planlayıcının maliyet farkıdır. Klon okuma kazancı ayrı bir fiziksel laboratuvar ölçümüdür. Gerçek sonuç ayrı worker ve işlem sonrası gözlemle gelir. Boş sonuç henüz etkisi bilinmiyor demektir. Sorgu ailesi PostgreSQL queryid özetidir, sorgu metnini açığa çıkarmaz.

## Davranış ve testler

[Entegrasyon kodu](tests/test_operator48.py) · [Deney listesi ve süreleri](evidence48/operator.json) · [Geçiş](evidence48/upgrade.json)

| Tarayıcı senaryosu | Gözlenen koşul |
|---|---|
| Örnek, klavye, mobil | 390 px genişlik, klavye ile giriş, örneğe geri dönüş, hedefe etki yok |
| Yetkisiz giriş ve viewer | Geçersiz anahtar reddedildi, salt okunur rolde karar yok |
| Çift gönderim ve iptal | Bir onay, bir iptal. API tekrarında 409 |
| Ret ve iş seçimi | Yalnız seçili kayıt rejected, diğeri pending |
| Süresi geçen teklif | Açılmış diyalogdan gelen eski onay engellendi |
| Çevrimdışı | Son görünüm okunur, kararlar kapalı, bağlantı dönüşünde elle yenileme |
| Acil duruş | Duruş günlüğe işlendi, eski iş oluşturulamadı |
| İstatistik yok | Ölçüm uyarısı görüldü, onay verilmedi |
| Gözlem boşluğu | Eksik aralık gösterildi, onay verilmedi |
| Günlük kopyası farklı | Çelişki görünür, onay kapalı |
| Aynı adlı yeni fiziksel indeks | Kimlik farklı, telafi kapalı |
| Dört kanal ve telafi | CLI, API ve indirilen JSON eşit. Ekran satırları ve birimler kontrol edildi. Operatör talebi ardından ayrı worker geri aldı |
| İki gerçek profil | İkinci profilde eski karar temizlendi, çapraz POST 409. İkinci veritabanında sıfır olay |
| Commit sonrası yanıt kaybı | Sunucu onayladıktan sonra yanıt düşürüldü. Yenilemede tek onay görüldü |

Testler geliştirilirken iki profil kuran düzenek yönetim bağlantıları tuttuğu için kapasiteye çarptı. Gereksiz oturumlar serbest bırakıldı. Bir yuvalı havuzla profil değişimi ayrıca sınandı. Durdurulmuş boş hedefin yürütme ve iş durumları ayrı doğrulandı. 390 px genişlikte eşikler için yatay kaydırma ihtiyacı mobil satır düzeniyle giderildi.

v4.7.9 ağacının özgün kurulumuyla eski bir onay oluşturuldu. Yeni kurulum yürütmeyi kapattı. Önceki izin yeni dönemde denied oldu. Eksik tahmin null kaldı. Geçiş tek kullanımlık deneyde sınandı. Tüm geçmiş sürümlerden yükseltme ve tam sürüm düşürme v4.9 işidir.

## Performans

[İzleme ölçümleri](evidence48/comparison.json) · [Panel HTTP](evidence48/http.json)

İki ayrı PostgreSQL 16 kümesinde 12 ısınma turundan sonra 600 AB/BA turu. Her hedef ve sürüm için 600, iki hedef ve iki sürüm için toplam 2.400 geçerli rapor, hata sıfır.

| Hedef | P50 v4.7.9 → v4.8.9 | P95 v4.7.9 → v4.8.9 | P95 farkı | Eşli %95 fark aralığı |
|---|---:|---:|---:|---:|
| A | 12,9745 → 12,8695 ms | 20,188 → 19,642 ms | −%2,70 | −2,122 … +2,179 ms |
| B | 12,9245 → 12,758 ms | 20,469 → 19,287 ms | −%5,77 | −2,621 … +1,293 ms |

P95 değişimi 100 × (yeni / eski − 1). İki hedef de +%5 sınırını geçti. 2.000 eşli yeniden örnekleme sonucunda aralıkların ikisi de sıfırı içeriyor. Kesin hızlanma gösterilmedi. Aynı okuma işlevinin regresyon deneyi HTTP veya onay maliyetini ölçmez.

Panelde [yerel HTTP deneyi](tools/bench48.py) ayrı olarak 5 ısınma ve aynı bekleyen işe 100 seri GET içerir. 0 hata, P50 70,186 ms, P95 85,968 ms, maksimum 304,165 ms. Önceden tanımlanan P95 bütçesi 1.000 ms. Tek hedef, kısa geçmiş ve yerel bağlantı. Tarayıcı çizimi, internet, eşzamanlı kullanıcılar, büyüyen günlük ve karar POST gecikmesi bu bütçeye dahil değil. v4.7.9'da eşdeğer panel uç noktası yoktu.

Sekiz saatlik v4.7 deneyini v4.8 için yeniden saymadık. Yeni panelle birlikte uzun süre ve yük dağılımı için v4.9'da 24 saatlik ayrı kabul planlandı.

## Temiz yerel doğrulama

[Test kapıları](evidence48/checks.json) · [Kapsam](evidence48/coverage_split.json) · [Mimari](evidence48/architecture.json)

| Ölçüt | v4.7.9 | v4.8.9 |
|---|---:|---:|
| Test | 522 | 539 |
| Hata / atlanan | 0 / 0 | 0 / 0 |
| Satır | %94,57 | %94,69 |
| Dal | %92,61 | %92,74 |
| Uygulama satır / dal | %98,06 / %97,12 | %98,16 / %97,21 |
| Kapsama dahil deney araçları satır / dal | %87,36 / %81,32 | %87,38 / %81,05 |
| Modül / yönlü bağımlılık / döngü | 71 / 220 / 0 | 74 / 233 / 0 |
| Süre | 405,58 sn | 429,29 sn |

Eski 522 test kimliği korunuyor. Temiz kopyada son sonuç 7.227/7.632 satır ve 2.298/2.478 dal. %93 ve %90 sınırları geçildi. 22 kritik uygulama modülünde dal kapsamı ≥%95, ölçülebilen diğer uygulama modüllerinde ≥%90. Yeni modüller desk48 38/38, operator_api 2/2, review48 49/50. Python ölçümü JavaScript ya da SQL için yüzde vermez. Tarayıcı ve PostgreSQL kontrolleri bu nedenle ayrıca listelendi. Araçların dal oranında 0,27 puan düşüş var. Bağımlılık kontrolü temiz. Starlette TestClient ile httpx için bir kullanım ömrü uyarısı sürüyor.

## Tekrar komutları

Ayrı, boş iki PG16 laboratuvarı kullan. Gerekli eklentiler, test rolleri ve tarayıcı kurulumu önceki sürümle aynı. LAB_A ile LAB_B farklı test kümeleri, V34_TEST_DSN ve DATABASE_URL atılabilir kaynak, baseline479 v4.7.9 ağacıdır. Bunlar üretim hedefi olmamalı.

```powershell
python -m pip check
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json
python -m tools.gate419
python -m tools.bench48
python -m tools.reliability42 compare ../baseline479
```

## Açık sınırlar ve inceleme önerisi

Panelin yerel bağlantı havuzu izleme sunucusundaki diğer süreçlerin toplamını göstermez. Ekran son okunan anı temsil eder. Dış kopyanın son 100 satırı ve son kontrol saati panelde denetlenir. Denetçinin tam geçmiş maliyeti büyümeye devam eder. Farklı veri depolarında tek atomik okuma yoktur. Kullanıcı erişim anahtarı profil ve rol doğrular. İnsan kimliği için ayrı kimlik yönetimi gereklidir. Gerçek üretim kanıtı, yükseltme ve geri dönüş kapsamı, uzun yük ve pilot [v4.9](ROADMAP-v4.9.md) aşamasındadır.

**Kod okuması.** [Kaybolan yanıt testi](tests/test_operator48.py) ile [console48](console48.sql) içindeki durum ve nesil kontrollerini izle. İlk istek commit olduktan sonra tarayıcı hata görürse ikinci bir onay neden gerekmiyor? İşlem sonucunun kaynağı PostgreSQL'deki kalıcı durumdur. Yenileme bu yüzden kör tekrardan daha güvenlidir.
