# PointerPodcast

[![Deploy site to GitHub Pages](https://github.com/PointerPodcast/PointerSite/actions/workflows/pages.yml/badge.svg)](https://github.com/PointerPodcast/PointerSite/actions/workflows/pages.yml)

# Montaggio di un episodio

Per il montaggio di un episodio solitamente utilizziamo Adobe Audition, a differenza delle prime puntate abbiamo una traccia per ogni persona che parla durante la puntata e le assembliamo insieme.

## Quali effetti utilizziamo?

#### Sincronizzazione del volume delle tracce 

- Per avere un volume simile in tutte le tracce che inseriamo nel progetto, selezionare tutte le tracce (comprese quelle con intro ed outro).
- Una volta selezionate le tracce clicchiamo su una delle tracce con il tasto destro e poi su "Corrispondenza rispetto al volume clip"

!["Corrispondenza rispetto al volume clip"](./img/02.png)
- Comparirà un popup, il volume di destinazione deve essere impostato su "16", fate click su "Ok"

!["Ok"](./img/01.png)

# Come pubblicare un nuovo episodio

Si pubblica con una pull request: il merge su `master` pubblica il sito. Non serve compilare il sito in locale e non si committa la cartella `docs/`.

Ci sono due modi: dal browser, compilando il modulo nella descrizione della PR, oppure scrivendo i file a mano. In entrambi il file audio va caricato prima su Cloudflare R2.

## Dal browser, senza clonare il repository

1. Caricare il file .mp3 su Cloudflare R2 con il nome `pointer<numero>.mp3`.
2. Su GitHub aprire la cartella `static/artworks/`, scegliere **Add file → Upload files** e caricare la copertina, con un nome che non esiste già (il nome finale `pp<numero>` viene dato da solo). La copertina deve essere un file nel branch della PR: trascinata nella descrizione non viene trovata. Se la PR è già aperta, selezionare il suo branch e caricarla nella stessa cartella.
3. In fondo alla pagina scegliere **Create a new branch for this commit and start a pull request** e confermare.
4. Si apre la pagina della PR con un modulo già pronto. Scrivere sotto ogni titolo (le istruzioni sono nei commenti, che non si vedono nell'anteprima) e premere **Create pull request**.
5. Poco dopo `content/post/<numero>/index.md` è nel branch e un commento alla PR dice com'è andata. Se mancano dei campi o sono sbagliati, correggere la **descrizione** della PR (menu `…` → Edit): il file viene creato o aggiornato a ogni modifica.
6. Sul commit scritto dal bot gli altri controlli non partono da soli: nella pagina della PR premere **Approve workflows to run**, aspettare che siano verdi e fare il merge.

Da sapere:

- Nel campo **Descrizione** si può andare a capo: separare i paragrafi con una riga vuota, sul sito e nel feed restano separati.
- Nel campo **Video YouTube** (facoltativo) va il link del video della puntata.
- In **Argomenti** spuntare uno o più argomenti (`[x]`, oppure con un clic sulla casella a PR creata): diventano i `tags` della puntata, che compare nella pagina di ogni argomento. Senza argomenti il controllo episodi dà un avviso. L'elenco viene da `data/topics.json`: chi lo modifica aggiorna anche `.github/pull_request_template.md` (un test controlla che coincidano).
- Funziona per chi ha accesso in scrittura al repository, con un branch di questo repository (non da un fork). Una puntata per PR.
- Se si lascia vuota la dimensione in byte, viene letta dal server audio: l'mp3 deve essere già caricato.
- Un file di puntata scritto o modificato a mano non viene mai sovrascritto. Per tornare a generarlo dalla descrizione, cancellare il file.
- Le puntate già pubblicate non si possono modificare dal modulo.
- Le puntate speciali (ad esempio `299_bis`) si fanno lasciando vuoto il numero e compilando **Cartella**.
- Ospiti: la pagina, la foto e il file in `data/guests/` si aggiungono alla stessa PR (vedi sotto), la foto in `static/guest_images/`.

## Scrivendo i file a mano

In questo caso cancellare il modulo dalla descrizione della PR.

### 1. Caricare il file audio

Il file .mp3 va caricato su Cloudflare R2, non nel repository. L'indirizzo pubblico del file è `params.podcast.hosting` di `config.toml` seguito dal nome del file (ad esempio `pointer315.mp3`).

Annotare la dimensione del file in byte, che si ottiene con:

```
wc -c < pointer315.mp3
```

### 2. Creare i file della puntata

Per le nuove puntate il modulo e il modello Hugo impostano `rss_artwork: true`.
Il feed include così un elemento `itunes:image` con l’URL assoluto della
copertina di ciascun episodio. Se il file indicato in `artwork` manca da
`static/artworks/`, la compilazione si ferma. Lasciare lo storico senza
questo campo conserva la copertina del programma e gli elementi già distribuiti.
Dopo la pubblicazione verificare l’immagine nell’elemento della nuova puntata
in [index.xml](https://pointerpodcast.it/index.xml) e, separatamente, su Spotify.

In un nuovo branch:

- Creare `content/post/<numero>/index.md`. Con Hugo installato si usa `hugo new --kind episode post/<numero>/index.md`, altrimenti si copia `archetypes/episode.md` e si sostituiscono a mano le parti tra doppie graffe.
- Compilare i campi:

```
---
title: "Pointer[315]: Titolo della puntata"
description: |
  Primo paragrafo.

  Secondo paragrafo.

  Terzo paragrafo.
date: 2026-01-31
categories:
    - Podcast
episode: 315
podcast: pointer315.mp3
podcast_bytes: 12345678
type: episode
artwork: pp315.png
rss_artwork: true
duration: 00:45:00
tags: ["LLM e AI generativa", "Open source"]
youtube: https://www.youtube.com/watch?v=ID_DEL_VIDEO
product:
  - name: "Nome del prodotto"
    url: "https://www.amazon.it/dp/CODICE_PRODOTTO?tag=pointerpodc09-21"
---

- [Un link di cui abbiamo parlato](https://example.org)

### PointerPicks

- [Un consiglio](https://example.org)
```

- `description` si scrive con `description: |` e il testo nelle righe successive, rientrato di due spazi. Ogni riga è un paragrafo: non andare a capo a metà frase, e separare i paragrafi con una riga vuota. È solo testo (HTML e Markdown non vengono interpretati). I paragrafi compaiono nella pagina della puntata e nel feed RSS. I testi di esempio vanno sostituiti: il controllo episodi li rifiuta.
- Ogni link Amazon deve avere `?tag=pointerpodc09-21` (o `&tag=...` se l'indirizzo ha già un `?`). I link brevi (`amzn.to`, `link.amazon`) nascondono il codice: si accettano solo quelli elencati in `scripts/amazon_short_links.txt`. Per controllare: `python3 scripts/check_amazon.py`.
- Sotto il front matter vanno solo le note della puntata. Il titolo "Note Puntata", i link per ascoltare, il blocco "Supporta il PointerPodcast" e i contatti li aggiunge il sito: copiarli nel file fa fallire il controllo episodi.
- `product` (il prodotto della settimana) è facoltativo: toglierlo se non c'è. Ogni voce ha `name`, `url` e, se serve, `note`.
- `tags` sono gli argomenti della puntata, con i nomi scritti come in `data/topics.json` (un nome diverso fa fallire il controllo episodi). Senza `tags` il controllo dà solo un avviso.
- `youtube` è facoltativo: toglierlo se la puntata non è su YouTube. Sono accettati i link `watch?v=`, `youtu.be/` e `/live/`. Il video compare nella pagina della puntata; con un link di altro tipo i controlli falliscono. I link presenti nelle note della puntata non vengono usati.
- `date` non deve essere nel futuro, altrimenti Hugo non pubblica la puntata.
- `duration` è nel formato `HH:MM:SS`.
- Mettere la copertina in `static/artworks/`, con il nome indicato in `artwork`.
- `podcast_bytes` è obbligatorio: è la dimensione in byte del file audio, annotata al punto 1. Il feed RSS la legge da qui.

### 3. Aprire la pull request

Aprire la PR verso `master`. Partono due controlli:

- **CI**: compila il sito e controlla il risultato.
- **Episode check**: controlla le puntate modificate e scrive il risultato nel riepilogo del job e in un commento alla PR (per le PR da un fork il commento non viene scritto, resta il riepilogo). Gli errori (❌) vanno corretti, gli avvisi (⚠️) vanno letti.

Lo stesso controllo si può lanciare in locale:

```
python3 scripts/check_episodes.py content/post/315/index.md
```

### 4. Merge

Dopo il merge il workflow `pages.yml` compila il sito, lo pubblica su GitHub Pages e controlla che il sito risponda. L'esito si vede nella scheda Actions.

### Link brevi

Ogni puntata con un numero nel campo `episode` ha anche l'indirizzo breve `pointerpodcast.it/<numero>/` (per esempio `pointerpodcast.it/315`), che porta alla pagina della puntata. Lo crea la build, non serve fare niente. Le puntate senza un numero intero (come la 299-Bis) non ce l'hanno. Due puntate con lo stesso numero, oppure un numero uguale all'indirizzo di una pagina o di un file in `static/`, fanno fallire la build.

## Link e testi comuni a tutte le puntate

I link per ascoltare, i link Amazon, per le recensioni e i contatti, e il testo del blocco di supporto stanno in `data/links.yaml`: una modifica lì aggiorna tutte le pagine e il feed RSS. Per una promozione Amazon temporanea aggiungere una voce in `support.amazon`:

```
    - name: Nome della promozione
      url: https://...
      until: 2027-01-31
```

La voce si vede fino a quel giorno compreso e sparisce alla prima pubblicazione del sito successiva (non c'è una pubblicazione automatica alla scadenza: serve un merge o l'avvio manuale di `pages.yml`).

## Come creare un nuovo ospite

Tutti questi file vanno inclusi nella PR dell'episodio.

- L'immagine dell'ospite va in `static/guest_images/`, con il nome nel formato `nome_cognome.jpg`.
- Creare il file `content/page/guests/nomecognome/nomecognome.md`. Si può usare `hugo new --kind guests page/guests/nomecognome/nomecognome.md` oppure copiare `archetypes/guests.md`:

```
---
title: Nome Cognome
type: guests
slug: guests/nomecognome
linkedin:
github:
website:
layout: "guestPage"
image: guest_images/nome_cognome.jpg
bio: ""
episodes:
    "Titolo della puntata": "/p/slug-della-puntata/"
---
```

- Creare il file `data/guests/nomecognome.json`, che serve per l'elenco degli ospiti:

```
{
    "Name": "Nome Cognome",
    "Description": "",
    "url": "nomecognome",
    "img": "nome_cognome.jpg"
}
```

## Come aggiungere gli ospiti all'episodio

Nel front matter dell'episodio aggiungere il campo `guests`. `nomecognome` e `nome_cognome.jpg` sono quelli usati per creare l'ospite:

```
guests: [{"nomecognome": "nome_cognome.jpg"},
        {"pippopaperino": "pippo_paperino.jpg"}]
```

## Test degli script e controlli del sito

```
python3 -m unittest discover -s tests
node --test tests/test_*.js
python3 scripts/transcript_dates.py   # date delle trascrizioni per la sitemap
hugo -d /tmp/pointer-site
python3 scripts/check_site.py /tmp/pointer-site
python3 scripts/check_contrast.py /tmp/pointer-site   # leggibilità del tema chiaro, anche col player in uso; serve Google Chrome
```

Il `lastmod` della sitemap è la data dell'ultimo commit git di ogni pagina (o della sua trascrizione, se più recente): serve la storia completa del repository, non un clone parziale (`--depth`).

# Licenza

Il codice del sito è distribuito con licenza GPL-3.0 (file [LICENSE](LICENSE)). La licenza non riguarda i contenuti del podcast: testi e trascrizioni delle puntate, audio, copertine, logo e foto degli ospiti.
