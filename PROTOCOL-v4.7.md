# v4.7 · Ön kayıt

Başlangıç v4.6.9 `340dfd9be16bae275260d2d8d1b54d42cbbf8c52`. Yalnız ayrı ve atılabilir PostgreSQL 16 laboratuvarları kullanılacak. Canlı hedef veya pilot yok.

- 1, 4 ve 10 profil, birden fazla süreç. Hedefe özel eşzamanlılık, süreç geneli bağlantı sınırı, CLI, yönetim, worker, replika ve metadata payları. Bir profil sınırına ulaştığında sağlıklı diğer profil rapor üretmeli.
- Hedef ile metadata ayrı kesildiğinde gözlem boşluğu görünmeli. Yeniden başlatma, izin kaybı, hedef soyu ve onay geçerliliği sınanmalı. Kurtarılan fiziksel kopya yazmaya kapalı başlamalı. Onay veremeyen uzlaşma görevi, DDL WAL ve kilit beklemesi ölçümü.
- PostgreSQL olayları ve SQLite politikası yedekten dönmeli. Kayıp ve çift ödül sıfır. Dış bildirimde bağlantı, sorgu ve sır yok.
- Aynı kodun kesintisiz 28.800 saniyelik izlemesi. Ayrı PG16 kümesi ve ayrı süreçte v4.6.9 kontrolü. Her iki tarafta eşzamanlı iki rapor. AB/BA sıra değişimi. Gerçek süre, beş dakikalık 96 pencere, kaynak eğrileri ve her hata için toparlanma. Başarı, normal ölçümlerde geçerli rapor / tüm denemeler ≥%99,9. Planlı hata çağrıları ayrı kayıtta. Kontrole göre tüm başarılı çağrıların P95 artışı ≤%10. Örnekler arasında 30 saniyeden uzun kesinti, eksik pencere, toparlanmayan arıza, kapanışta kalan bağlantı veya kilit başarısızlıktır. Bağımsız izleyici karşılaştırmasında ayrıca 600 tur/hedef/sürüm, 0 hata, P95 artışı ≤%5.
- Önceki 510 test kimliği korunmalı. Yerel test hatası, atlama ve döngü sıfır. Satır ≥%93, dal ≥%90, kritik uygulama modülü dal ≥%95 ve diğerleri ≥%90. Yeni sürümün uzak CI ve pilot durumu ayrıca gösterilecek.
