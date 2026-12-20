python -m PyInstaller --noconfirm --onefile --windowed --name PadBoard `
    --icon assets/icon.ico `
    --add-data "assets/icon.ico;assets" `
    --add-binary "vendor/ViGEmClient.dll;vendor" `
    padboard.py
