# v4.8 · Ön kayıt

Başlangıç v4.7.9, 4a9e8fdcf78f228f26276d4590454690deafdc98. [Python CI](https://github.com/BaturalpB/autonomous-db-tuner/actions/runs/52971359562) başarılı. [Plan](ROADMAP-v4.8.md).

- 522 eski test kimliği korunmalı. Geçici PostgreSQL 16, Playwright ve temiz kopyada atlama ve hata sıfır. Satır ≥%93, dal ≥%90, kritik uygulama dalı ≥%95 ve diğerleri ≥%90. Döngü sıfır.
- En az 10 ayrı tarayıcı senaryosu. Demo, profil değişimi, rol sınırı, veri eksikliği, eski onay, yineleme, kopma, durdurma, yanlış nesne, dış kopya, klavye ve telafi. Kalıcı işlemi tarayıcı başlatamaz. Yetkisiz ve tekrarlı etki sıfır. Ham SQL, bağlantı ve sır yok.
- Aynı hedef, iş, karar, ölçümler ve birimler CLI, API, ekran ve JSON'da eşleşmeli. Eksik ölçüm boş gösterilmeli. Kısmi veya eski gözlem, belirsiz kimlik ve günlük uyuşmazlığı onayı durdurmalı.
- Eski ve yeni ortak izleme yolunda iki geçici küme, 600 AB/BA turu, hata 0, P95 artışı ≤%5. Yeni panel için ayrıca yerel API gecikmesi ölçülecek. Referansı olmayan bu yol için örnek kabul bütçesi 100 seri GET isteğinde sıfır hata ve P95 ≤1 saniye. Bu bir üretim SLA'sı değildir.
- Yetkili deneyler sadece geçici laboratuvarda. Yerel kapılardan sonra ayrı dal ve GitHub Actions doğrulaması. Pilot, ana dal ve etiket kapsam dışı.
