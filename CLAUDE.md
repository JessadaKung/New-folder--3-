# Claude Project Notes

This repository contains the CookieRun automation bots that are needed for the
current GUI workflow. Keep runtime output, emulator screenshots, logs, caches,
and exported Discord data out of Git.

## Main entry point

- `bot_farm/farm_coins/farm_gui.py` is the main PySide6 GUI.
- Run it from `bot_farm/farm_coins` with:

```powershell
python -m pip install -r requirements.txt
python farm_gui.py
```

## Supporting bots used by the GUI

- `bot send heart/bot.py` is started by the `SEND HEART` button.
- `bot Gift Draw/bot.py` is started by the `GIFT DRAW` button.
- `WAIT ADD MENU` is currently disabled in the GUI, so the friend-add bot is not
  part of this trimmed GitHub set.

## Image assets

The screen matcher depends on image templates in these folders:

- `bot_farm/farm_coins/img_farm_origin`
- `bot_farm/farm_coins/img_farm`
- `bot_farm/farm_coins/img_new_error`
- `relic` and `relic_origin`
- `reconnection` and `reconnection_origin`
- `bot send heart/img` and `bot send heart/img_origin`
- `bot Gift Draw/Gift Draw` and `bot Gift Draw/Gift Draw origin`

Do not rename these directories casually; paths with spaces are used by the
current code.

## Runtime files

The bot writes config, logs, OCR crops, screenshots, and result exports under
`state/`. These are local runtime files and should stay untracked.

## External requirements

- Windows
- LDPlayer or another Android emulator with ADB
- Python 3.11+ recommended
- `ADB_PATH` and `ADB_SERIAL` can be set through the GUI or environment
- EasyOCR may download its model on first OCR use

