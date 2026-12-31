# v4.7.9 · İzleme ve kurtarma

[Temel kurulum ve roller](OPERATOR-v4.6.md) · [Ön kayıt](PROTOCOL-v4.7.md) · [Sürüm değerlendirmesi](RELEASE-v4.7.md)

## Bağlantı bütçesi

Bir fiziksel PostgreSQL kümesi için en kötü durum, tüm süreçlerin aynı kümeye dönebildiği durumdur. [budget](resilience47.py) aşağıdaki hesabı yapar. Sunucuya ait diğer uygulamaları sabit paya ekle. Bekçilik servisini de say.

```python
from resilience47 import budget
print(budget(capacity=20, pool=3, workers=2, replicas=2, cli=1, admin=2, metadata=2, reserved=3))
```

Bu örnekte toplam 20, boş pay 0, süreç başına üst sınır 3. Havuzu 4 yapmak 24 bağlantı gerektirir. Bu hesap dağıtım öncesi kontroldür. Sunucunun ayarlarını veya diğer süreçlerin havuzunu değiştirmez.

- TUNER_POOL_SIZE süreç genelidir. Birden çok hedef ve en az iki yuva varsa tek uç noktaya en çok min(7, havuz−1) işlem verilir. Aynı hizmet, adres, port ve veritabanını farklı kullanıcıyla açan profiller aynı kotayı kullanır. Farklı DNS adları otomatik birleştirilmez. Tek yuvada yalıtım garantisi yoktur. Birden çok yavaş hedef birlikte havuzu tüketebilir.
- Yetkili GET /profiles/{name}/health süreç içindeki etkin işlemleri, boş bağlantıları, tepeyi, reddi, hatayı, zaman aşımını ve son başarılı işlemin yaşını gösterir. İşlem SQL dışında ayrıştırma ve metadata zamanını da içerir. Yerel kuyruk yoktur. HTTP girişindeki sekiz istek sınırına çarpan istekler profil koduna ulaşmaz. Süreçler ayrı örneklenmelidir.
- Aynı profilin periyodik kaydını aynı uzun ömürlü havuzdan çalıştır. Başarısız kayıt, havuz değişimi veya iki kayıt arasında 900 saniyenin aşılması observation_gap oluşturur. Bu aralıktan öğrenme kanıtı çıkarılmaz. Sağlıklı ikinci kayıt karşılaştırmayı yeniden mümkün kılar. Bir defalık CLI çağrıları ortak akış işareti kullanır. 900 saniyeden kısa sürede kaçırılmış bir CLI çağrısını ayrı zamanlayıcı takibi olmadan bilemeyiz. Birden çok yazıcıyla sırayla yakalama gereksiz boşluklar üretebilir.

## Yetkisiz durum değiştirmeyi engelleme

İzleme API’si ve denetçi birbirinden bağımsız süreçlerdir. Aşağıdaki kurulum sadece yetkili DBA tarafından, çevrimdışı geçişte uygulanır. Üretim anahtarını açma. Bu sürümün kanıtları atılabilir PG16 laboratuvarından gelir.

1. Mevcut v4.6 hedefinde bekleyen teslimleri durdur, bağımsız yedek al ve açık işleri kayda geçir. Yeni kurulumda önce [install46](tools/install46.py) adımlarını uygula. Yalnız bu adımda kalınırsa sürekli denetim kurulmuş olmaz.
2. Ek üyelik, sahiplik veya yazma yetkisi bulunmayan özel LOGIN rolünü hazırla. DBA ortamında TUNER46_DBA_DSN tanımlıyken bir kez `python -m tools.install47 observer_role` çalıştır. [Geçiş](tools/install47.py) denetçi rolünü kontrol eder, eski izin neslini düşürür, mevcut olayları ayrı günlük tablosuna aktarır ve uygulamayı kapatır. Tekrar çalıştırma kurulu şemayı değiştirmeden hata verir.
3. DBA anahtarı ile denetçi sürecini ayır. İzin dosyasındaki target_id değerini bağımsız olarak doğrula. Hedefin 64 haneli küçük harfli özetini TUNER47_WATCH JSON nesnesinde anahtar, bağlantıyı tutan ortam değişkeninin adını değer olarak ver. Örnek değer `TUNER47_DSN_SALES`. TUNER47_AUDIT korumalı başka bir depodaki SQLite dosyası olmalı. Bağlantı sırlarını komut satırına, Git'e ve bildirimlere koyma.
4. Tek denetçi sürecini `python -m tools.watch47` ile çalıştır. Başlangıçta eski bekleyen onaylar düşer. `--once` da başlangıç sayılır ve her çağrıda önceki onayları geçersizleştirir. Düzenli cron çağrısı yerine uzun ömürlü servis kullan. Standart çıktıyı alarm sistemine bağla. İlk gap sonrasında sağlıklı bir tarama, doğru hedef ve günlük eşitliği görülmeden operatör işlemi açma.
5. [sweep](watchdog47.sql) aynı hedefteki uygulama kilidini alır. Her turdan sonra 5 saniye beklenir. Aynı anda en çok sekiz bağlantı açılır. Bağlantı süresi 3 saniye, SQL süresi 4 saniye ve kilit süresi 500 ms ile sınırlıdır. Çok sayıda yavaş hedef varsa grupları bağımsız süreçlere böl. 30 saniyelik yaşam işareti kesilince yeni uygulama engellenir. Kesinti ile algılama arasında en fazla bu izin penceresi kadar risk vardır. PostgreSQL başlangıç damgası ayrıca her uygulamada kontrol edilir.
6. İzlenmeyen applied işi 60 saniye sonunda review olur. Kesinti sonrasında açık telafi manual durumuna alınır. Denetçi onay, oluşturma, düşürme veya otomatik geri alma yapamaz. Ayrıcalık kaybı, yanlış hedef veya eski başlangıç damgası güvenli duruş gerektirir. Yetkiyi geri vermek sistemi kendiliğinden açmaz.

