# Admin page and export (phase 3)

One static HTML page, generated every night by the sleep phase from the SQLite index and the log.
No web server or process of its own; nginx serves the file.

Contents (see PRD, sections Admin page and Memory monitoring):

- Overview: notes per type and scope, certainty distribution, growth per week
- Usage: active and unused memory (%), top topics, hit rate, knowledge gaps
- Inflow: new knowledge per source, outcome distribution, archive in/out
- Attention: open conflicts, counter-evidence, nearly archived
- Health: services, last sleep phase, last Proxmox backup
- Consumption: tool calls per day and per tool
- Export: download of the last seven exports of `vor-brain` (`.tar.gz`)

Output: `/var/www/vor/index.html` and `/var/www/vor/export/`.
