# v4.6.9 · İnsan onaylı indeks yaşam döngüsü

[Ön kayıt](PROTOCOL-v4.6.md) · [Operatör kılavuzu](OPERATOR-v4.6.md) · [Ölçümler](evidence46/) · [v4.7](ROADMAP-v4.7.md)

Başlangıç v4.5.9 `805c2459623fe8fa2bb6e314f221f32977ebbfed`. Deney koşulları `5519b53` kaydında donduruldu. Deneyler geçici PostgreSQL 16 veritabanlarında, kontrollü sentetik trafik ve ayrı kullanıcı bağlantılarıyla yürütüldü. Operatör adımlarını deney sürücüsü ayrı rol ile canlandırdı. Gerçek müşteri verisi, üretim trafiği veya canlı pilot kullanılmadı.

## Önceki sürümden farkı

| Konu | v4.5.9 | v4.6.9 |
|---|---|---|
| Karar kaynağı | Çevrimdışı model ve politika ölçümü | Tam çözümlenmiş gözlem, ayrı klon kanıtı ve insan onayı |
| DDL yaşam süresi | [approval_lab.rehearse](approval_lab.py) her denemeyi aynı işlem içinde geri alıyordu | Ayrı süreçte kalıcı oluşturma, bağımsız gözlem ve talep üzerine kalıcı telafi |
| Bağlantı kesilmesi | Talep edildi kaydından sonra belirsiz durum mümkün | Hedef günlüğü ve indeks aynı transaction içinde, tekrar teslimden önce uzlaşma |
| Yetki | İzleme ve yalıtılmış prova | Ek kurulum ve özel roller gerekiyor, varsayılan kapalı |
| Performans | Tahmin hatası, sıralama ve politikalar | Gerçek DDL, yazma P95, okuma, WAL, fiziksel boyut ve TPS |
| Deneysel ajan | Üstünlük doğrulanmadı | Durumu değişmedi. Uygulama yetkisi kazanmadı |

İki deneyin iş yükü ve saydığı birim farklı. Önceki 300 kararın bir bölümünü yeni 100 işlemle karşılaştırarak ajan başarısında artış çıkarılamaz.

## v4.6.0–3 · Onay kimliği ve yetki

[tools/install46.py](tools/install46.py) → [executor46.packet](executor46.py) → [execution46.sql](execution46.sql). Kurulum DBA tarafından bir kere yapılır. Uygulayıcı web sürecinden ayrı CLI ile çalışır. İzleyici rolü korunur. Kanıt sorumlusu, operatör ve uygulayıcı ayrı girişlerdir. Yeni nesnelerin sahibi doğrudan bağlanamayan, izinli tabloya sahip bir roldür.

Tek sıradan B-tree tasarımı için şema, tablo ve sıralı anahtarlar kilitlenir. Kimlik profil, sistem kimliği, veritabanı OID'si ve hedef soyuna bağlıdır. Onay paketi kayıt, klon ölçümü, aday, fiziksel tablo, şema, bütçe, sürüm, ölçüm zamanı ve başvuru anahtarını kapsar. Onaylayan kullanıcı ve onay zamanı PostgreSQL oturumundan kaydedilir. Kısmi çözüm, geçmiş modelden gelen tek başına tahmin, kopyasıyla aynı hedef, bütçe aşımı ve süre dolumu ret nedenidir. İçerik özeti harici imza yerine geçmez. Yetki rolleri ve kanıt sorumlusunun veri kaynağına güvenilir.

## v4.6.4–5 · Çakışma ve kopma

```text
pending → approved → applied → verified → undo_requested → reverted
   ↓          ↓          ↓                      ↓
cancelled   denied     review                 manual
```

Hedefte ortak bir işlem kilidi ve başvuru satırı kilidi kullanılır. Süre dolmuş veya değişen şemaya bağlı bir onay çalışamaz. Kilit sırası, eşzamanlı iki istemcinin aynı adaya ayrı yan etkiler üretmesini engeller. Başvuruyu yeniden gönderirken ilk içeriği ve kimliği korumak gerekir.

Kopma commit'ten önceyse PostgreSQL aynı işlemdeki indeks değişikliğini ve günlük değişikliğini birlikte geri alır. Commit'ten sonra cevap kaybolduysa katalog ve işlem kaydı zaten değişmiştir. Aynı istek tekrar geldiğinde fiziksel kimlik kontrol edilir. Kontrolü geçen önceki sonuç geri döner. Uygulayıcı, onay ve telafi dışında serbest SQL girişi kabul etmez.

