<!-- episode-form -->
<!--
Se questa PR NON pubblica un episodio, cancella tutto il testo e descrivi la modifica come preferisci.

Per pubblicare un episodio scrivi sotto ogni titolo. Il file della puntata viene creato da questa
descrizione e aggiornato ogni volta che la modifichi.
Non cancellare la prima riga e non rinominare i titoli. I commenti come questo non si vedono
e non finiscono nel sito.
-->

## Numero episodio
<!-- Solo il numero, ad esempio 315. -->

## Titolo
<!-- Senza "Pointer[315]:", che viene aggiunto da solo. -->

## Descrizione
<!-- Il testo che si legge sul sito e nelle app di podcast. Per separare i paragrafi lascia una riga vuota.
     Solo testo, niente Markdown. -->

## Video YouTube
<!-- Facoltativo: il link del video della puntata (watch?v=..., youtu.be/... oppure /live/...). -->

## Data
<!-- AAAA-MM-GG, non nel futuro (altrimenti la puntata non viene pubblicata). -->

## Durata
<!-- HH:MM:SS, ad esempio 00:45:00. -->

## Copertina
<!--
L'immagine va caricata come file nel branch di questa PR, nella cartella static/artworks/, con un nome
che non esiste già. NON trascinarla qui nella descrizione: il bot non la trova.

- PR non ancora aperta: apri static/artworks/ su GitHub, Add file → Upload files, carica l'immagine e scegli
  "Create a new branch for this commit and start a pull request". Si apre la PR con questo modulo.
- PR già aperta: seleziona il branch della PR, apri static/artworks/, Add file → Upload files
  e fai il commit sullo stesso branch.

Formati: png, jpg, jpeg, webp. Il bot la rinomina in pp<numero> da solo.
Qui lascia vuoto se hai caricato una sola immagine, altrimenti scrivi il nome del file (es. copertina.png).
-->

## File audio
<!-- Lascia vuoto se il file su Cloudflare R2 si chiama pointer<numero>.mp3. -->

## Dimensione in byte
<!-- Lascia vuoto: viene letta dal server su cui hai caricato l'mp3. -->

## Categorie
<!-- Lascia vuoto per "Podcast". Più categorie separate da virgole. -->

## Argomenti
<!-- Spunta gli argomenti della puntata: metti una x tra le quadre, [x], oppure clicca la casella dopo
     aver creato la PR. Sul sito la puntata compare nella pagina di ogni argomento scelto.
     Non rinominare le voci e non aggiungerne altre. -->
- [ ] LLM e AI generativa
- [ ] Agenti AI
- [ ] Machine Learning e Data Science
- [ ] Etica e regolamentazione
- [ ] Privacy
- [ ] Cybersecurity
- [ ] Quantum Computing
- [ ] Blockchain e criptovalute
- [ ] Open source
- [ ] Linguaggi di programmazione
- [ ] Sviluppo web e mobile
- [ ] Strumenti e produttività
- [ ] Linux e self-hosting
- [ ] Hardware e dispositivi
- [ ] Gaming
- [ ] Big tech
- [ ] Startup e imprenditoria
- [ ] Carriera e lavoro
- [ ] Università e ricerca
- [ ] Community ed eventi
- [ ] Scienza e innovazione
- [ ] Serie TV, libri e musica

## Ospiti
<!-- Uno per riga, nomecognome: nome_cognome.jpg
     La pagina e la foto dell'ospite vanno aggiunte a questa PR (vedi readme). -->

## Cartella
<!-- Solo per le puntate speciali, ad esempio 299_bis: lascia vuoto il numero e scrivi il titolo per intero. -->

## Note puntata
<!-- Solo i link e le note di questa puntata, in Markdown; per le sotto-sezioni (PointerPicks, Promozioni) usa ###.
     Titolo "Note Puntata", Telegram, link per ascoltare, supporto e contatti vengono aggiunti da soli. -->

## Prodotto della settimana
<!-- Facoltativo: un prodotto per riga, [Nome del prodotto](https://...), con un'eventuale nota dopo il link. -->

## Checklist
- [ ] File mp3 caricato su Cloudflare R2
- [ ] I controlli automatici sono verdi e gli avvisi sono stati letti
