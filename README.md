# PadBoard

An on-screen Xbox 360 controller for Windows. It's like the On-Screen Keyboard, but for a gamepad: click the buttons and drag the sticks, and games see a real controller. Clicking it never takes focus away from the game.

![PadBoard](assets/screenshot.png)

## Features

- Every Xbox 360 control: A/B/X/Y, bumpers, triggers, D-pad with diagonals, Start, Back, Guide, L3/R3 and both sticks
- Never takes focus, always on top
- **HOLD** mode: buttons stay down until clicked again, and sticks stay where you leave them. Turning it off releases everything.
- Right-click holds a single control without switching modes
- Adjustable opacity and size; remembers both, plus its position

## Requirements

- Windows 10 or 11, 64-bit
- The [ViGEmBus driver](https://github.com/nefarius/ViGEmBus/releases/latest). It's end-of-life but still works. PadBoard tells you if it's missing.

## Run

Download `PadBoard.exe` from [Releases](https://github.com/qweeren/PadBoard/releases/latest) and start it. The exe isn't signed, so SmartScreen may warn you the first time.

From source, with Python 3.10 or newer:

```powershell
git clone https://github.com/qweeren/PadBoard
cd PadBoard
pip install -r requirements.txt
python padboard.py
```

To build the exe, run `pip install pyinstaller`, then `.\build.ps1`.

## Limits

- Games in exclusive fullscreen cover it. Use borderless or windowed mode.
- Games that lock the mouse cursor won't let you reach it.
- Guide opens the Xbox Game Bar if Windows is set to do that, and the bar covers PadBoard until you close it.
- It shows up as an Xbox 360 controller, not a PlayStation one.
- Triggers are fully pressed or released, nothing in between.

## License

[MIT](LICENSE). `vendor/ViGEmClient.dll` is from [ViGEmClient](https://github.com/nefarius/ViGEmClient), also [MIT](vendor/ViGEmClient-LICENSE.txt).
