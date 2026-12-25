# Snap Cleaner V37 – Testversion (Windows x64)

Unabhängige Windows-Anwendung zur lokalen Prüfung gesendeter Snapchat-Freundschaftsanfragen anhand eines eigenen Datenexports. **V37 ist noch nicht auf einem echten Windows-/Android-Gerät abgenommen.** Erst mit wenigen Testeinträgen prüfen. Kein offizielles Snapchat-Produkt.

## Installation & benötigte Dateien

1. Die unsignierte EXE `SnapCleanerV37.exe` herunterladen. Quellen und SHA-256 stehen im Release. Windows/SmartScreen kann warnen; unbekannte Binärdateien nicht ungeprüft ausführen.
2. EXE starten. Der Installer erstellt auf dem Desktop den Ordner **Snap Cleaner**. Bestehende Daten werden nicht überschrieben; Dateien aus dem Ordner der EXE werden übernommen, falls sie fehlen. Die Erstinstallation benötigt Internet, WinGet/App Installer und Windows PowerShell.
3. Fehlende Komponenten werden über WinGet und PyPI bezogen: [scrcpy](https://github.com/Genymobile/scrcpy), [ADB](https://developer.android.com/tools/releases/platform-tools), [Python 3.12](https://www.python.org/downloads/), [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) mit englischen Sprachdaten sowie Pillow, NumPy, PyAutoGUI, Pyperclip, PyGetWindow und PyScreeze.
4. Android per USB anschließen, entsperren und USB-Debugging für den eigenen Computer bestätigen. scrcpy öffnet sich beim Start; falls nicht, im Hilfe-Tab erneut öffnen. Snapchat selbst in scrcpy öffnen.
5. Über **Dateien > Friends.html importieren** den eigenen Export auswählen. Alte Fortschrittsdaten nur für dasselbe Snapchat-Konto verwenden.
6. Zunächst einen Nutzer prüfen. Nach dem Start das scrcpy-Fenster innerhalb von fünf Sekunden fokussieren. Bei unklarer Identität stoppt die Software. Not-Aus: Maus in die linke obere Bildschirmecke bewegen.

## Friends.html beziehen

- **PC:** [Snapchat-Datenportal](https://accounts.snapchat.com/) öffnen, anmelden, „Meine Daten“ auswählen, Freundesdaten anfordern und das ZIP nach Erhalt herunterladen und entpacken. Die Datei Friends.html liegt im HTML-Export.
- **Android:** Snapchat > Profil > Einstellungen > Meine Daten; ggf. im Browser anmelden. Freundesdatenexport anfordern, ZIP herunterladen und entpacken. Menübezeichnungen können je nach Version abweichen.

Falls ein Export abweichende oder unvollständige Schutzabschnitte enthält, stoppt die Verarbeitung. Keine persönlichen Exportdateien in dieses öffentliche Repository laden.

## Lokale Arbeitsweise

Der Export liefert die Warteschlange und die geschützten Nutzer. Tesseract liest sichtbare Nutzernamen und Menütexte; die Anwendung prüft exakte Nutzernamen und protokolliert nur bestätigte Vorgänge. Ein unklarer Dialog oder abweichender Fensterzustand löst einen Sicherheitsstopp aus. Keine Aktion auf Basis bloß ähnlicher Anzeigenamen. Die Software benutzt keinen privaten Snapchat-API-Zugriff.

- `erledigt.txt`: bestätigte Vorgänge.
- `nachpruefen.txt`: unklare Vorgänge, separat erneut prüfen.
- `schutzliste.txt`: zusätzliche eigene Nutzernamen, die niemals bearbeitet werden.
- `in_pruefung.txt`: nur vorhanden, wenn eine Aktion noch nicht bestätigt ist.
- `debug_snap.log`: lokale Diagnose; kann Nutzernamen enthalten.
- `friends.html`: eigener Datenexport. Ein synchronisierter Desktop kann Dateien in die Cloud kopieren.

15 Sekunden Mindestabstand pro Nutzer. Pause/Weitermachen; automatische feste Sicherheitsunterbrechung nach 60 Minuten mit 15 Minuten Dauer, lokal persistent. Bei einer Bildschirmänderung oder manueller Eingabe wird nicht blind weitergeklickt. Kein Schutz vor Kontosperrungen.

## Updates

Die Update-Checkbox bestimmt, ob beim Start auf stabile GitHub-Releases geprüft wird. [Releases](https://github.com/MaxS7301/snapchat_cleaner/releases). Nur neuere stabile Releases mit `latest.json` und `SnapCleanerV<Version>.exe` werden berücksichtigt. SHA-256 und Dateiformat werden überprüft (kein Ersatz für eine digitale Signatur). Die alte EXE im Installationsordner wird erst nach Rückmeldung der neuen Oberfläche gelöscht, wenn Windows die Datei freigibt. Vorabversionen werden nicht automatisch installiert.

## VIP

Eine zufällige lokale Geräte-ID und die Lizenz werden serverseitig geprüft. Der Lizenzschlüssel wird lokal mit Windows-Datenschutz gespeichert. Bei bestätigter Sperrung fällt die App auf FREE zurück und setzt VIP-Themes zurück. Regeln: Überprüfung beim Start und alle fünf Minuten, bei vorübergehendem Ausfall maximal 24 Stunden seit der letzten erfolgreichen Prüfung. Backups und CSV-Export sind VIP-Funktionen. Die separate Administratoranwendung wird nicht öffentlich verteilt. Die Lizenzprüfung übermittelt Lizenzschlüssel und Geräte-ID an den Lizenzdienst, nicht den Freundesexport.

## Nutzungshinweis

Die Nutzung der Software erfolgt freiwillig, auf eigene Verantwortung und auf eigenes Risiko. Die automatisierte Nutzung von Snapchat kann gegen die Nutzungsbedingungen von Snapchat verstoßen und zu vorübergehenden oder dauerhaften Account-Sperrungen führen. Der Softwareentwickler übernimmt keine Garantie für den Fortbestand des Snapchat-Kontos. Snap Cleaner ist ein unabhängiges Programm und steht in keiner offiziellen Verbindung zu Snap Inc.

## Build / Tests

Linux: x86-64-GCC, GNU ld mit i386pep, Python 3; im Ordner src `bash pack.sh`. Offline-Regressionsprüfungen: `python test_update.py`. V37 ist noch nicht auf echtem Windows/Snapchat getestet; eine Sicherheits- oder Rechtsgarantie wird nicht gegeben.
