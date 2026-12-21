# Colab MCP Türkçe kurulum

Bu sürüm [Google Colab MCP](https://github.com/googlecolab/colab-mcp) projesinin bağımsız bir fork’udur. Git, [uv](https://docs.astral.sh/uv/) ve yerel bir MCP istemcisi gerekir. Yedi hücre aracı ilk listede görünür. İstemcinin listeyi yenilemesi gerekmez.

## Mevcut kurulumu değiştir

MCP ayarlarında mevcut Colab kaydının yedeğini al. Aynı sunucuyu iki kez eklememek için yalnızca o kaydın komutunu ve argümanlarını güncelle. JSON kullanan istemciler için örnek yapılandırma aşağıda.

```json
{
  "mcpServers": {
    "colab-mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tahaemree/colab-mcp.git", "colab-mcp"],
      "timeout": 90000
    }
  }
}
```

İstemcin zaman aşımını saniye cinsinden alıyorsa 90 saniye kullan. İlk kurulumda paketlerin indirilmesi zaman alabilir.

## İlk bağlantı

1. İstemciyi yeniden başlat ve “Colab’a bağlanmak için `open_colab_browser_connection` aracını çağır” yaz.
2. Açılan sekmede Google hesabınla oturum aç ve bağlantıyı onayla. Sekmeyi açık tut.
3. “Colab bağlantısını `colab_status` ile kontrol et ve kullanılabilir defter araçlarını listele” yaz.

`colab_status` yeni sekme açmaz. `true` tarayıcı bağlantısının hazır olduğunu gösterir. Python çalışma ortamının durumunu Colab’dan ayrıca kontrol et.

Bağlantı 60 saniyede kurulamazsa durumu tekrar kontrol et. Sonuç `false` ise bağlantı aracını yeniden çağırabilirsin. Bir hücre çalışırken bağlantı koparsa tekrar çalıştırmadan önce çıktısını kontrol et.

Eski sürüme dönmek için yedeklediğin kaydı geri yükle ve istemciyi yeniden başlat.

## Mevcut deftere bağlanma

`open_colab_browser_connection` aracına `notebook` olarak Drive dosya kimliğini veya Colab bağlantısını ver. Örnek istek aşağıda.

> https://colab.research.google.com/github/tensorflow/docs/blob/master/site/en/tutorials/quickstart/beginner.ipynb defterine bağlan ve ilk hücreyi oku.

Parametreyi boş bırakırsan geçici defter açılır. Başka bir deftere geçmek için önce otomatik yeniden bağlanmayı devre dışı bırakıp bağlı sekmeyi kapat.

## Uzun süren hücreler

1. `get_cells` ile hücrenin kimliğini bul.
2. `start_cell_run` aracına `cellId` ver. Dönen `run_id` değerini sakla.
3. `cell_run_status` aracına aynı `run_id` değerini ver. `pending` sırada bekleme ve çalışma süresini kapsar. `completed` veya `error` durumunda çıktı da döner. `unknown` durumunda defteri kontrol et.

Her bağlantıda yalnızca son takip edilen çalıştırma tutulur. Bağlantı kesilince takip sona erer. Kod Colab’da çalışmaya devam edebilir.

## Bağlantı seçenekleri ve çalışma ortamı

- `open_colab_browser_connection(url_only=true)` tarayıcı açmadan özel bağlantıyı döndürür. İstediğin tarayıcıya yapıştır. Bağlantı erişim anahtarı içerir. Başkalarıyla paylaşma. Bu modda otomatik sekme açılmaz.
- `timeout` saniye cinsindendir (0–600, varsayılan 60). Yanıtta `result` ve `reason` vardır. Örneğin `timeout`, `browser_failed`, `connection_in_progress` ve `another_notebook_connected` farklı durumlardır. Zaman aşımı sonrasında tekrar denemeden önce durumu kontrol et.
- `colab_status()` bağlı olup olmadığını, bağlantı kimliğini ve istenen defter yolunu gösterir. Colab tarayıcı sekmesinin kimliğini bildirmez. `colab_status(probe_runtime=true)` geçici bir Python hücresinde donanımı sorgular. Çalışma ortamı başlatabilir.
- Bağlantı kopunca sunucu 5 saniye bekler. Sekme kendisi bağlanmazsa varsayılan tarayıcıda aynı adresi bir kez açmayı dener. Colab tekrar onay isteyebilir. Hücreler otomatik çalıştırılmaz. Sekmeyi bilerek kapatmadan önce bağlıyken `open_colab_browser_connection(auto_reconnect=false)` çağır.

## Arka plan işleri ve dosyalar

Bu araçlar Python defterinde geçici kod hücreleri oluşturur ve işlem sonunda bunları kaldırır. Hücreler defter geçmişinde kalabilir. Özel bir defter kullan. Komutlara parola veya erişim anahtarı yazma.

- `run_background(cmd="sleep 3; echo tamam")` Colab makinesinde ayrı bir Bash işlemi başlatır. İşlem numarası ve günlük yolu döner. Çalışma ortamının silinmesi veya yeniden başlatılması işi sonlandırabilir.
- `tail_log(path="/content/...", lines=40)` son 32 KiB içinden en fazla 500 satır okur.
- Bilgisayarındaki `Downloads/ColabUploads` klasörüne dosyayı koy. `upload_file(path="video.mp4")` ile 2 MiB parçalar halinde gönder. Araç SHA-256 doğrulaması yapar ve mevcut dosyanın üzerine yazmaz. Sonuç `/content/video.mp4` konumundadır. Çok büyük dosyalar için istemcinin araç zaman aşımını artır. Kesinti durumunda eksik `/content/.upload-*` dosyası kalabilir.
