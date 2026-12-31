# v4.8.19 · Operatör kılavuzu

[Önceki roller ve yedekleme](OPERATOR-v4.7.md) · [Sürüm raporu](RELEASE-v4.8.md) · [Kabul ölçütleri](PROTOCOL-v4.8.md)

## Sınır ve sıralama

İzleme API'si, eski demo uygulaması, operatör paneli, denetçi ve uygulayıcı ayrı süreçlerdir. Bu sürüm geçici PG16 hedeflerinde doğrulandı. Gerçek hedefte yeni uygulamaya izin verilmedi.

1. DBA, ayrı yedek ve kapalı işlem penceresi hazırlasın. Eski uygulayıcı ve gözlemci süreçlerini durdursun. [v4.6 rollerini](OPERATOR-v4.6.md) ve [v4.7 denetçisini](OPERATOR-v4.7.md) doğrulasın.
2. Yalnız DBA oturumunda TUNER46_DBA_DSN ile `python -m tools.install48` çalıştır. [Geçiş](tools/install48.py) tek transaction içinde izin neslini değiştirir, çalışmayı durdurur, DDL ölçümlerini ve sınırlı konsol işlevini ekler. Her çalıştırma önceki izinleri düşürür. Şema değişikliği eskiden gerçekleşmiş işlere tahmin veya WAL değeri uydurmaz.
3. Yeni [denetçiyi](tools/watch47.py) kendi kimliği ve özel TUNER47_AUDIT dosyasıyla başlat. Yalnız bu süreç kopyayı günceller. Denetçiyi eski sürümde bırakmak yeni rejected durumunun ve kopya yaşının okunmasını engeller.
4. Profil, soy, TLS kimliği, denetçi işareti, olay sırası ve eski işlerin sonucunu incele. Eski bekleyen onaylar yeniden kullanılamaz. Canlı uygulama varsayılan kapalı kalsın. Operatörün panel üzerinden kilidi açma yetkisi yoktur.
5. Paneli ayrı bir işletim hesabında çalıştır. DBA, worker ve witness anahtarlarını bu sürece verme. Panelin kimlik bilgileri salt okunur izleyici, salt okunur metadata, salt okunur olay kopyası ve hedefin özel reviewer bağlantısıdır. Bir yetki alanı için tek ayrı süreç kullan. Uygulama veritabanında yapılan işlem reviewer oturumuna kaydedilir. Tek tek insanların kimliği için kurum içi erişim katmanı ve ayrı denetim kaydı gerekir.

## v4.8.9'dan geçiş ve ölçüm sürekliliği

Kurulumdan **önce** tüm eski toplayıcıları durdur. DBA yalnız ölçüm işaretlemek için üyeliği ve ek yetkisi bulunmayan bir LOGIN rolü oluştursun. İkinci adımda DBA oturumuna `TUNER48_MARKER_ROLE` olarak bu rolün adını ver. İsim verilmezse kurulum ölçüm iznini sıfırlar ve onaylar kapalı kalır. Önceki rol değişiyorsa eski hesabın oturumlarını, yetkilerini ve sırlarını ayrıca kaldır. Sunucudaki yetki listesi kontrolü tek başına tüm olası dolaylı hakları doğrulamaz.

Yalnız ilgili profilin **tek** toplayıcı sürecine aynı hedefe giden `TUNER48_MARKER_SALES` bağlantısını tanımla. İzleme bağlantısı salt okunur kalır. Panel ve tarayıcı bu sırrı almamalı. İşaretsiz veya eski toplayıcıyı bu profilde kullanma. Toplayıcıyı yeniden başlattığında yeni ölçüm zinciri oluşur. Ölçüm başlangıcı hedefte eski onayları düşürür. Onay ile uygulama arasına başarılı bir ölçüm girse bile yeni bir iş ve onay gerekir. İşaretleyici her aşamada kısa ömürlü ek bir bağlantı kullanır. Kapasiteye dahil et.