## v4.6.6–7 · Operasyon bütçeleri

Aynı iş yükünde her ölçüm penceresi 20 nokta okuma, 20 INSERT, 20 UPDATE ve 20 DELETE içerir. Tek istemci her işlemi ayrı commit eder. Deney tablosunda 60.000 satır vardır. id alanı okuma ile UPDATE ve DELETE koşullarında kullanılır. Bu dağılım indeks için elverişlidir. Ölçümün tek istemcili olması ve her yazma türünde 20 gözlem bulunması kuyruk gecikmesinin genellenebilirliğini sınırlar.

- Gerçek boyut en çok 5 MiB. Laboratuvar kullanılabilir alanı Docker veri dizinindeki boş alanla 256 MiB laboratuvar kotasının küçüğünden veritabanı boyutu çıkarılarak hesaplandı. Canlı ortamda yetkili dış ölçüm gerekir.
- [decision_budget.assess](decision_budget.py) WAL/yazma, WAL/saniye, TPS, toplam ve tür bazında yazma P95, okuma kazancı ve kademeli maliyet koşullarını uygular. WAL farkı küme genelindeki LSN değişiminden alınır. Her ölçüm penceresi indeks kurulumunun dışında tutuldu. DDL WAL maliyeti bu sonuçtan çıkarılamaz.
- Üst sınır aşımı veya gözlem eksikliğinde onaylanan işlem gözden geçirilir. Kalıcı indeks otomatik silinmez. Durdurma anahtarı nesil sayısını değiştirir. Bekleyen eski onay yeniden açılınca geçerli olmaz. Uzlaşmayı CLI tetikler. Sürekli tarayıcı v4.7 işidir.

## v4.6.8–9 · Telafi ve sınır durumları

Geri alma yeni bir işlemdir. Tablo kilidi altında indeksin OID'si, sahibi, dosya düğümü, tanımı, geçerliliği ve bağlı olduğu tablo karşılaştırılır. Boyutun olağan büyümesi nesne kimliğini değiştirmez. Çakışma, kilit engeli, belirsiz sahiplik veya aynı isimde yeni nesne varsa otomatik silme durur.

[Test grubu](tests/test_executor46.py) ve [kurtarma provaları](tests/test_recovery46.py) gerçek oturumlarla çalışır. Özel olarak aynı adla yeniden oluşturulan indeksi koruma, başarısız benzersiz concurrent oluşturma girişiminden kalan geçersiz kullanıcı indeksi, işlem kilidi, onay sonrası şema değişikliği, eşzamanlı farklı ve aynı başvurular ve commit sınırında bağlantı kaybı sınanır. Kilit beklemeyen normal CREATE INDEX yazıcıları oluşturma boyunca bekletebilir. Bu yüzden büyük tabloya bakım penceresi olmadan uygulama önerilmiyor.

## Kabul sonuçları

[İlk seri](evidence46/initial.json) · [Son kodla kabul serisi](evidence46/lifecycles.json) · [Medyanlar](evidence46/medians.json)

İlk seride 100 iş, 80 kopma, 88 performans kabulü ve 12 inceleme görüldü. Sonrasında istemci denetimine ek olarak veritabanı işlevinde bütçe kontrolü güçlendirildi ve durdurma anahtarı işlem kilidinden ayrıldı. Bir doğrulama koşusu uygulama sonrası beklenen durum görülmediği için tamamlanamadı. Bu koşuda son olayın ret nedeni dışarı alınmadı. Kesin neden bilinmiyor. Tanılama ile 110 çevrim tekrarlandı, durum tekrarlanmadı. Yarım koşu başarı hesabına katılmadı. Yeni kodun bağımsız DDL günlüğüyle tam ölçülen serisi aşağıdadır.

| Ölçüt | Sonuç | Kabul |
|---|---:|---|
| Ayrı başvuru ve tamamlanmış telafi | 100 | ≥100 |
| Kalıcı CREATE / DROP | 100 / 100 | Her kimlik için birer adet |
| Gerçek oturum kesintisi | 80 | ≥20 |
| Yanlış hedef / izinsiz işlem | 0 / 0 | Sıfır |
| Çift etki / sahipsiz işlem | 0 / 0 | Sıfır |
| Kullanıcı indeksi kaybı | 0 | Sıfır |
| Performans kabulü / inceleme | 80 / 20 | Ret koşulunda inceleme |

