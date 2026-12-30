# Note Keep su XFCE

Questa edizione usa il formato delle note, il modulo Keep e il backup del progetto GNOME. La finestra Qt riprende la grafica di Sticky Notes v10 di johanan. Il progetto è distribuito con licenza GPL-2.0-or-later.

## Installazione su XFCE con X11

Dal repository esegui `bash install.sh --xfce`. Se hai già l’avviatore **Note Keep** sul Desktop, aprilo con un doppio clic. Quando aggiorni, esci prima dalle note con **Esci e salva**. L’installazione mantiene le note e le credenziali locali. Puoi gestire l’avvio al login in **Impostazioni → Sessione e avvio → Avvio automatico**.

## Comandi

- Trascina la parte alta della nota per spostarla e l’angolo inferiore destro per ridimensionarla.
  Con Independent pointers puoi spostare una nota mentre un altro utente ne ridimensiona un’altra. Se entrambi trascinate la stessa nota, il primo mantiene il controllo fino al rilascio.
- Dopo il ridimensionamento manuale la nota conserva l’altezza scelta. Per ripristinare l’adattamento al contenuto scegli **Ripristina altezza automatica** con il tasto destro.
- Fai clic nel testo per mostrare la barra di formattazione. Premi **Esc** per nasconderla. Le frecce fanno scorrere i pulsanti quando la nota è stretta.
- Premi **Ctrl+N** per creare una nota. Usa **Tab** e **Maiusc+Tab** per il rientro degli elenchi.
- Con il **tasto destro** scegli il colore, duplichi, blocchi o elimini una nota, gestisci Keep e apri il cestino.
- L’icona del pannello mostra o nasconde le note se l’area di notifica è disponibile.
- Il pulsante di invio esporta il testo in Markdown. Usa la cartella Obsidian configurata nel progetto o, in mancanza di una scelta, `~/ObsidianVaults/notes`.

Le note si salvano automaticamente. I backup partono all’avvio e ogni 15 minuti mentre l’app è aperta. Scorciatoie globali, preferenze di GNOME Shell e posizioni per configurazione dei monitor rimangono specifiche di GNOME. Per evitare modifiche simultanee allo stesso archivio, usa una sola edizione alla volta.

## Cestino

Fai clic destro sull’icona di Note Keep nel pannello e scegli **Cestino**. Il numero accanto al nome indica quante note contiene. Puoi anche fare clic destro su una nota o premere **Ctrl+Maiusc+T** mentre scrivi.

Le ultime 50 note eliminate sono ordinate dalla più recente. Cerca nel testo, leggi l’anteprima e fai doppio clic per recuperare una nota. **Ripristina tutte** recupera l’intero elenco. La data è disponibile per le eliminazioni effettuate dalla versione 1.1.0 in poi.

**Elimina** e **Svuota cestino** richiedono conferma. Agiscono sul cestino locale. I backup e il cestino di Google Keep restano invariati. Se la sincronizzazione è attiva, il programma sincronizzerà anche le note ripristinate.

## Google Keep facoltativo

Al primo avvio dal Desktop parte la preparazione delle librerie da PyPI. Richiede Internet. Per riprovare fai clic destro su una nota e seleziona **Google Keep**. Quando appare la finestra di accesso, apri in navigazione privata [Google EmbeddedSetup](https://accounts.google.com/EmbeddedSetup), accedi al tuo account e scegli **Accetto**. La pagina potrebbe rimanere in caricamento. Con Ctrl+Maiusc+I cerca in **Applicazione** (Chrome) o **Archiviazione** (Firefox) i cookie di `accounts.google.com`. Inserisci l'email e il valore del solo cookie temporaneo `oauth_token` nella finestra locale di Note Keep. Non inviarlo a nessuno. Premi **Collega e sincronizza**. Se usi un gestore della cronologia degli appunti, elimina anche la voce copiata.

Il meccanismo di accesso non è ufficiale. La [documentazione di gkeepapi](https://gkeepapi.readthedocs.io/en/latest/#authenticating) spiega che il token permanente consente un accesso esteso all'account. Il programma salva il token in un file locale leggibile solo dal tuo utente, in chiaro. La libreria può memorizzare anche il contenuto delle note preesistenti di Keep nella cache. [Gestisci o revoca le sessioni Google](https://myaccount.google.com/device-activity). Potrebbe apparire un dispositivo Android.

Le note create qui sono associate a Keep con l'etichetta Desktop. Le note create direttamente in Keep restano fuori dall'interfaccia. Modifica e cancellazione si propagano in entrambe le direzioni per le note collegate. Il programma controlla Keep ogni 30 secondi e invia le modifiche locali dopo una breve pausa.

## Percorsi

- `~/.local/share/sticky-notes/notes.json` contiene le note.
- `~/.local/share/sticky-notes-backup/` raccoglie le copie di sicurezza.
- `~/.local/share/sticky-notes-keep/` contiene librerie, credenziali e cache private.
- `~/.local/share/sticky-notes-xfce/` contiene il programma.
- `~/.config/autostart/it.stickynotes.Keep.desktop` gestisce l'avvio al login.
