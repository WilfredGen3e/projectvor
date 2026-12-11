"""Dutch names from before the English data format (ADR 0013).

This module deliberately holds the old Dutch words. Everything else in Vör is English. It is used by
`migration_v2` (conversion of `vor.yaml`, the brain and the state files) and by `skills.tool_name`
(skills written by an older Vör or from stale memory may still name an old MCP tool).

Also kept on purpose: the CLI accepts `vor migreer` and `vor units --herstart-brug`. The `vor update` that updates an
installation from before ADR 0013 is still the old process, and it starts those two commands on the new code.
Remove both aliases once every installation has passed version 2.
"""

from __future__ import annotations

TOOL_NAMES = {
    "onthoud": "remember", "zoek": "search", "lees": "read", "bevestig": "confirm", "relateer": "relate",
    "conflicten": "conflicts", "los_conflict": "resolve_conflict", "vergeet": "forget", "dagboek": "journal",
    "zoek_gesprek": "search_conversations", "zoek_skill": "search_skills", "plan_taak": "schedule_task",
}

# ---------------------------------------------------------------- vor.yaml

YAML_KEYS = {
    "versie": "version", "naam": "name", "taal": "language", "tijdzone": "timezone", "eenheden": "units",
    "toon": "tone", "tegenspraak": "pushback", "over_gebruiker": "about_user", "werkwijze": "workflow",
    "kaders": "scopes", "kennis_per_vraag": "knowledge_per_query", "onthoud_herinnering": "remember_reminder",
    "autonomie": "autonomy", "proactief": "proactive", "profielen": "profiles", "koppelingen": "links",
    "paden": "paths",
}
WORKFLOW_KEYS = {"stap_voor_stap": "step_by_step", "eerlijk_over_onzekerheid": "honest_about_uncertainty",
                 "verbanden_leggen": "make_connections", "avond_formaat": "evening_layout"}
BUDGET_KEYS = {"melden_vanaf": "notify_from", "leren_per_week": "learning_per_week",
               "achtergrond_stopt_bij": "background_stops_at", "zevendaags": "seven_day", "vijfuurs": "five_hour"}
PROACTIVE_KEYS = {"avondvraag": "evening_question", "stilte": "quiet_hours", "max_berichten_per_dag": "max_messages_per_day"}
PROFILE_KEYS = {"naam": "name", "kaders": "scopes", "toon": "tone", "taal": "language", "over": "about"}
PATH_KEYS = {"beheer": "admin", "profielen": "profiles", "staat": "state"}
TONES = {"Kort maar warm": "Short but warm", "Kort en zakelijk": "Short and businesslike",
         "Uitgebreid en uitleggend": "Extensive and explanatory"}
PUSHBACK = {"altijd": "always", "belangrijk": "important", "op_verzoek": "on_request"}
AUTONOMY = {"uit": "off", "voorstel": "proposal", "proef": "trial"}
LANGUAGES = {"Nederlands": "Dutch"}

# ---------------------------------------------------------------- brain

DIRS = {"kennis": "knowledge", "voorkeuren": "preferences", "inzichten": "insights", "beslissingen": "decisions",
        "lessen": "lessons", "mensen": "people", "projecten": "projects", "bronnen": "sources",
        "dagboek": "journal", "archief": "archive", "profielen": "profiles"}
NOTE_KEYS = {
    "schema_versie": "schema_version", "titel": "title", "kader": "scope", "onderwerpen": "topics",
    "synoniemen": "synonyms", "zekerheid": "certainty", "bevestigingen": "confirmations",
    "tegenbewijs": "counter_evidence", "herkomst": "origin", "aangemaakt": "created",
    "laatst_bevestigd": "last_confirmed", "laatst_gebruikt": "last_used", "bronnen": "sources",
    "relaties": "relations", "vervangen_door": "superseded_by",
}
TYPES = {"kennis": "knowledge", "voorkeur": "preference", "inzicht": "insight", "beslissing": "decision",
         "les": "lesson", "persoon": "person", "bron": "source", "dagboek": "journal"}
STATUSES = {"actief": "active", "tegenbewijs": "counter_evidence", "vervangen": "superseded",
            "samengevoegd": "merged", "gearchiveerd": "archived"}
ORIGINS = {"gebruiker_expliciet": "user_explicit", "gebruiker_terloops": "user_casual", "extern": "external",
           "afgeleid": "derived"}
RELATION_KEYS = {"soort": "kind", "doel": "target"}
RELATION_KINDS = {"hoort_bij": "belongs_to", "over": "about", "ondersteunt": "supports", "weerspreekt": "contradicts",
                  "volgt_uit": "follows_from", "vult_aan": "complements", "vervangt": "replaces",
                  "besloten_op_basis_van": "decided_based_on"}
