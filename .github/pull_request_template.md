## Cosa cambia



## Checklist episodio

Da compilare solo se la PR pubblica o modifica un episodio.

- [ ] `content/post/<numero>/index.md` compilato (titolo, descrizione, data non futura, durata `HH:MM:SS`)
- [ ] File mp3 caricato su Cloudflare R2, con lo stesso nome del campo `podcast`
- [ ] `podcast_bytes` compilato con la dimensione del file in byte
- [ ] Riga `nomefile.mp3 dimensione` aggiunta in `tests/records-sizes.txt`
- [ ] Copertina in `static/artworks/`
- [ ] Ospiti (se presenti): pagina, immagine, file in `data/guests/` e campo `guests`
- [ ] I controlli automatici sono verdi e gli avvisi sono stati letti
