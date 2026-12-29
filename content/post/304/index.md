---
title: "Pointer[304]: Il watermark di Claude"
description: |
  🤖 Anthropic ha annunciato qualche giorno fa che Claude inserirà un watermark invisibile nei testi generati. Non si tratta di caratteri nascosti né di un codice riconducibile all’utente: la firma nasce invece dalle parole scelte dal modello durante la generazione e da una chiave segreta. Ma come funziona questo sistema e cosa cambierà per noi utenti?

  🎲 Per capirlo siamo partiti dal normale funzionamento di un LLM, per arrivare poi a SynthID-Text, il metodo adottato da Claude. Questo sistema interviene sul campionamento del token successivo, orientando la scelta tra parole ugualmente plausibili e introducendo così un pattern statistico all’interno dei testi generati.

  🔍 Ma come possiamo usare questo pattern per capire se un testo è stato generato con Claude? Durante la fase di rilevamento, una chiave segreta permette ad Anthropic di verificare la presenza del watermark senza conoscere il prompt originale né dover generare nuovamente l’output. A questo punto, però, una domanda sorge spontanea: è possibile rimuovere il watermark?
date: 2026-08-30
categories:
    - Podcast
episode: 304
podcast: pointer304.mp3
podcast_bytes: 46557167
type: episode
artwork: default.jpg
tags: ["LLM e AI generativa"]
duration: 00:32:22
product:
  - name: "Dungeon Crawler Carl: 1 - Libro"
    url: "https://amzn.to/4eMs3yu"
  - name: "Dungeon Crawler Carl - Audiolibro"
    url: "https://amzn.to/4oS16Oc"
---

- [How Claude’s text watermark works](https://www.anthropic.com/news/claude-text-watermark)
- [How Claude's Text Watermarking Works](https://sebastianraschka.com/blog/2026/claude-text-watermarking.html)
