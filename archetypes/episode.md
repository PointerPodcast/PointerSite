---
title: "Pointer[{{ .File.ContentBaseName }}]: "
# Ogni riga è un paragrafo: separare i paragrafi con una riga vuota. Solo testo, niente HTML o Markdown.
description: |
  Primo paragrafo.

  Secondo paragrafo.

  Terzo paragrafo.
date: {{ dateFormat "2006-01-02" .Date }}
categories:
    - Podcast
episode: {{ .File.ContentBaseName }}
podcast: pointer{{ .File.ContentBaseName }}.mp3
# Dimensione del file mp3 in byte.
podcast_bytes:
type: episode
# Solo se la puntata è anche su YouTube, togliere il # e incollare il link del video
# (watch?v=..., youtu.be/... oppure /live/...):
# youtube: https://www.youtube.com/watch?v=
# Nome del file in static/artworks/.
artwork: pp{{ .File.ContentBaseName }}.png
# Formato HH:MM:SS.
duration:
# Solo con ospiti, togliere il # e compilare:
# guests: [{"nomecognome": "nome_cognome.jpg"}]
---

**Unisciti al nostro gruppo Telegram per discutere della puntata**: [https://t.me/pointerpodcastgruppo](https://t.me/pointerpodcastgruppo)

# Note Puntata

# Supporta il PointerPodcast

- [Fai acquisti partedendo dalla nostra vetrina Amazon](https://amzn.to/3V9YYXo)
- [Iscriviti ad Audible dal nostro link per ricevere 1 mese di ascolto gratuito, 60 giorni se sei già utente Amazon Prime](https://amzn.to/4xWsNtI)
- [Iscriviti a Kindle Unlimited dal nostro link per ricevere 3 mesi di letture gratuite](https://link.amazon/A09Rq9L26)
- [Iscriviti a amazon music dal nostro link per ricevere 4 mesi di uso gratuito](https://link.amazon/A0iInEXMJ)
- [Iscriviti ad Amazon Prime dal nostro link](https://link.amazon/B097fElWl)
- [Sei uno studente? Iscriviti a Prime Student dal nostro link](https://link.amazon/B0hLxighl)
- [La nostra pagina supportaci](https://pointerpodcast.it/supportaci/)

### Lascia una recensione su Spotify o Apple Podcast

- [Lascia una recensione su Spotify](https://open.spotify.com/show/3XmDzcZv4rCIx1VpWrbrkh)
- [Lascia una recensione su Apple Podcast](https://podcasts.apple.com/it/podcast/pointerpodcast/id1465505870)

## Acquista il Prodotto della settimana

## I nostri contatti:

-   [Gruppo Telegram](https://t.me/pointerpodcastgruppo)
-   [LinkedIn](https://www.linkedin.com/company/pointerpodcast/)
-   [Twitch](https://www.twitch.tv/pointerpodcast)
-   [YouTube](https://www.youtube.com/@pointerpodcast)
-   [Instagram](https://www.instagram.com/pointerpodcast/)
-   [Twitter](https://twitter.com/PointerPodcast)
-   [Mail](mailto:info@pointerpodcast.it)
