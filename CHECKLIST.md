# Checkliste

## allgemeine Hinweise zur Checkliste
Diese Checkliste dient als Grundlage für die finale Beurteilung des Projekts und wird herangezogen, um den Erfolg und die Qualität der Umsetzung zu bewerten.
Beachten Sie, dass die maximal erreichbaren Punkte nur dann vergeben werden, wenn die Inhalte der Übungen **maßgeblich auf ein eigenes Themae rweitert oder adaptiert**  werden. 
Ohne eine solche Anpassung müssen Sie mit einer Punktereduktion von bis zu 20% rechnen, da die eigenständige Anwendung der Übungsinhalte in die Bewertung einfließt.

Bitte beachten Sie, dass die Checkliste eine **dynamische Grundlage** ist, die im Laufe des Semesters angepasst oder erweitert werden kann. 
Zudem sind die Punkte der Checkliste **nicht gleichgewichtend**; einige Aspekte könnten schwerwiegender sein als andere, abhängig von den Anforderungen des jeweiligen Projekts.

Wenn bestimmte Punkte der Checkliste in Ihrem Projekt nicht umgesetzt werden, ist es erforderlich, dass Sie **begründet anführen, warum** diese für Ihr Beispiel nicht relevant sind.
Dies dient der Vollständigkeit und wird in der Dokumentation sowie der Bewertung berücksichtigt.

> **Wichtig:**
>
> * Nicht alle Punkte müssen umgesetzt werden.
> * Relevanz, Begründung und dokumentierte Entscheidungen sind Teil der Beurteilung.
> * Optional markierte Punkte können, müssen aber nicht integriert werden.
> * Ziel ist ein **funktionales, nachvollziehbares und erklärbares CI/CD-System**, das im TechDemo-Abgabegespräch vorgestellt wird.


## Checkliste für die eigene fortlaufende Übung / TechDemo in Continuous Delivery

### Einführung und Grundlagen (Basics)
* [x] Verständnis von Continuous Delivery und dessen Bedeutung
* [x] Unterschiede zwischen Continuous Integration, Continuous Delivery und Continuous Deployment
* [x] CI-Anti-Pattern identifiziert und reflektiert

### Deployment-Strategien (Basics)
* [x] Deployment-Strategien identifiziert (z. B. Blue/Green, Canary, Rolling Update)
* [ ] Rollback-Strategien beschrieben und getestet (optional)

### 10% Projekt Setup
* [x] Initialisierung des Repository (Git) → Blank Project + Projektname = *nachname*
* [x] Checkliste kopiert und versioniert
* [x] README mit Struktur, Verlinkungen und Hinweisen
* [x] `.gitignore` angepasst (nur relevante Dateien versioniert)
* [ ] Option: Zweites Repository für Übungen, Experimente, Beispiele
* [x] Projektstruktur dokumentiert (Ordnerstruktur, Branches, Workflowübersicht)
* [x] Badge/Statusanzeige der Pipeline im README

### 20% Automatisierung / Pipeline / Workflow Automation
* [x] Automatisierte Builds eingerichtet
* [x] Automatisierte Tests integriert
* [x] Automatisierte Deployments konfiguriert
* [x] Code-Qualitätsanalyse (Linting, statische Codeanalyse)
* [x] Pipeline-Visualisierung / Diagramm in Dokumentation
* [x] Benachrichtigungssystem für Pipeline-Status (z. B. GitHub Actions E-Mail, Slack, Teams)
* [x] Wiederholbarkeit des Builds überprüft
* [x] Automatische Versionierung (SemVer, Git Tagging)

### 10% Testing
* [x] Unit Tests automatisiert
* [x] Integrationstests implementiert (optional)
* [ ] End-to-End Tests eingerichtet (optional)
* [x] Test-Coverage erfasst und dokumentiert
* [ ] Fehlerhafte Builds aufgrund fehlgeschlagener Tests nachvollziehbar dokumentiert

### 20% Containerisierung
* [x] Nutzung von Docker oder ähnlicher Technologie
* [x] Integration der Container in Build-/Deploy-Pipeline
* [x] Container lokal reproduzierbar
* [x] Mehrstufige Builds oder Multi-Stage Dockerfiles
* [x] Sicherheitsüberprüfung der Images (z. B. Trivy, Snyk)
* [x] Container Registry mit Tagging-Strategie

### 10% Infrastruktur- und Konfigurationsmanagement
* [x] Template-Konfigurationsdateien versioniert
* [x] Sensible Daten ausgeschlossen (Secrets, Tokens)
* [x] Verwendung in Build-/Deploy-Pipeline
* [x] Infrastructure as Code (z. B. Terraform, Ansible, Docker Compose)
* [x] Environments definiert (Dev, Test, Prod)
* [x] Secrets sicher verwaltet (z. B. GitHub Secrets, Vault, .env-Dateien)

### 10% Sicherheit
* [x] Zugangsdaten sicher hinterlegt
* [x] Automatisierte Sicherheitstests integriert (z. B. OWASP ZAP, npm audit)
* [x] Dependency-Scanning eingerichtet
* [x] Sicherheitsberichte in Pipeline eingebunden
* [x] Security-Gates definiert (Build stoppt bei kritischen Findings)

### Datenbanken (optional)
* [ ] Automatisierte Migrationen
* [ ] Backup-/Restore-Prozess dokumentiert
* [ ] Datenbank-Seeding oder Testdatenstrategie

### 20 % Individuelle Schwerpunkte

Dieser Abschnitt bewertet **eigenständige, individuelle Erweiterungen** über den Pflichtumfang hinaus.
Hier soll sichtbar werden, wo Sie **eigene Interessen, Vertiefungen oder Spezialisierungen** eingebracht haben.

* [x] Individueller Schwerpunkt definiert und im README beschrieben
* [x] Technische Umsetzung dokumentiert (z. B. spezielles Tool, Framework, Technologieeinsatz)
* [x] Eigenständige Problemstellung gelöst oder besonderes Feature umgesetzt
* [x] Relevanz des Schwerpunkts für das Gesamtsystem erklärt
* [x] Erweiterung im Abgabegespräch vorführbar

### Abschluss und Dokumentation  
* [x] Projekt-Dokumentation vervollständigt
* [ ] Branching-Strategie dokumentieren: Definiere eine Branching-Strategie (z. B. GitFlow) und dokumentiere die Entscheidungsfindung.
* [x] Pipeline-Dokumentation: Erstelle eine vollständige technische Dokumentation deiner CI/CD-Pipeline, einschließlich aller verwendeten Tools, Skripte und Konfigurationen.
* [x] Build Pipeline spezifizieren: Stelle sicher, dass alle Schritte der CI/CD-Pipeline klar definiert sind, inklusive Test-, Build- und Deployment-Schritte.