1. Toplayıcı en az iki ardışık başarılı ölçüm tamamlasın. İlk açılışta kısmi istatistikler varsa daha fazla örnek gerekebilir. İki kayıt tek başına yeterli değildir. Dönem tam olmalı ve paneldeki son UUID hedefte doğrulanmalıdır.
2. Geçmiş kaydı başarısız olursa önce toplayıcının ve iki veri deposunun bağlantısını düzelt. Eski onayı yeniden oynatma. Güncel paneli yenile ve tam dönem bekle. Doğrudan eski CLI onayı bu hedeflerde kullanılamaz.
3. İlk işaretin hedefe ulaşamadığı kesintide hedef bu girişimi hemen bilemez. Toplayıcı alarmlarında kararları durdur. Gerekirse bağımsız reviewer ile acil durdurma uygula. 900 saniyelik ölçüm ve 30 saniyelik denetçi tazeliği sınırları farklıdır. Denetçinin canlı olması ölçümün başarılı olduğunu göstermez.
4. Geri dönüşte uygulayıcıları durdur, bekleyen işleri ve fiziksel durumu uzlaştır. Eski süreçleri yeni şemaya bağlama. Geri yüklemeyi kapalı, ayrı bir ortamda doğrula. Otomatik ters geçiş v4.9 kabulü kapsamındadır.

## Bağlantı ve yetki sözleşmesi

Aşağıdaki PowerShell örneği yalnız isim eşleştirmelerini gösterir. Açıktan parola veya erişim anahtarı içermez. Özet yerine DBA tarafından doğrulanmış 64 haneli target_id kullan. Örnek tüm profilleri aynı anda belirtmelidir.

```powershell
$env:TUNER_PROFILES='{"sales":"TUNER_TARGET_SALES"}'
$env:TUNER48_BINDINGS='{"sales":["<target_id>","TUNER48_REVIEW_SALES"]}'
$env:TUNER48_ACCESS='{"TUNER48_KEY_TEAM":{"sales":"viewer"},"TUNER48_KEY_DBA":{"sales":"reviewer"}}'
$env:TUNER_POOL_SIZE='3'
python -m uvicorn operator_api:app --host 127.0.0.1 --port 8048
```

