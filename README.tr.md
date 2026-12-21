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

Parametreyi boş bırakırsan geçici defter açılır. Başka bir deftere geçmek için önce bağlı sekmeyi kapat.

## Uzun süren hücreler

1. `get_cells` ile hücrenin kimliğini bul.
2. `start_cell_run` aracına `cellId` ver. Dönen `run_id` değerini sakla.
3. `cell_run_status` aracına aynı `run_id` değerini ver. `pending` sırada bekleme ve çalışma süresini kapsar. `completed` veya `error` durumunda çıktı da döner. `unknown` durumunda defteri kontrol et.

Her bağlantıda yalnızca son takip edilen çalıştırma tutulur. Bağlantı kesilince takip sona erer. Kod Colab’da çalışmaya devam edebilir.
