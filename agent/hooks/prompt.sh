#!/usr/bin/env bash
# UserPromptSubmit-hook: zet het geheugen dat bij dit bericht past in dezelfde beurt (F-31, ADR 0008).
# Wat deze hook op stdout schrijft, krijgt Claude als context mee. De hook mag nooit een bericht blokkeren:
# bij elke fout doet hij niets en eindigt hij met exit 0.
command -v vor-hook >/dev/null 2>&1 && vor-hook 2>/dev/null
exit 0
