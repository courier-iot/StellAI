# Translations

One file per language: `es.json` (Spanish), `fr.json` (French), `de.json` (German), `pt.json` (Portuguese),
`ja.json` (Japanese), `zh.json` (Chinese, simplified). English is the source and the default, so it has no file.

Each file maps the English text, exactly as it appears in the web chat, the phone app or the StellAI window, to
its translation. `_language` is the language's own name, shown in the language pickers. Text that isn't in a
file stays in English, so a missing line never breaks anything.

To add or fix a translation: change the line, run `python3 server/build_hub.py` (the hub carries the files
inside it), and the phone app picks them up on its next build. `tests/test_i18n.py` checks that every
language has the same lines and that none is empty.

To add a language: copy `es.json` to `<code>.json`, translate every value, and add the code to
`LANGUAGES` in `server/hub/59_language_and_support.py`, `I18n.SUPPORTED` in the app and `LANGS` in
`server/stellai_panel.py`.
