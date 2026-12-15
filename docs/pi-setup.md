# Setting up the Pi

First-time setup takes about 30 minutes, most of it waiting on downloads. After that, getting a
change onto the frame is one command from Windows (see [Everyday updates](#everyday-updates)).

**You need:** the Pi, the Inky Impression 7.3", a microSD card (8 GB or more) and a way to plug it
into this PC, the power bank and its cable, and Wi-Fi that both this PC and the Pi can join.

## 1. Make an SSH key on Windows (once)

The key lets this PC log in to the Pi without a password, which is what makes the one-command
deploy work. In PowerShell:

```powershell
ssh-keygen -t ed25519          # press Enter at every prompt
Get-Content ~\.ssh\id_ed25519.pub   # the public key: you will paste this into Imager
```

## 2. Flash the microSD card

1. Install **Raspberry Pi Imager** from raspberrypi.com/software and open it.
2. **Device:** your Pi model. **OS:** Raspberry Pi OS (other) → **Raspberry Pi OS Lite (64-bit)**.
   Lite has no desktop, which the frame doesn't need, and it boots faster and draws less power.
   **Storage:** the microSD card.
3. When Imager offers to customise the OS, say yes and set:
   - **Hostname:** `moviequotes`
   - **Username and password:** your choice. Note the username; you need it in step 4.
   - **Wi-Fi:** your network name and password, and your country. (A Pi Zero 2 W joins
     2.4 GHz networks only.)
   - **Time zone** and keyboard layout.
   - **SSH:** turn it on, choose public-key authentication, and paste the key from step 1.
   - **Raspberry Pi Connect:** turning it on here signs the Pi in to your Raspberry Pi ID
     straight away. If you leave it off, setup turns it on in step 5 and you sign in then.
4. Write the card and wait for it to verify.

**No microSD reader?** A Pi 4 can do this itself: with the blank card in, Ethernet plugged in, and a
monitor and keyboard attached, power on (holding Shift if needed) to start Network Install,
which runs Imager on the Pi. Choose password authentication for SSH there, then send your key
from Windows once the Pi is up:
`type ~\.ssh\id_ed25519.pub | ssh <user>@moviequotes.local "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"`.
A USB flash drive also works in place of the card: flash it on Windows and the Pi 4 boots from it.

## 3. Put it together

With **nothing powered**:

1. Push the microSD card into the Pi.
2. Press the Inky Impression onto the Pi's 40-pin header, every pin in a socket and the board
   sitting flat. (A Pi Zero needs header pins on it; the "WH" version has them already.) Fit the
   standoffs that came with the display so the board can't rock.
3. Plug the power bank into the Pi's power port (USB-C on a Pi 4/5, the micro-USB port marked
   PWR on a Pi Zero).

Plug and unplug the display only with the power off.

The first boot takes a couple of minutes while the Pi sets itself up and joins Wi-Fi. The panel
stays blank (or keeps whatever image it had) until the app runs.

## 4. Connect from Windows

Add a short name for the Pi to `~\.ssh\config` (create the file if it doesn't exist), with your
username from step 2:

```
Host moviequotes
    HostName moviequotes.local
    User <your-username>
```

Then check you can log in (type `yes` the first time, to trust the Pi):

```powershell
ssh moviequotes
exit
```

If `moviequotes.local` isn't found, give it a minute more, or look the Pi up in your router's
list of devices and put its IP address in `HostName` instead.

## 5. Install the app on the Pi

If you have his Letterboxd export, put `ratings.csv` in `data\` first (see Ratings in the README);
it is copied to the Pi with the app. Then, from the repo folder:

```powershell
.\scripts\deploy.ps1 -Setup
ssh -t moviequotes sudo reboot
```

`-Setup` copies the app over and runs `scripts/pi-setup.sh` on the Pi, which:

- installs Python's venv tools,
- turns on SPI and I2C (the panel's data line and the chip that tells `inky` which display it is),
- adds `dtoverlay=spi0-0cs` to `/boot/firmware/config.txt`, which `inky` needs to drive the
  panel's chip-select pin itself,
- makes `~/pi-movie-quotes/.venv` with `requirements.txt` plus Pimoroni's `inky` library,
- installs a `moviequotes` service that starts the frame at every boot and restarts it if it
  crashes,
- turns on Raspberry Pi Connect, so you can reach the Pi from a browser once it's at your
  brother's,
- links the folder to the GitHub repo, so it can update itself from there
  (see [Updating it at his place](#updating-it-at-his-place)).

The reboot turns SPI on. About a minute after the Pi comes back, the first quote starts drawing;
a Spectra 6 refresh flashes for 20–30 seconds before the image settles. To watch what it's doing:

```powershell
ssh -t moviequotes journalctl -u moviequotes -f    # Ctrl+C to stop
```

Then check that the Pi is signed in to Raspberry Pi Connect:

```powershell
ssh moviequotes rpi-connect status
```

If it says `Signed in: yes` (it will if you turned Connect on in Imager), you're done. If not,
run `ssh -t moviequotes rpi-connect signin`: it prints a link to open on this PC, where you sign
in with (or create) a Raspberry Pi ID and name the device. Turn on two-factor authentication for that account, since it can open a shell on the Pi.
The Pi then shows up at connect.raspberrypi.com, and **Remote shell** there gives you a
terminal on it from anywhere.

## Everyday updates

Work on Windows as usual: change the code or `config.toml`, try it in the emulator window
(`python -m moviequotes`). When it looks right:

```powershell
.\scripts\deploy.ps1          # copy and restart: a new quote draws in about 30 s
.\scripts\deploy.ps1 -Logs    # same, then follow the log
```

It copies the working folder as it is, so nothing needs to be committed or pushed first. Each
deploy:

- replaces `moviequotes/`, `assets/`, `scripts/` and `deploy/` on the Pi, and copies
  `config.toml`, `requirements.txt` and `data/` (ratings export and OMDb key),
- leaves the Pi's own quote, ratings and poster caches and its `.venv` alone,
- reinstalls Python packages only when `requirements.txt` changed,
- sets `display = "inky"` in the Pi's copy of `config.toml`, so the file in the repo stays on
  `"preview"`,
- restarts the frame, so the change shows right away.

Handy commands:

| To | Run |
| --- | --- |
| Follow the log | `ssh -t moviequotes journalctl -u moviequotes -f` |
| Show a new quote now | `ssh -t moviequotes sudo systemctl restart moviequotes` |
| Stop the frame | `ssh -t moviequotes sudo systemctl stop moviequotes` |
| Shut the Pi down before unplugging | `ssh -t moviequotes sudo poweroff` |

## Before it goes to your brother's

1. **Add his Wi-Fi.** The Pi keeps every network it knows and joins whichever is in range. Over
   SSH (`ssh moviequotes`), with his network's exact name and password:

   ```bash
   sudo nmcli connection add type wifi ifname wlan0 con-name brother \
       ssid "His Network Name" wifi-sec.key-mgmt wpa-psk wifi-sec.psk "his-password"
   ```

   This can't be tested from your place, so check the name and password with him carefully. A
   typo means the frame arrives offline. It keeps showing quotes from its cache, but you can't
   reach it until someone fixes the Wi-Fi.
2. **Check Connect works:** at connect.raspberrypi.com the Pi shows as online, and
   **Remote shell** opens a terminal.
3. **Copy his ratings over:** put the latest `ratings.csv` in `data\` and run
   `.\scripts\deploy.ps1`. Git doesn't carry it, so this is the only way it gets to the Pi.
   After that his RSS feed keeps the ratings fresh.
4. **Push your latest work to GitHub**, so updates at his place start from what's on the frame.
5. **Shut down cleanly:** `ssh -t moviequotes sudo poweroff`. The last quote stays on screen.

At his place, plug it into a wall adapter (5 V / 3 A USB-C) rather than the power bank. It
starts showing quotes on its own about a minute after power-on.

## Updating it at his place

`deploy.ps1` only reaches the Pi on your own network. Away from home, updates come from GitHub:

1. Commit and push to `main`, after testing in the emulator as usual.
2. Open connect.raspberrypi.com → the Pi → **Remote shell**, and run:

   ```bash
   bash ~/pi-movie-quotes/scripts/pi-pull.sh
   ```

It pulls `main`, reinstalls packages if `requirements.txt` changed, and restarts the frame. It
takes exactly what's on GitHub: anything changed on the Pi itself in the repo's files is
discarded, while `data/`, the caches and `.venv` are kept.

Remote shell is also how you check on it: `journalctl -u moviequotes -n 50` for the log,
`sudo systemctl restart moviequotes` for a new quote now.

## Running on the power bank

- **Shut down before unplugging** when you can (`sudo poweroff`, then wait for the green light to
  stop blinking). Pulling power mid-write can corrupt the microSD card. The e-ink keeps the last
  quote on screen with no power at all.
- **Some power banks switch themselves off** when the current draw is low, thinking nothing is
  plugged in. A Pi Zero 2 W idles low enough to trigger this. If the Pi dies after a few minutes
  or hours, look for an "always on" or "low current" mode on the bank.
- **How long it lasts:** a Pi 4 draws about 3 W even idle, so a 10,000 mAh bank runs it for
  roughly 8–10 hours. Fine for setup; for the frame's real home, use a wall adapter.
- **Under-voltage:** if the log or `dmesg` warns about under-voltage, or
  `vcgencmd get_throttled` prints anything but `throttled=0x0`, the bank or cable can't supply
  enough current. A Pi 5 in particular wants more than most banks give.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Woah there, some pins we need are in use!` | The `dtoverlay=spi0-0cs` line is missing or the Pi hasn't rebooted since setup. Run `.\scripts\deploy.ps1 -Setup` again, then reboot. |
| `No EEPROM detected` / display not found | Power off and reseat the display on the header; check I2C is on (`sudo raspi-config nonint get_i2c` prints `0`). |
| `ssh: Could not resolve hostname` | Use the Pi's IP address in `~\.ssh\config` (see step 4). |
| `WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED` after re-flashing the card | Expected: the new install has a new identity. `ssh-keygen -R moviequotes.local`, then connect again. |
| `running scripts is disabled on this system` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, once. |
| `No .venv on the Pi yet` | The first-time setup hasn't run: `.\scripts\deploy.ps1 -Setup`. |
| The service keeps restarting | `ssh -t moviequotes journalctl -u moviequotes -n 50` shows the error. |
| The Pi doesn't show in Raspberry Pi Connect | Over SSH: `rpi-connect status`; if it's off, `rpi-connect on`, and if it isn't signed in, `rpi-connect signin`. |