SOURCE_PREFIXES = {"gesprek:": "conversation:", "afgeleid:": "derived:"}
CONFIG_KEYS = {
    "schema_versie": "schema_version", "startwaarden": "start_values", "versterkingsfactor": "reinforcement_factor",
    "expliciet_minimum": "explicit_minimum", "halveringstijden": "half_lives", "archief": "archive",
    "drempel": "threshold", "dagen_onbruik": "days_unused", "onderwerpen": "topics",
    "sterk_drempel": "strong_threshold", "tegenbewijs_drempel": "counter_evidence_threshold",
    "gelijkenis_drempel": "similarity_threshold", "dubbel_drempel": "duplicate_threshold",
    "relatiesoorten": "relation_kinds", "kaders": "scopes",
}
CONFIG_KEYS = {**CONFIG_KEYS, **ORIGINS, **TYPES}   # keys under start_values and half_lives are origins and types
LOG_KEYS = {
    "actie": "action", "door": "by", "vraag": "query", "zekerheid_na": "certainty_after",
    "zekerheid_voor": "certainty_before", "herkomst": "origin", "doel": "target", "gearchiveerd": "archived",
    "gebruik": "usage", "reden": "reason", "tekens": "chars", "soort": "kind", "bron": "source", "profiel": "profile",
    "onderwerp": "topic", "bestand": "file",
}
LOG_ACTIONS = {
    "aanmaak": "creation", "nieuw": "creation", "zelfde": "same", "aanvulling": "addition", "tegenspraak": "pushback",
    "herstel": "restore", "bevestig": "confirm", "lees": "read", "zoek": "search", "relateer": "relate",
    "besluit_conflict": "decision_conflict", "vergeet": "forget", "dagboek": "journal", "inbox_verwerkt": "inbox_processed",
    "samenvoeg": "merge", "archiveer": "archive", "slaapfase": "sleep_phase", "kaart": "card", "kaart-wis": "card-clear",
}
LOG_ACTORS = {"gebruiker": "user", "archivaris": "archivist", "slaapfase": "sleep_phase", "leraar": "teacher",
              "curator": "curator", "kaartmaker": "cardmaker"}
INBOX_KEYS = {"ontvangen": "received", "bron": "source", "profiel": "profile", "kaders": "scopes"}
BRAIN_FILES = {"teller.json": "counter.json", "profielkaart.md": "profile-card.md",
               "gegenereerd.yaml": None, "slaapfase.json": None, "schrijf.lock": None, "index.db": None}

# ---------------------------------------------------------------- state files (/var/lib/vor)

STATE_FILES = {
    "koppelingen.json": "links.json", "koppelingen.lock": "links.lock", "sessies.json": "sessions.json",
    "leerbudget.jsonl": "learn-budget.jsonl", "leerbudget-lopend.json": "learn-budget-running.json",
    "limiet.json": "limit.json", "avondvraag.json": "evening-question.json", "waak.json": "watch.json",
    "leer-meldingen.json": "learn-notifications.json",
}
LINK_KEYS = {"koppelingen": "links", "venster": "window", "wachtend": "waiting", "profiel": "profile",
             "gekoppeld": "linked", "sleutel": "key", "sinds": "since", "tot": "until"}
SESSION_KEYS = {"dag": "day", "beurten": "turns"}
TASK_KEYS = {"tekst": "text", "wanneer": "when", "volgende": "next_run"}
DAYS = {"ma": "mon", "di": "tue", "wo": "wed", "do": "thu", "vr": "fri", "za": "sat", "zo": "sun"}
BUDGET_LOG_KEYS = {"tijd": "time", "taak": "task", "soort": "kind", "punten": "points"}
BUDGET_KINDS = {"leren": "learning", "onderhoud": "maintenance"}
LIMIT_KEYS = {"bijgewerkt": "updated", "vensters": "windows", "soort": "kind", "procent": "percent"}
EVENING_KEYS = {"tijd": "time", "tekst": "text"}
WATCH_SIGNALS = {"storing:brug": "outage:bridge", "storing:slaapfase": "outage:sleep_phase"}
SKILL_META_KEYS = {
    "behouden": "kept", "bewijs": "evidence", "door": "by", "gearchiveerd": "archived", "gebruikt": "used",
    "gemaakt": "made", "klasse": "tier", "laatst_gebruikt": "last_used", "proef_tot": "trial_until", "reden": "reason",
    "verbeterd": "improved", "herkomst": "origin", "bron_versie": "source_version", "rapport": "report",
}
SKILL_DIRS = {"actief": "active", "concepten": "drafts", "archief": "archive"}
REFUSED_KEYS = {"naam": "name", "bewijs": "evidence", "reden": "reason", "tijd": "time"}
EVAL_DIRS = {"toets": "evals", "resultaten": "results"}
EVAL_QUESTION_KEYS = {"vraag": "query", "verwacht": "expected", "notitie": "note"}
EVAL_RESULT_KEYS = {
    **EVAL_QUESTION_KEYS, "tijd": "time", "versie": "version", "modus": "mode", "vragen": "questions",
    "antwoord": "answer", "oordeel": "verdict", "rang": "rank", "treffers": "hits", "duur": "duration",
    "kosten": "cost", "beurten": "turns", "invoer": "input", "uitvoer": "output", "cache_gelezen": "cache_read",
    "cache_gemaakt": "cache_made", "verbruik": "consumption", "bestand": "file",
}
EVAL_MODES = {"draai": "run", "zoek": "search"}
USAGE_KEYS = {"tijd": "time"}
UPDATE_STATUS_KEYS = {"gecontroleerd": "checked", "achter": "behind", "nieuw": "new", "fout": "error", "versie": "version"}
USER_STATE_FILES = {"vorige-versie": "prior-version", "migratie.json": "migration.json",
                    "kennis-per-vraag": "knowledge-per-query"}

# ---------------------------------------------------------------- systemd

UNITS = {
    "vor-brug.service": "vor-bridge.service", "vor-slaapfase.service": "vor-sleep-phase.service",
    "vor-slaapfase.timer": "vor-sleep-phase.timer", "vor-avondvraag.service": "vor-evening-question.service",
    "vor-avondvraag.timer": "vor-evening-question.timer", "vor-waak.service": "vor-watch.service",
    "vor-waak.timer": "vor-watch.timer",
}

# Marker that `vor apply` wrote into generated files before ADR 0013; apply still recognises such files to clean them up.
MARKER = "Gegenereerd door `vor apply`"
