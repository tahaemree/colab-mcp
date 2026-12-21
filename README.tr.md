# Colab MCP Türkçe kurulum

Bu sürüm [Google Colab MCP](https://github.com/googlecolab/colab-mcp) projesinin bağımsız bir fork’udur. Git, [uv](https://docs.astral.sh/uv/) ve araç listesindeki değişiklikleri (`notifications/tools/list_changed`) destekleyen yerel bir MCP istemcisi gerekir.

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