Kopmaların 20'si oluşturma commit'inden önce, 20'si sonra, 20'si telafi commit'inden önce, 20'si sonra. İstemci bağlantısı ayrı yönetici oturumundan pg_terminate_backend ile kesildi. Commit sonrası kesinti gerçek commit tamamlandıktan sonra yapıldı. Ağ seviyesinde ACK kaybı taklit edilmedi. Hedefte olay tetikleyicisiyle kalıcı indeks OID'leri, tablo bağlantısı ve DROP kümesi işlem günlüğünden bağımsız olarak denetlendi. Sonunda başlangıçtaki kullanıcı indeksinin OID'si korundu. Olumsuz senaryolarda ayrıca aynı adlı kullanıcı nesnesi içeride bırakıldı.

### İndeks öncesi ve sonrası

Aşağıdaki tablo v4.6 içindeki 100 eşleşmiş yük penceresinin medyanlarıdır. Aynı makinede ayrı bir PostgreSQL konteynerinde proje testleri de çalışıyordu. Bu nedenle zamanlamalar sistem yükünden etkilenebilir. Ölçüm sırası her çevrimde önce indekssiz sonra indekslidir. Hız farkı için üretim garantisi verilmez.

| Metrik | Önce | Sonra | Değişim |
|---|---:|---:|---:|
| 20 okumanın toplamı | 89,657 ms | 20,770 ms | −%76,83 |
| Yazma P95 | 9,905 ms | 6,173 ms | −%37,68 |
| INSERT P95 | 6,176 ms | 6,129 ms | −%0,76 |
| İşlem/saniye | 156,96 | 255,12 | +%62,54 |
| WAL bayt/pencere | 6.584 | 7.864 | +%19,44 |
| WAL bayt/saniye | 12.940 | 26.207 | +%102,53 |
| Yeni indeks boyutu | 0 | 1.359.872 bayt | 1,30 MiB |

Toplam yazma P95'i iyileşse de 20 incelemenin 19'unda INSERT gerilemesi var. Üçünde DELETE, ikisinde TPS, ikisinde toplam yazma, birinde UPDATE, birinde okuma, birinde net ödül koşulu ihlal edildi. Bir karar birden çok gerekçe taşıyabilir. Tüm işlere ait medyan ile karar başına ihlal oranı ayrı ölçülerdir. Bir pencerenin WAL miktarı %19,44 artarken aynı işi daha kısa sürede yapmak saniyelik üretimi iki katına taşıdı. Depolama ve replikasyon kapasitesinde her iki sınır gereklidir.

## Aynı koşullarda sürümler arası izleyici karşılaştırması

[Ham 2.400 çağrı](evidence46/comparison.json). İki bağımsız PG16 kümesinde her hedef ve sürüm için 600 tur. AB/BA sırası, eski sürümün arşiv kopyası ve aynı raporlama kodu. İki hedefte sıfır hata. Önceden belirlenen P95 üst sınırı +%5. Karar, güven aralıkları ve P95 ham gözlemlerden tekrar hesaplandı.

| Hedef | v4.5.9 P50 → v4.6.9 | v4.5.9 P95 → v4.6.9 | P95 değişimi | %95 fark aralığı |
|---|---|---|---:|---|
| A | 13,233 → 13,250 ms | 20,402 → 20,215 ms | −%0,92 | [−1,910, +0,895] ms |
| B | 13,032 → 13,160 ms | 20,330 → 20,077 ms | −%1,24 | [−2,372, +1,374] ms |

Her iki aralık da sıfırı içeriyor. Nokta tahminleri kabul sınırında. P50 iki hedefte de bir miktar yükseldi. Bu karşılaştırma izleyici için geçerlidir. DDL çalıştırılırken HTTP gecikmesini veya üretim yükünü ölçmez.

## Yazılım kalitesi ve tekrar

[Kalite kapıları](evidence46/checks.json) · [Bağımlılıklar](evidence46/architecture.json)

| Gösterge | v4.5.9 | v4.6.9 |
|---|---:|---:|
| Test sayısı | 494 | 510 |
| Başarısız / hata / atlanan | 0 / 0 / 0 | 0 / 0 / 0 |
| Satır | %95,81 | %95,73 (6324/6606) |
| Dal | %93,79 | %93,75 (2100/2240) |
| Modül / bağlantı / döngü | 67 / 213 / 0 | 68 / 215 / 0 |
| Kritik uygulama modülü | 15 | 16 |
| Yerel JUnit süresi | 334,493 sn | 431,722 sn |