## Alarm ve müdahale

| Alarm | Operatör kararı |
|---|---|
| gap | Son başarılı taramadan itibaren açık işleri incele. Yeni onay için güncel kanıt üret |
| observer_unavailable | Bağlantı ve rolü kontrol et. Hedefe ulaşılamadığı sürede açık işlerin sonucunu bilinmiyor kabul et |
| audit_unavailable | Kopyayı koru, çelişen sıra ve olayları incele. Durdurma çağrısı da ulaşamazsa yaşam işaretinin süresi dolar |
| wrong_target veya quarantine | Profili, TLS kimliğini, sistem kimliğini, veritabanı OID'sini, soyu, başlangıç zamanını ve rolleri yeniden doğrula |
| stopped veya review | Günlüğü ve fiziksel indeksi karşılaştır. Bakım izni, güncel kanıt ve ayrı operatör kararı olmadan yürütme yapma |

Hedef yeniden başlarsa boot_at eski kalır. Başlangıç damgasını otomatik güncellemek fiziksel kopyayı da etkinleştirebilir. Yetkili yönetici önce diğer yazıcıları kapatmalı, tek bir hedefi doğrulamalı, durdurulmuş durumda nesli artırıp yeni başlangıç damgasını tanımlamalı ve açık işleri elle uzlaştırmalıdır. Fiziksel kopyada yeni soy, yeni izin ve yeni kimlik gereklidir. Bu mekanizma iki ayrı sunucuyu bilerek aynı kimlikle yetkilendiren yöneticiye karşı dağıtık lider seçimi sağlamaz.

SQLite günlük kopyasında yalnız hedef özeti, sıra, iş özeti, durum ve UTC mikrosaniye bulunur. Her turda önceki kaydın değişmemiş olduğu kontrol edilir. Olay sayısıyla tarama maliyeti büyür. Kesintide hedef günlüğünden eksikler tamamlanır. PostgreSQL ve harici kopya iki ayrı commit yapar. Hedef son taramadan sonra kalıcı olarak kaybedilirse henüz kopyalanmamış olaylar için ayrı WAL arşivi gerekir. Günlük operatör kimliğini içermez. Yetkili inceleme için özgün hedef günlüğünü sakla.

## PostgreSQL geçmişi ve SQLite politika yedeği

Bu komutlar tek bir geçmiş ve ona özel bir politika içindir. Ödül olaylarının tamamı mevcut olmalıdır. Önce uygulama yazıcılarını durdur. Sağlam ve güvenilir yerel dizin kullan, izinleri işletim sisteminde sınırla. Yedek geçmişteki sorgu ve indeks metinlerini içerebilir. Depoya ekleme. SHA-256 kazara bozulmayı saptar. Kaynağın yetkili olduğunu doğrulamak ayrıca gerekir.

```powershell
python -m tools.recover47 backup ../private-backup ../private-policy.db
python -m tools.recover47 restore ../private-backup ../private-staging
```

İlk komutta TUNER47_HISTORY_DSN kaynak, ikincide ayrı ve boş hazırlık veritabanı olmalı. [backup](policy_backup.py) geçmişe SHARE NOWAIT kilidi aldıktan sonra SQLite yazıcısını BEGIN IMMEDIATE ile tutar. [restore](policy_backup.py) dosyaları, olay kimliklerini, SQLite bütünlüğünü ve teslim durumlarını denetler. Bekleyen işleri 100'lük gruplarla yeniden oynatır. ready.json oluşmadan geçiş yapma. Hata halinde yarım dizini ve hazırlık veritabanını karantinaya al. Yeni boş hedefte tekrarla. Kaynak korunur. Bu araç tüm kümenin, şema izinlerinin veya tuner46 onay günlüğünün yedeğini almaz.
