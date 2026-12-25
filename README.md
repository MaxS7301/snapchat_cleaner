# Snap Cleaner V36

> **Neu:** [Snap Cleaner V37 – Testversion](https://github.com/MaxS7301/snapchat_cleaner/releases/tag/v37) ist veröffentlicht. [V37-Anleitung, Datenexport (PC/Android), benötigte Dateien und Funktionsweise](https://github.com/MaxS7301/snapchat_cleaner/blob/v37-preview/README.md). V36 bleibt die bisherige stabile Version; V37 wird bis zur echten Windows-/Android-Abnahme nicht automatisch installiert.

Windows x64. [Installer herunterladen](https://raw.githubusercontent.com/MaxS7301/snapchat_cleaner/main/SnapCleanerV36.exe)

Die unsignierte EXE richtet auf dem Windows-Desktop den Ordner **Snap Cleaner** ein. Dort liegen Starter, Export, Fortschritt, Schutzliste und unter Programm die lokale Python-Umgebung und Updates. WinGet installiert Systemprogramme in ihren Standardordnern. Bei einem synchronisierten Desktop kann der Cloud-Dienst diese Daten übernehmen.

Beim ersten Start werden fehlende Daten aus dem Ordner der EXE kopiert. Falls friends.html fehlt, im Auswahldialog den aktuellen Export auswählen. Der Installer übernimmt dann auch vorhandene Fortschrittsdateien aus diesem Ordner. Eine fehlende erledigt.txt wird leer angelegt. Bestehende Dateien im Ziel bleiben erhalten.

Die Schutzliste wird aus schutzliste.txt oder einer lokalen Installation von V33 bzw. V32 übernommen. Andernfalls die eigene schutzliste.txt auswählen. Pro Zeile einen geschützten Nutzernamen eintragen. Bei fehlender oder leerer Schutzliste stoppt die Verarbeitung. Fortschrittsdateien im gleichen Ordner behalten. Keine persönlichen Dateien in dieses öffentliche Repository hochladen.

Für die erste Einrichtung werden Internet, Windows PowerShell und WinGet benötigt. Fehlende Komponenten wie PowerShell 7, Python 3.12, Tesseract mit Englisch, scrcpy und ADB werden eingerichtet. Windows kann eine Bestätigung verlangen. Das Android-Gerät muss per ADB erreichbar sein. Snap Cleaner öffnet scrcpy automatisch und stellt ein minimiertes Fenster wieder her. Fehlt die Verbindung, kann der Start erneut versucht werden. Snapchat in scrcpy öffnen und den aktuellen Export überprüfen. Der automatische Lauf kann Kontakte entfernen. Ein veralteter Export oder OCR-Fehler kann zu falschen Aktionen führen.

## Updates

Standardquelle ab V35 und manuelle Adresse für V33

`https://raw.githubusercontent.com/MaxS7301/snapchat_cleaner/main/`

Die Option „Updatequelle einrichten“ erlaubt einen anderen HTTPS-Ordner. Ein leerer Eintrag wählt den lokalen Update-Ordner. Die EXE bleibt der Starter. Updates liegen unter Programm/Updatesystem. Schreibzugriff auf die Updatequelle erlaubt das Ausführen von Programmen auf den verbundenen PCs. Die SHA-256-Prüfung prüft die Dateiintegrität und ersetzt keine Signatur.

## Erstellen

Unter Linux mit x86-64-GCC, GNU ld mit i386pep und Python 3 im Verzeichnis src arbeiten. Für neue Versionen die Versionsnummer in app.py, setup.ps1, pack.sh, updater.py und die Testfälle anpassen. Mit `bash pack.sh` bauen, mit `python test_update.py` prüfen und mit `python publish.py ../SnapCleanerV36.exe` die Versionsdatei zur passenden EXE erzeugen. Versionsdatei und EXE zusammen im Hauptverzeichnis veröffentlichen.