- TUNER_TARGET_SALES izleyici bağlantısı olmalı. pg_control_system okuma hakkı kimlik doğrulaması için gerekir. TUNER_LINEAGE_SALES, kaynak ve izin belgesiyle aynı soy UUID'sini taşımalı. TUNER_METADATA_DSN izinli geçmiş veritabanını gösterir.
- TUNER48_REVIEW_SALES yalnız o hedefteki reviewer için. TUNER47_AUDIT denetçinin SQLite dosyasının okunabilir yoludur. Yeni panel kendi havuzunu açar. Görünen havuz metrikleri bu sürece aittir. Metadata ve reviewer bağlantıları kapasite hesabına ayrıca eklenir. En fazla sekiz HTTP isteği eşzamanlı kabul edilir.
- TUNER48_KEY_TEAM ve TUNER48_KEY_DBA farklı, rastgele, en az 32 ve en fazla 512 boşluksuz yazdırılabilir ASCII karakter olmalı. Bu değerleri ayrı sır yönetiminde sakla. Yetki dosyası veya anahtar değişince paneli yeniden başlat. Yetki belirtilmeyen profil kullanıcıya görünmez. Uygulama anahtar tek başına rol erişimi verdiğinden yalnız güvenilir yerel ortam veya kurumun yetkili TLS girişinden kullanılmalı.
- Tarayıcıdan [yerel paneli](http://127.0.0.1:8048/) aç. Örnek raporla başlar. Canlı hedefe geçince yalnız operatör erişim anahtarını gir. Anahtar bellekte kalır. Çıkış ve örnek rapora dönüş alanları temizler. Tarayıcıya veritabanı bağlantısı girilmez.

## Günlük kullanım

Ekran her yenilemede yetkili profilin son işini getirir. Son 100 iş ve son 100 hedef olayı listelenir. Durumun değişebileceğini unutma. Tam iş kimliğini biliyorsan GET veya CLI ile geçmiş bir kaydı seçebilirsin.

- **Onayla** uygun pending işi approved yapar. İki tam ölçüm, en çok 900 saniyelik son kayıt, LIMIT nedeniyle dışarıda kalan kayıt olmaması, erişilebilir istatistik, son sekiz aday içinde aynı fiziksel tasarım ve ilgili sorgu ailelerinin bulunması gerekir. Workload coverage tek başına yetki sağlamaz. İlk sekiz aday dışında kalan kayıtlar elle incelenmelidir.
- **Reddet** bekleyen işi rejected, **Onayı iptal et** onaylı işi cancelled yapar. Kararların etkisi PostgreSQL'de okunur. Onay otomatik indeks oluşturmaz.
- **Telafi iste** fiziksel kimliği eşleşen uygulanmış işte undo_requested oluşturur. Ayrı uygulayıcı tekrar fiziksel doğrulama yapmadan silme gerçekleşmez.
- **Acil durdur** yeni uygulamaları durdurur ve nesli artırır. Devam eden transaction'ı zorla sonlandırmaz. Panel erişilemezse ayrı reviewer CLI'dan `python executor46.py stop` komutunu özel TUNER46_DSN ile kullan.
- **İnceleme** kaydı görünüyorsa eşik, fiziksel nesne ve hedefteki işi kontrol et. Eski veya çelişen olay kopyasında onay ve telafi kapalıdır. Kopyadaki saat, son başarılı kopyalama işlemine aittir. Ekran otomatik yetki yenilemez. Karardan önce Yenile'yi kullan.
- **Bağlantı kaybı** sırasında açık rapor aynı sekmede salt okunur kalır. Yanıt kaybı halinde işlemi otomatik tekrarlama. Yenile ile PostgreSQL durumunu ve olay geçmişini doğrula. Tarayıcı kapandıktan sonra çevrimdışı yeniden başlatma veya karar kuyruğu yoktur.

## API ve karşılaştırma

Tüm veri istekleri Authorization Bearer başlığı ister. Sunucu tarafındaki anahtarları tarayıcıya taşıma. Arayüzdeki JSON indir, son oluşturulan görünümün aynısını kaydeder. İndirilen dosyalar şema, tablo, iş ve hedef bilgileri içerir. Korumalı dizinde sakla.

| Yöntem ve yol | Etki |
|---|---|
| GET /api/profiles | Yetkili profil ve rol listesi |
| GET /api/profiles/{profil}?job={iş} | [Ortak görünüm](review48.py). İş verilmezse son kayıt |
| POST /api/profiles/{profil} | [Command](desk48.py) içinde action, target, job, prior, generation, seq ve run. Sadece approve, reject, cancel, undo, stop |
| python -m tools.report48 sales --job İŞ_KİMLİĞİ | Aynı veri görünümü. TUNER48_TOKEN bu operatörün API anahtarıdır. CLI salt okunur |

401 kimlik, 403 yetki, 409 değişmiş kayıt veya hedef, 422 geçersiz istek ve 503 geçici erişim hatasıdır. Yeni ölçüm veya tarama, rapordaki zamanı ve kopya durumunu değiştirebilir. Karşılaştırmada aynı iş, ölçüm, yetki ve olay sırasını kullan. P95 ve kilit alma süreleri ms, alan ve WAL bayt, WAL hızı B/s, işlem hızı TPS olarak tutulur. Ölçülemeyen değer null gelir. DDL WAL küme genelindeki LSN farkıdır. Plan maliyeti yüzdesi süre yüzdesiyle toplanmaz.

## Geri dönüş

Yazma yolunu durdurup paneli kapat. Açık işleri hedef günlüğüyle uzlaştır. Salt okunur izlemeyi bağımsız tut. Yeni rejected durumunu eski gözlemcinin anlayamayacağı için eski uygulayıcı ve denetçiyi doğrudan başlatma. Ayrı, karantinadaki hazırlık ortamında eşlenmiş yedekleri ve hedefin kendi olay geçmişini geri yükle. Arada oluşan kararları tek tek değerlendir. Yeniden yetkilendirme ayrı yönetici kararıdır. Tam sürüm düşürme provası v4.9 işidir.
