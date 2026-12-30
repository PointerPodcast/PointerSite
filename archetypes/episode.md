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
rss_artwork: true
# Formato HH:MM:SS.
duration:
# Solo con ospiti, togliere il # e compilare:
# guests: [{"nomecognome": "nome_cognome.jpg"}]
# Prodotto della settimana (facoltativo): togliere i # e compilare, una voce "- name" per prodotto.
# note è un testo facoltativo dopo il link.
# product:
#   - name: "Nome del prodotto"
#     url: "https://..."
#     note: ""
# Sotto la seconda riga --- vanno solo le note della puntata, in Markdown (sotto-sezioni con ###).
# Titolo "Note Puntata", link per ascoltare, blocco di supporto e contatti li aggiunge il sito
# (vedi data/links.yaml).
---
