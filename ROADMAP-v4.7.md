# v4.7 · Operasyonel dayanıklılık

[Genel plan](ROADMAP-v5.0.md) · [v4.6 sonuçları](RELEASE-v4.6.md) · [Operatör akışı](OPERATOR-v4.6.md)

## Yerel kapanış

[Karşılaştırma](RELEASE-v4.7.md) · [Kaynak ve süre doğrulaması](evidence47/audit.json) · [İşletim](OPERATOR-v4.7.md) · [Sıradaki sürüm](ROADMAP-v4.8.md)

522 test, 96 pencere ve 28.800,23 saniyelik koşu yerel eşikleri geçti. Normal rapor başarısı %100, toplam P95 farkı +%2,08. Beş kısa pencerede %10 aşıldığı için pencereler ayrıca izlenmeli. Deney dondurulmuş rapor yoluna aittir. Denetçi, API ve yedekleme için ayrı kısa kontroller var. Uzak CI takibi ertelendi. Canlı pilot açılmadı.

## Önce güvenli duruş

| Paket | Deney | Kabul kanıtı |
|---|---|---|
| 4.7.0–2 | 1, 4 ve 10 profili birden fazla worker ile izle. Havuz dolmasını dene. Replika, CLI ve yönetim paylarını bağlantı bütçelerine ekle. Eşzamanlı onaylı iş sınırını hedef başına bir tut. Yavaş hedef, erişilemez hedef, kilitli katalog ve yeniden başlatma | Sağlıklı hedefler işlemeye devam ediyor. Bağlantı, bekleyen iş ve zaman aşımı sayaçları hedef başına raporlanıyor |
| 4.7.3–4 | Hedef, izleyici ve metadata kesintisini ayrı enjekte et. PostgreSQL yeniden başlatma, soy kimliği değişimi ve izin iptalinde bekleyen işleri tara | Önceki onaylar kendiliğinden çalışmıyor. Süresi geçen applied kayıtları incelemeye düşüyor. Kayıp ölçüm aralığı görünür. Aynı fiziksel kopyaya iki yazıcı yok |
| 4.7.5–6 | SQLite politika deposu ile PostgreSQL geçmişinin tutarlı yedekleme ve yeniden oynatma provası. Operatör olay günlüğü, dış bildirim için sır içermeyen çıktı, gözlem boşluğu alarmı, yedekten dönülen kopyanın karantinası. Tablonun yazma bekleme süresini ve DDL WAL miktarını ayrıca ölç | Kayıp ve çift ödül sıfır. Onay, durdurma ve telafi zinciri kayıpsız. Gizli alan, sır, ham sorgu yok. Tekil iş arızaları tüm izleyiciyi etkilemiyor |
| 4.7.7–9 | En az 8 saatlik kesintisiz çalışma ve bağımsız kontrol grubu. Bellek, dosya tanıtıcısı, bağlantı havuzu, kilitler, kuyruk ve toparlanma sürelerini örnekle | Planlı kesintiler hariç başarı ≥%99,9. P95 artışı ≤%10. Her arıza için ayrı toparlanma süresi. Kalıcı artış varsa nedenini bul ve yeniden ölç |

## v4.6'dan devralınan sınırlar

- Aynı hedefteki journal tablosunun dayanıklılığı hedefe bağlı. Ayrı denetim kopyası ve hedef kaybı sonrası uzlaşma gerekli.
- Şimdiki sürümde reconcile elle tetikleniyor. Uygulama ve onay yetkisi olmayan bir görev yalnızca durum denetimi yapmalı.
- Yetkilendirilmiş gerçek pilot, ayrıca belirlenmiş bakım penceresi ve güvenilir fiziksel disk telemetrisi bulunmadan uygulama yeteneğini açma. v4.5 öğrenen politika deneysel kalır.
- Süreçler arası uyum için önce CLI sözleşmesini kararlı hale getir. Tarayıcıdan onay ve uygulama akışını v4.8'de ele al.
