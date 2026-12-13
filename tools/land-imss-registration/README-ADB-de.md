# land/4.19: #44 und #46 gemeinsam testen

Auf dem Linux-Host im entpackten Verzeichnis. Verwende bereits autorisiertes
Root-ADB, SELinux Enforcing und das Testgerät mit einer geladenen primären
SIM. Kein laufendes Gespräch: Das Paket startet nur den primären
QCRIL-Dienst neu, der Mobilfunk wird dabei kurz unterbrochen.

```bash
sha256sum -c SHA256SUMS && bash adb-test-land-ims.sh apply
```

Der gepinnte Originalstand, das reine Registrierungs-Patch aus #44 und der
bereits kombinierte Stand aus #44 werden als Ausgangspunkt akzeptiert. Der
Host baut aus dem installierten Blob die korrigierte Kombination; das ZIP
enthält keinen Vendor-Blob. Das Skript prüft automatisch den Zielstand und
die ausführbare Abbildung im neu gestarteten Prozess. Kein Flashen, kein
ROM-Build, keine Änderung an Vendor-Partition, SELinux oder MBN.

Nach `PATCH #44 + #46 LOADED OK`: WLAN aus, auf LTE warten, die
IMS-Registrierung prüfen und einen normalen Anruf tätigen. Für VoLTE
müssen LTE und Sprache in beide Richtungen erhalten bleiben. Kurz SMS
und mobile Daten prüfen. Eine akzeptierte Modemantwort allein gilt
nicht als erfolgreiche Registrierung.

Rückgängig machen:

```bash
bash adb-test-land-ims.sh rollback
```

Das entfernt nur diesen Bind-Mount und startet den primären Dienst wieder
mit der zuvor aktiven Datei. Bei einem Abbruch oder falls der Dienst nicht
erreichbar ist: normal neu starten, dann sind alle temporären Mounts
weg. Der Rollback der Bibliothek setzt keine per UI oder früheren
Diagnosewerkzeugen geänderten Modemeinstellungen zurück.

#45 ist nicht enthalten. Die Host-Tests prüfen die Maschinenbefehle und
Cache-Semantik; das Verhalten auf dem Gerät ist noch nicht bestätigt.
