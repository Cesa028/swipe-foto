# SwipeFoto

Smista le foto con uno swipe: a destra le salvi, a sinistra le elimini.

## Scarica

[Installer per Windows 10/11](https://github.com/Cesa028/swipe-foto/releases/latest). Non è firmato: se compare SmartScreen, scegli "Ulteriori informazioni" e poi "Esegui comunque".

Versione per Android: [swipe-foto-android](https://github.com/Cesa028/swipe-foto-android).

1. Trascina nell'app una cartella o delle foto (o usa **Scegli cartella** / **Scegli foto**).
2. Scorri con il mouse, il tocco o il touchpad, oppure usa le frecce.
3. Nel riepilogo controlli le scelte: solo allora le foto scartate vanno nel **Cestino** di Windows.
   Le salvate restano dove sono, e puoi copiarle in un'altra cartella.

| Tasto | Azione |
|---|---|
| Freccia destra / sinistra | Salva / elimina |
| Ctrl+Z | Annulla |
| Z o doppio clic | Ingrandisci |
| Ctrl+Invio | Riepilogo |
| Ctrl+O / Ctrl+Maiusc+O | Scegli cartella / foto |

Formati: JPG, PNG, HEIC, WEBP, AVIF, GIF, TIFF, BMP. Video e file RAW non sono gestiti.
Le scelte restano salvate in `%APPDATA%\SwipeFoto` anche se chiudi l'app. Nessuna foto va in rete.

## Sviluppo

    pip install -r requirements.txt pyinstaller
    python swipefoto.py
    python -m unittest discover -s tests
    python tools/shots.py <cartella-temporanea>   # prova completa dell'interfaccia
    python build.py                               # installer (richiede Inno Setup 6)

Licenza MIT © 2026 Cesa028.