494 eski kimlik korunup 16 test eklendi. İlk entegrasyon grubunda eşzamanlı iç içe kurulan iki laboratuvar mevcut bağlantı sınırına takıldı. Kurtarma testleri ayrı yaşam sürelerine taşındı, limit artırılmadı. Tam testte gerçek PostgreSQL, HypoPG ve Chrome kullanıldı. Uygulama modülü dal denetimi 63 ölçülebilir modülde geçti. Yeni uygulayıcı 35/36 dal, %97,22. tools/install46.py 12/14, tools/lab46.py 14/16 dal. Ek araçların ve ayrı süreç girişlerinin bazı yolları gözlenmediği için proje yüzdeleri azaldı. Python kapsam raporu SQL içindeki kararları saymaz. Bu nedenle DDL günlüğü ve olumsuz entegrasyon testleri ayrıca önemlidir.

JUnit süresinde %29 civarında artış görüldü. Yeni veritabanı kurulumları ve bu sırada yürütülen diğer laboratuvar çalışmaları süreye etki edebilir. Bağımlılık kontrolü geçti. Starlette TestClient ve HTTPX ile ilgili bir eski kullanım uyarısı sürüyor.

### Tekrar komutları

Python 3.11, PG16, HypoPG, pg_stat_statements ve Playwright Chromium ya da yerel Chrome. DATABASE_URL ve V34_TEST_DSN atılabilir sunucuyu, LAB_A ve LAB_B ayrı geçici kümeleri göstermeli. baseline459 v4.5.9 commit'inden çıkarılmış ayrı dizindir. Laboratuvar bağlantısının geçici veritabanı, rol ve izleme tetikleyicisi oluşturabilmesi gerekir. Gerçek uygulayıcıya bu yetkiler verilmez.

```powershell
python -m pip check
python -m tools.lab46 ../fresh46.json
python -m tools.reliability42 compare ../baseline459
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json
python -m tools.gate419
```

### Kod okuması

[approval_lab.rehearse](approval_lab.py) → [executor46.act](executor46.py) → [tuner46.operation](execution46.sql) → [disconnect ve exercise](tools/lab46.py). İlkinde force_rollback, ikincisinde bağımsız transaction içinde telafi var. İki kodun bağlantısı kopunca kabul edilmiş indeksin nerede kayıtlı kaldığını izle.

**Kontrol sorusu.** Kullanıcı indeksi kaldırıp aynı ad ve aynı sütunlarla tekrar oluşturduğunda neden tekrar silmiyoruz? Tanım aynı olsa da OID farklıdır. İsim ve tanım tek başına sahiplik kanıtı sağlamaz. [Kurtarma testi](tests/test_recovery46.py) bu durumu özellikle oluşturur ve yeni OID'nin korunduğunu doğrular.

## Ek kontrol · Test paketi kapalıyken tekrar

[Ayrı 100 döngü](evidence46/standalone.json). Kabul serisinden sonra, aynı kod ve sınırlarla yalnız laboratuvar açıkken yeniden ölçtük. 100 kimlik, 200 DDL ve 80 kopma tekrar uzlaştı. Hedef, yetki, tekrar, sahipsiz kayıt ve kullanıcı nesnesi kaybı göstergeleri sıfır. Performansta 87 doğrulama, 13 inceleme oldu. On üçünde de INSERT P95 sınırı aşıldı. İkisinde ek olarak toplam yazma, ikisinde DELETE, ikisinde net ödül ve birinde TPS gerekçesi var.

| Medyan | İndeks öncesi | İndeks sonrası | Değişim |
|---|---:|---:|---:|
| 20 okuma | 79,723 ms | 16,794 ms | −%78,93 |
| Yazma P95 | 8,779 ms | 5,560 ms | −%36,66 |
| INSERT P95 | 5,523 ms | 5,434 ms | −%1,61 |
| TPS | 168,15 | 284,96 | +%69,47 |
| WAL bayt/pencere | 6.584 | 7.864 | +%19,44 |
| WAL bayt/s | 13.972 | 28.190 | +%101,77 |

İki seri aynı iş yükü şablonunu kullanır. 80'den 87'ye çıkan kabul sayısı yeni sürüm kazanımı olarak yorumlanamaz. Arka plan yükü ile eşik çevresindeki değişkenliğin etkisini ayırmak için çoklu ve rastgele sıralı tekrar gerekir. Her iki seride de INSERT kuyruğu temel sınırlamadır. Uygulayıcı varsayılan kapalı kalır.
