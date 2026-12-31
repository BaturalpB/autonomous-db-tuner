# Autonomous DB Tuner · v4.2.9'dan v5.0'a geliştirme planı

Başlangıç [v4.2.9](https://github.com/BaturalpB/autonomous-db-tuner/tree/v4.2.9) · [yerel sürüm raporu](RELEASE-v4.2.md) · [ölçüm dosyaları](evidence42/)

Bu belge bir öneridir. Aşağıdaki yeni eşikler pilot verileri görülmeden önce belirlenecek mühendislik hedefleridir. Üretim SLA'sı veya tamamlanmış geliştirme sayılmaz. Sürüm numaraları iş paketlerini gruplar. Birleştirilebilen işleri sırf numarayı doldurmak için ayrı yayınlamayacağız.

## 1. Ürünün bitiş tanımı

PostgreSQL 16 kullanan bir ekip hedefini salt okunur rolle tanımlayabilmeli, bir zaman aralığındaki pahalı sorguları görebilmeli, aday indeksin hangi kanıtla önerildiğini inceleyebilmeli ve aynı iş yükünde çözümü sınayabilmeli. Yetkili operatör isterse izinli bir indeksi ayrı uygulama kanalı üzerinden onaylayabilmeli. Sistem sonucu izlemeli, beklenmeyen durumda yeni işlemleri durdurmalı ve doğrulanmış geri dönüş yolunu göstermeli.

| Çalışma biçimi | v5.0 kararı |
|---|---|
| İzleme ve sıralama | Varsayılan salt okunur. Dönemsel sayaçlar ve kapsam görünür |
| Gölge değerlendirmesi | Aday, dayanak, ret gerekçesi, karşılaştırma ve beklenen etki. Hedefe yazma yok |
| Onaylı uygulama | Ayrı yetki, varsayılan kapalı. Yalnız açıkça onaylanan, izin listesindeki sıradan B-tree indeksleri |
| Gözetimsiz işlem | Sadece atılabilir laboratuvar ve ayrı yetkilendirilmiş pilot. Genel üretim varsayılanı kapalı |
| Deneysel yöntemler | ML sıralaması ve Bandit ancak kendi kabul ölçütlerini geçerse öneri kanalına alınır. Otomatik yetki kazanmaz |

Üretimde mevcut indeksleri otomatik silme, kalıcı sunucu ayarı değiştirme, kullanıcı sorgusunu otomatik yeniden yazma, başka veritabanı motorları ve PostgreSQL sürümleri bu kapsamın dışında. Mevcut demo ve çevrimdışı analizler korunur.

## 2. Başlangıç çizgisi ve açık kararlar

| v4.2.9 kanıtı | Risk | Sonraki karar |
|---|---|---|
| 357/357 test, satır %95,55, dal %91,56, 60 modül, döngü yok | Kapsam tek başına operasyonel güvenilirliği göstermez | Hata enjeksiyonu, yükseltme ve kurtarma testlerini sürüm şartı yap |
| İki kümede 2.400 izleme çağrısı, hata yok. Sales ve Logistics P95 değişimi −%2,45 ve −%1,80 | İki belirsizlik aralığı da sıfır içeriyor. HTTP ve shadow bu ölçümde yok | Aynı karşılaştırmayı koru, uçtan uca ayrı ölç |
| 64.000 işlemde yazma P95 düşerken WAL %55,63 ve %53,74 arttı | Fazla disk ve replikasyon yükü | Mutlak kapasite sınırı ve sınır altında kademeli maliyet |
| Tek int4 anahtarda boyut hatası %134,58 → %2,31 | Farklı indeks türleri ve veri dağılımları | Sınıfa göre kalibrasyon ve fiziksel doğrulama |
| Dış R² 0,767. İlk 20 süre payı ML %64,68 ve plan %64,97 | Süre tahmini ve doğru sıralama farklı başarı ölçüleri | Ölçülmüş süreyi varsayılan tut, modelin katkısını ayrı sınala |
| İlk deneyde UCB1 −0,253 ve epsilon-greedy −0,166. Ayrı deneyde seçici kural +0,163 | Farklı deneylerin ödülleri doğrudan karşılaştırılamaz | Tüm politikaları aynı ayrılmış kararlar üzerinde çalıştır |
| 300 saniye, 34.428 rapor, 9 boş bağlantı kesintisi | Aktif bağlantı kaybı, tam yeniden başlama ve uzun dönem bellek bilinmiyor | 1, 8 ve 24 saatlik kademeli dayanıklılık |

## 3. Sıra, efor ve bağımlılıklar

Tek ana geliştirme hattı, hazır laboratuvar ve kesintisiz erişim varsayımıyla aşağıdaki tahminler net mühendislik günüdür. Dış pilot erişimi, manuel onay bekleme, deney tekrarı ve büyük hata düzeltmeleri süreyi uzatabilir. Her sürüm sonundaki incelemede kalan süreyi yeniden tahmin et.

| Sürüm | Ana teslim | Efor payı | İş günü | Ön koşul |
|---|---|---:|---:|---|
| 4.3 | Karar güvenilirliği ve onay prototipi | 23 | 8–12 | 4.2.9 |
| 4.4 | SQL doğruluğu, örneklem ve indeks bütçesi | 14 | 5–8 | 4.3.0 ve ölçüm sözleşmesi |
| 4.5 | Bağımsız genelleme ve politika seçimi | 14 | 6–9 | 4.3 ve 4.4 adayları |
| 4.6 | Onaylı uygulama ve geri dönüş | 14 | 6–10 | 4.3 prototipi, 4.4 ve 4.5 |
| 4.7 | Operasyonel güvenilirlik ve ölçek | 12 | 5–8 | 4.6 |
| 4.8 | Operatör paneli, CLI ve API uyumu | 10 | 4–6 | 4.6 sözleşmesi, 4.7 ölçümleri |
| 4.9 | Sürüm adayı ve pilot | 8 | 4–7 | 4.7 ve 4.8 |
| 5.0 | Nihai kabul ve teslim | 5 | 2–4 | 4.9 kabulü |
| Toplam | | 100 | 40–64 | |

Bu yüzdeler yalnız kalan işin dağılımıdır. Genel proje tamamlanma yüzdesi değildir. Bir aşamanın puanı ancak çıkış kanıtı kabul edilince yazılır. Veri kaybı, yetki ihlali veya geri dönüş hatası varsa puandan bağımsız olarak yayın durur.

## 4. v4.3 · Karar güvenilirliği

Önceki v4.3 planındaki on paketin sırası korunuyor. Ağırlıklar bu sürümün kendi içinde 100 puandır.

| Paket | Pay | Yapılacak iş ve çıkış kanıtı |
|---|---:|---|
| 4.3.0 | 8 | Tarihsel 16 hedefi kaynak, test, deney, risk ve durum sütunlarıyla eşleştir. [Mimari grafiği](tools/import_graph.py), politika depoları ve veri akışını denetle. Kaynağı bulunmayan maddeleri açık işaretle |
| 4.3.1 | 12 | [mixed_bench.py](mixed_bench.py) ve [shadow.py](shadow.py) için WAL bayt/yazma, bayt/saniye, yazma P95, depolama ve TPS bütçelerini tek ölçüm sözleşmesinde topla. Sınır altı, eşitlik, aşım, eksik ve sıfır payda testleri |
| 4.3.2 | 15 | [bandit_agent.py](bandit_agent.py) bağlamına önceki pencereden yazma oranı, seçicilik, tablo boyutu ve kapasite ekle. Bağlam sürümünü sakla. Eski gözlemleri yeni bağlamla karıştırma. En az bir özelliği çıkararak katkısını ölç |
| 4.3.3 | 12 | [planner_eval.py](planner_eval.py) üzerinden lookup, join, group, rank ve anti ailelerini ayrı incele. Az varyansta MAE ve P95 mutlak hata, yüksek varyansta ek olarak R² kullan. Bilinmeyen aile için plan maliyetine dön |
| 4.3.4 | 10 | Okuma ağırlıklı, dengeli, yazma ağırlıklı ve ani yük değişimi senaryoları. Her senaryoda aynı başlangıç verisi, en az dört çift tur, sıra değişimi, bağımsız zaman pencereleri |
| 4.3.5 | 12 | Gölge kaydına hedef ve şema kimliği, zaman aralığı, aday kimliği, model/politika sürümü, beklenen fayda ve belirsizlik ekle. Güvenilir kopyada aynı adayı ölç, sonuçları kimlikle eşleştir. Ham SQL'i metadata deposuna ekleme |
| 4.3.6 | 12 | Yalıtılmış laboratuvarda öneri → onay → uygulama → doğrulama → geri alma prototipi. Çift istek, süresi dolmuş onay, yanlış hedef ve yarım kalmış işlem testleri |
| 4.3.7 | 7 | Profil sınırları, günlük maskeleme, rol ayrımı, kanıt saklama süresi. Test kayıtlarında ham SQL, token, DSN ve parola sızıntısı sıfır |
| 4.3.8 | 7 | Bir saatlik eşzamanlı yük, aktif ve boş bağlantı kesintileri, metadata deposu kesintisi. Her hatanın durumu kayıtlı, toparlanma sonrasında açık bağlantı ve kilit sayısı başlangıç sınırında |
| 4.3.9 | 5 | Aynı veri ve koşullarla 4.2.9 karşılaştırması. CI, paket, rapor, kabul ve erteleme kararları |

### v4.3 uygulama kaydı

[Denetim matrisi](AUDIT-v4.3.md), [ölçümler ve kararlar](RELEASE-v4.3.md), [ham kanıt](evidence43/) ve [v4.4 geliştirme başlangıcı](ROADMAP-v4.4.md). Yukarıdaki ölçütler sonuçlar görüldükten sonra değiştirilmedi. Öğrenen politika ve aile modelleri deneysel kalır. Kalıcı DDL ve olay uzlaştırma v4.6 kapsamındadır.

### İlk karar örneği

WAL için hem bağlayıcı sınır hem kademeli ceza öneriyorum. Önce hedefin izinli bayt/saniye ve saklama bütçesini değerlendir. Bütçe yoksa otomatik yürütmeye aday gösterme. Bütçe içinde kalan adaylar arasında eşit okuma faydasında daha az WAL üreteni tercih et.

Örnek veride 400 yazma 80.000 bayt üretiyorsa 200 bayt/yazma eder. Aynı iş yeni indeksle 120.000 bayta çıkarsa 300 bayt/yazma ve %50 artış vardır. İkinci çalışma 2 saniye sürmüşse 60.000 bayt/saniye eder. Hedef tavanı 50.000 ise ilerleme. Tavan 100.000 ise kalan karar ölçütlerine geç. Hız artışı yüzünden bayt/yazma ile bayt/saniye farklı sonuçlar verebilir.

Ödül bileşenlerini ayrı kaydet. Önerilen biçim, normalize edilmiş okuma tasarrufundan yazma, WAL ve alan cezalarını çıkarmaktır. Ağırlıkları testten önce profille sürümle. Sınır ihlalini yüksek okuma faydasıyla telafi etme. Yeni ödülü eski SQLite gözlemleriyle tek ortalamada birleştirme.

## 5. v4.4 · Sorgu kapsamı ve fiziksel tasarım

| Paket | Teslim ve kontrol |
|---|---|
| 4.4.0–1 | [monitor.py](monitor.py) içindeki 500 tablo ve ilk 100 sorgu sınırlarını ölç. 499/500/501 ve 99/100/101 geçişleri, deterministik sayfalama ve süre bütçesi. Katalog için en az 2.000 tablolu deney |
| 4.4.2–3 | [query_scope.py](query_scope.py) ve [live_advisor.py](live_advisor.py) için şema gölgeleme, CTE, JOIN, NULL, ifadeler, karma OR, sıralama ve bileşik ön ekler. Belirsizlikte gerekçeli çekimserlik |
| 4.4.4 | Geliştirme setinden bağımsız en az 200 etiketli SQL. Doğru fiziksel aday kesinliği ≥%98, desteklenen biçimlerde duyarlılık ≥%90. Yanlış şema veya tablo eşlemesi sıfır. Kapsam dışı sorgu ve kaçırılan süre ayrıca görünür |
| 4.4.5–6 | Çok sütunlu, metin, INCLUDE ve kısmi indeksleri ayrı sınıflarda deneyle. NULL, tekrar ve satır genişliğini değiştir. Her etkin sınıfta en az 20 ayrılmış tablo, medyan mutlak yüzde hata ≤%15 ve P95 ≤%35. Sınıf başarısızsa ham tahmin, fiziksel bütçe doğrulaması zorunlu |
| 4.4.7–8 | [portfolio.py](portfolio.py) için çakışan ve birlikte faydalı adaylar. Tam arama ile aynı küçük örneklerde eşleşme. Yaklaşık seçimde karşılaştırılabilir örneklerde medyan kayıp ≤%5. Gerçek alan aşımında uygulama sıfır |
| 4.4.9 | Şema ve sorgu ailesi bazında kesinlik, duyarlılık, analiz edilen süre payı, katalog süresi ve bellek raporu |

### v4.4.9 ölçümleri

[Sonuç ve tekrar adımları](RELEASE-v4.4.md) · [Veriler](evidence44/) · [v4.5 hazırlığı](ROADMAP-v4.5.md). İkinci 220 SQL üzerinde sayısal eşikler geçildi. İlk 252 SQL'de anahtar sırası uyuşmazlığıyla kesinlik %97,67'de kaldı. Etiketler aynı proje içinde ayrı kodla üretildi. Bağımsız insan incelemesi ve gerçek iş yüküne genelleme henüz doğrulanmadı. Kalibrasyon testlerinin kapsamı dört dar fiziksel biçimle sınırlıdır.

### v4.4.10–19 stabilizasyonu

[Önceden belirlenen eşikler](STABILIZATION-v4.4.md) · [Karşılaştırma](RELEASE-v4.4.19.md). Her iki SQL kümesi artık geliştirme verisidir. Karma OR ve metin fonksiyonları için yeni ipuçları salt inceleme amaçlıdır. Portföy yönteminde üçlü etkileşimlerin kaybı ve artan ortalama plan sayısı sonraki deneylerde izlenecek.

## 6. v4.5 · Model ve politika seçimi

1. **4.5.0–2** — Eğitim, model seçimi ve son test verilerini zaman, şema ve şablon bazında ayır. v4.2 sonuçları artık geliştirme kanıtıdır. Yeni son test en az dört farklı iş yükü, üç zaman penceresi ve 300 ayrı karar içersin. Gerçek veri için izin ve anonimleştirme yoksa sentetik kanıtı açıkça belirt.
2. **4.5.3–4** — Eğitim medyanı, PostgreSQL plan maliyeti, Ridge ve Random Forest karşılaştırması. Aynı ayrılmış sette MAE medyandan en az %20 iyi, toplam R² pozitif. Aile bazında zayıf modeli yalnız geçtiği ailede kullan.
3. **4.5.5** — Sıralama için ilk %20'nin gerçek toplam süre payını ölç. Modelin plan maliyetine karşı en az 2 yüzde puan artışı ve eşleştirilmiş %95 aralığının alt ucunun sıfırın üzerinde olması önerilen yükseltme koşulu. Sağlanmazsa ölçülen süre, yoksa güvenilir plan referansı kullan.
4. **4.5.6–7** — Eylemsizlik, rastgele seçim, sabit öncelik, seçici kural, UCB1 ve epsilon-greedy aynı adaylar ve zaman dilimlerinde sınansın. Her adayın sonuçları gerçekten ölçülemiyorsa o karar için tam pişmanlık raporlama. Tohumlar farklı karar sayılmaz. Zaman ve şema bloklarını birlikte koru.
5. **4.5.8–9** — Öğrenen politika en güçlü güvenli referansa göre ödül farkının %95 aralığı pozitif ve bütçe ihlali sıfırsa gölge öneriye yükselir. Veri azsa veya kayma varsa geri çekilir. Başarısız öğrenen seçeneği v5.0'ın güvenli kural yolunu engellemez.

### v4.5.9 sonucu

[Ön kayıt](PROTOCOL-v4.5.md) · [Sonuç ve sınırlamalar](RELEASE-v4.5.md) · [Sonraki iş paketleri](ROADMAP-v4.6.md). 300 karar ve 960 eylem ölçümü tamamlandı. Model sıralaması plan maliyetine karşı +42,86 puan. UCB1 için farkın alt sınırı −0,0309, gölge politika kabulü sağlanmadı. Bu test seti ileriye dönük bağımsız test olarak kullanılamaz.

## 7. v4.6 · İnsan onaylı uygulama

| Paket | Teslim |
|---|---|
| 4.6.0–1 | İzleyicinin salt okunur rolünü koru. Uygulayıcı ayrı süreç, ayrı rol, ayrı izin listesi ve varsayılan kapalı ayar kullansın. Desteklenen ilk işlem yeni ve tek bir B-tree indeksi |
| 4.6.2–3 | Onayı hedef kimliği, tablo, sütun sırası, indeks tanımı, kanıt özeti, son kullanma zamanı ve operatörle ilişkilendir. Şema, aday, hedef veya bütçe değişirse reddet |
| 4.6.4–5 | Aynı hedefte çakışan başvuruları sırala. Tekrar teslimde aynı işlem kaydı döndür. Kopma sonrası katalogla uzlaştırmadan tekrar oluşturma |
| 4.6.6–7 | İşlem öncesi ve sonrası kilit, alan, yazma P95, WAL, TPS ve hata kontrolü. Önce laboratuvar, sonra ayrıca izin verilen tek pilot hedef. Durdurma anahtarını uygulama öncesi ve işler arasında denetle |
| 4.6.8–9 | Yalnız aracın oluşturduğu ve kimliği tekrar doğrulanan indekse geri dönüş işlemi. Kalıcı DDL sonrası gerekirse ayrı telafi işlemi, engellenirse insan müdahalesi. Geçersiz ve yarım kalmış indeksler için kurtarma provası |

Çıkış için en az 100 kontrollü yaşam döngüsünde yanlış hedef, izinsiz DDL, yinelenen yan etki ve sahipsiz işlem sıfır olmalı. En az 20 hata enjeksiyonu sonrasında katalog ve işlem geçmişi uzlaşmalı. Kullanıcıya ait mevcut indeks hiçbir geri alma senaryosunda silinmemeli.

### v4.6.9 laboratuvar sonucu

[Deney protokolü](PROTOCOL-v4.6.md) · [Sonuçlar](RELEASE-v4.6.md) · [Operatör kılavuzu](OPERATOR-v4.6.md). Son kabul çalışmasında 100 işlem yaşam döngüsü, 80 gerçek backend kesintisi, 200 kalıcı DDL. Yetkisiz, yanlış hedefli, çift veya sahipsiz işlem ve kullanıcı indeksi kaybı sıfır. Performans değerlendirmesinde 20 inceleme talebi oluştu. Gerçek pilot yapılmadı. Uygulayıcı hâlâ varsayılan kapalı.

## 8. v4.7 · Operasyonel dayanıklılık

[Kabul planı](ROADMAP-v4.7.md) · [Karşılaştırma ve açık riskler](RELEASE-v4.7.md)

* **4.7.0–2** — 1, 4 ve 10 profil, birden fazla worker, havuz dolması ve yavaş hedef deneyleri. Hedef başına toplam bağlantıyı worker, replika, CLI ve yönetim paylarıyla hesapla. Yavaş hedef sağlıklı profili tüketmemeli.
* **4.7.3–4** — İzleme ve metadata sunucularının ayrı kesintileri, servis yeniden başlatma, profil değişimi ve yetki kaybı. Gözlenemeyen aralıklar belirsiz kalsın. Eski onay yeniden başlamayla çalışmasın.
* **4.7.5–6** — SQLite politika deposu ile PostgreSQL olay geçmişinin tutarlı yedekleme ve yeniden oynatma provası. Kayıp ve çift ödül sıfır. Tek depoya geçiş ancak bu hedef sağlanamazsa veya ölçülen bakım maliyeti gerekçelendirirse.
* **4.7.7–9** — 8 saatlik dayanıklılık. Kesinti dışı başarı ≥%99,9, bağımsız kontrol yüküne göre P95 artışı ≤%10. Bağlantı, bellek, dosya tanıtıcısı, kuyruk ve kilit eğrileri raporlansın. Enjekte edilen her arıza için ayrı toparlanma süresi verilsin.

## 9. v4.8 · Operatör deneyimi

[İş paketleri ve tarayıcı senaryoları](ROADMAP-v4.8.md) · [Karşılaştırma](RELEASE-v4.8.md)

* **4.8.0–2** — Demo ile gerçek hedef ekranlarını ayır. Profil, hedef kimliği, yetki, örneklem sınırı, son başarılı ölçüm ve ölçüm yaşı her karar ekranında görünür olsun.
* **4.8.3–5** — Öneri ayrıntısında sorgu ailesi, fiziksel sütun, alternatifler, tahmin ve ölçüm, okuma, yazma, WAL ve alanı göster. Ret nedenlerini ölçüm eşiğiyle birlikte açıkla. SQL veya sır ifşa etme.
* **4.8.6–7** — Onay, iptal, durdurma, sonuç ve geri dönüş geçmişini ayrı göster. Yanlış profil, eski onay, aynı işlemi iki kez gönderme ve ağ kesintisi tarayıcı testleri.
* **4.8.8–9** — Aynı kayıt için CLI, API, panel ve dışa aktarılan raporda karar ve birimler tutarlı. Çevrimdışı çalışma, klavye erişimi, hata ve boş veri ekranları. En az 10 uçtan uca operatör senaryosu.

## 10. v4.9 · Sürüm adayı

[Deney sırası ve açık riskler](ROADMAP-v4.9.md)

1. **4.9.0–2** — Özellikleri dondur. Temiz Windows ve Linux kurulumları, v4.2.9'dan yükseltme, boş ve dolu metadata, desteklenen eski kayıtlar, geri yükleme ve önceki sürüme dönüş testi.
2. **4.9.3–5** — Ayrı bir ortamda 24 saatlik yük ve geri dönüş provası. Yetki varsa en az yedi takvim günü gerçek hedefte salt okunur gölge pilotu. Yetki yoksa gerçek pilot sonucu açık kalır. Üretim uygunluğu iddiası ertelenir.
3. **4.9.6–7** — Bağımlılık, sır, kayıt saklama, izin sınırları, yedek ve geri yükleme denetimi. Log örnekleri ile kaynak paketini incele. Veri kaybı ve yetkisiz erişim riski taşıyan bulgu açık kalamaz.
4. **4.9.8–9** — Başlangıçla aynı koşullarda 4.2.9 ve sürüm adayı karşılaştırması. Tekrarlanabilir ham ölçümler, bilinen sınırlamalar ve destek matrisi. Kritik değişiklik gerekiyorsa adayı yenile ve etkilenen deneyleri tekrarla.

## 11. v5.0 · Kabul ve teslim

| Karar | Gerekli kanıt | Eksikse |
|---|---|---|
| Kod kalitesi | Yerel ve uzak CI başarılı, sıfır atlama, satır ≥%93, dal ≥%90, döngü yok. 4.2.9'a göre her düşüş gerekçeli | Adayda kal |
| Performans | İki küme, 600 tur/hedef/sürüm, 0 hata, P95 artışı ≤%10. Yeni HTTP ve shadow yolları için bağımsız sınırlar | Gerilemeyi izole et ve tekrar ölç |
| Doğruluk | Belirsiz hedefte işlem yok. Örneklem, SQL ve bütçe koşulları doğrulanmış | Desteklenmeyen sınıfı kapat |
| Uygulama | Yetki, durdurma, tekrar teslim, geri dönüş ve arıza testleri başarılı | Yazma yeteneğini yayınlama |
| Model ve ajan | Ayrılmış testte güvenli referansa üstünlük | Deneysel kalır, varsayılan yöntem korunur |
| Pilot | İzinli gerçek kullanım kanıtı ve olay kaydı | Yalnız laboratuvar ve doğrulanan kapsamı belirt |
| Teslim | Temiz arşiv, SHA-256, kurulum, yükseltme, geri dönüş, mimari, API, operatör kılavuzu, başlangıçtan sona teknik özet | Yayını beklet |

**Karar kuralı.** Onaylı uygulama sınavını geçmeyen sürümü tam yetenekli v5.0 olarak etiketleme. Salt okunur sürümle kapsam daraltmak ayrıca kararlaştırılır. Deneysel ML başarısızlığı durumunda doğrulanmış kural tabanlı danışmanla ilerlenebilir. Herkese açık yayın ve gerçek hedefte değişiklik için ayrıca açık yetki gerekir.

## 12. Her geliştirmede çalışma biçimi

Her paket için mevcut davranış, ölçülebilir hipotez, değişen dosyalar, test ve deney komutları, önce/sonra, başarısız örnek, geri dönüş ve kalan risk tek kayıtta tutulur. Sabit test setleri sonuç görüldükten sonra eğitim için kullanılırsa yeni ve bağımsız bir son test gerekir. Her kapanışta bir kod okuma noktası ve bir mühendislik sorusu bulunur.

İlk okuma sırası [shadow.review](shadow.py) → [storage42.comparison](tools/storage42.py) → [Feedback.reward](bandit_agent.py) → [planner_eval.guarded](planner_eval.py). Kontrol sorusu — aynı sayıda yazmada toplam WAL %50 artıp işlem süresi yarıya inerse saniye başına WAL kaç katına çıkar? Cevap 1,5 / 0,5 = 3 kat. Bu yüzden üretim kararı için işlem başına maliyet ve saniyelik kapasite ayrı izlenir.
