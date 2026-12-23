# Playbooks Operativi

Questa cartella raccoglie i **playbook riutilizzabili** per flussi operativi ripetitivi e cross-progetto.
Ogni documento descrive un metodo autonomo, indipendente dalla cronologia della singola sessione, pronto per essere sincronizzato in futuro su un repository o server remoto condiviso.

## Indice

| Playbook | Scopo | Stato |
|---|---|---|
| [visual-to-token-to-code.md](visual-to-token-to-code.md) | Restyling UI atomico e deterministico basato su Design Vision Pack (`tokens.json`, mockup di riferimento, invarianti Playwright e WCAG 2.1 AA) | In validazione su Junto (`aurora-glass`) |

## Convenzioni

- Un file Markdown per ogni workflow ripetibile, con nome in `kebab-case.md`.
- Nessun percorso assoluto dipendente dalla macchina locale e nessun dato sensibile.
- Aggiornare la sezione *Registro Learnings* del playbook al termine di ogni adozione sul campo.
