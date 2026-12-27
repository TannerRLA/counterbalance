# CounterBalance

**Bills and debts on the kitchen counter.** CounterBalance is a small household budget that lives on a tablet (or any browser) on your home network. You check off bills, see what is due and what is left after each payday, keep a history, track card balances and see when the debt will be gone.

- **Private.** It runs on a computer in your house. No accounts, no cloud, no analytics, no outside calls. Your data is one file you can back up.
- **Built for a shared tablet.** Big touch targets, a PIN, red and yellow alerts for bills that are due, and an optional chime.
- **Handles real pay.** Pay differs every check (taxes, 401k, overtime), so you set a pay *schedule* and confirm the real amount a few days before each payday.
- **One install = one household.**

Two ways to run it:

| | Docker | Raspberry Pi appliance |
|---|---|---|
| Good for | Any always-on computer, NAS or home server (Mac, Windows, Linux, or a Pi) | A dedicated little box you plug in next to the router |
| Setup time | About 5 minutes | About 30 minutes |
| Wi-Fi setup page on the box | No (the host computer is already on your network) | Yes: it opens its own setup network if the Wi-Fi is lost |
| Jump to | [Docker](#run-it-with-docker) | [Raspberry Pi](#run-it-on-a-raspberry-pi) |

> **Status:** private project, no licence yet (all rights reserved). The Docker setup and the app are tested. The Raspberry Pi installer is written from a unit that runs this same code every day, but it has not yet been run start to finish on a freshly flashed Pi, so read the script before you run it and report anything odd.

---

## Contents

1. [Run it with Docker](#run-it-with-docker)
2. [Run it on a Raspberry Pi](#run-it-on-a-raspberry-pi)
3. [First run: Get started](#first-run-get-started)
4. [Put it on the tablet](#put-it-on-the-tablet)
5. [HTTPS and the "Not secure" warning](#https-and-the-not-secure-warning)
6. [Backups, upgrades, removal](#backups-upgrades-removal)
7. [Troubleshooting](#troubleshooting)
8. [How it works, and development](#how-it-works-and-development)

---

## Run it with Docker

### 1. Install Docker

- **Mac or Windows:** install [Docker Desktop](https://www.docker.com/products/docker-desktop/), start it, and wait until it says it is running.
- **Linux:** install Docker Engine and the Compose plugin ([official steps](https://docs.docker.com/engine/install/)). Then `sudo usermod -aG docker $USER` and log out and back in.
- **Raspberry Pi or other ARM computer:** the same Linux steps work. The image builds on the machine you run it on, so no special image is needed.

Check it: `docker compose version` should print a version.

### 2. Get the code

```
git clone https://github.com/TannerRLA/counterbalance.git
cd counterbalance
```

This is a private repository, so Git will ask you to sign in (use a GitHub personal access token as the password, or set up an SSH key). If you were sent a zip file instead, unzip it and open a terminal in that folder.

### 3. Set your time zone

Create a file called `.env` next to `docker-compose.yml`:

```
TZ=America/Chicago
```

Use [your own zone name](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones). This matters: due dates and "today" roll over at *your* midnight, not UTC's. The default is `America/Los_Angeles`. Optional settings in the same file:

| Setting | Default | What it does |
|---|---|---|
| `TZ` | `America/Los_Angeles` | Your time zone |
| `CB_PORT` | `8080` | The port the app listens on |
| `CB_HOST` | `localhost` | The name you type for HTTPS (see below) |

### 4. Start it

```
docker compose up -d
```

The first run builds the image (a minute or two). Then open:

- On the computer itself: `http://localhost:8080`
- From a tablet or phone on the same Wi-Fi: `http://<computer-name-or-IP>:8080` (find the address in the computer's network settings, for example `http://192.168.1.20:8080`)

The first screen asks you to **choose a PIN**, then **Get started** walks you through the rest (see [First run](#first-run-get-started)).

### Everyday commands

```
docker compose ps                 # is it running? (look for "healthy")
docker compose logs -f            # watch the log
docker compose stop               # stop (data is kept)
docker compose up -d              # start again
docker compose down               # remove the container (data is kept)
```

Your data lives in a Docker volume named `counterbalance-data` (the database and photos). It survives restarts, rebuilds and upgrades. `docker compose down -v` **deletes it**, so do not add `-v` unless you mean it.

The container restarts by itself after a reboot (`restart: unless-stopped`) as long as Docker starts at boot.

---

## Run it on a Raspberry Pi

This sets up a dedicated box. Plug it in, and it serves the app on your network. If its Wi-Fi ever disappears (new router, new password), it opens its own **CounterBalance-Setup** network and a phone can give it the new Wi-Fi details.

**You need:** a Raspberry Pi (a Zero 2 W is plenty; any Pi 3, 4 or 5 also works), a microSD card (16 GB or more), a power supply, and a computer to prepare the card. Pi Zero models have **2.4 GHz Wi-Fi only**.

### 1. Flash the operating system

1. Install **Raspberry Pi Imager** on your computer.
2. Choose your Pi model, then **Raspberry Pi OS Lite (64-bit)**. It has no desktop, which is what you want.
3. Click the gear / **Edit settings** and fill in:
   - **Hostname:** `counterbalance` (you will reach it at `counterbalance.local`)
   - **Username and password:** your choice. Remember them.
   - **Wi-Fi:** your home network name and password, and your country.
   - **Time zone:** yours.
   - **Services:** enable **SSH** (password login is fine).
4. Write the card, put it in the Pi, and plug the Pi in. Wait 2 to 3 minutes for the first boot.

### 2. Connect and copy the code

From your computer's terminal (Windows 10+ and macOS have `ssh` built in):

```
ssh YOURUSER@counterbalance.local
```

If `.local` names do not work on your network, use the Pi's IP address from your router's device list.

Now get the code onto the Pi. The easiest way for a private repository is to copy the folder from your computer. **On your computer** (not the Pi), from the folder that holds the code:

```
rsync -a --exclude .git ./ YOURUSER@counterbalance.local:counterbalance-src/
```

(Or clone the repository on the Pi with `git clone` and a GitHub token, the same as in the Docker steps.)

### 3. Run the installer

On the Pi:

```
cd ~/counterbalance-src
sudo sh deploy/install_pi.sh
```

Use `sudo sh deploy/install_pi.sh --no-wifi` instead if the Pi is plugged into the router with a cable and you do not want the Wi-Fi setup hotspot. The installer:

- installs Python tools and creates a private Python environment,
- puts the program in `~/counterbalance` and your data in `~/counterbalance-data`,
- creates and starts a `counterbalance` service (port 80), and, unless you used `--no-wifi`, a `counterbalance-wifi` watchdog plus the permission rule that lets it manage Wi-Fi,
- makes everything start by itself after a power cut.

It is safe to run again later: it updates the code and never touches your data. Read `deploy/install_pi.sh` first if you like; it is short.

### 4. Open it

On a phone or tablet on the same Wi-Fi go to **`http://counterbalance.local`**. Choose a PIN, then follow [Get started](#first-run-get-started).

### The Wi-Fi setup hotspot (default install)

If the Pi cannot reach your Wi-Fi for about 90 seconds, it creates a network called **CounterBalance-Setup**. The password is in the file `~/counterbalance-data/hotspot.json` (`cat ~/counterbalance-data/hotspot.json` over SSH, or look it up before you hand the box to someone). On a phone:

1. Join **CounterBalance-Setup**.
2. A sign-in page opens by itself. If it does not, open a browser and go to `http://10.42.0.1`.
3. Pick the home Wi-Fi, type its password, and tap Connect.
4. The box joins the Wi-Fi and stops its own network. Reconnect the phone to the home Wi-Fi and open `http://counterbalance.local`.

While the hotspot is up it retries the saved Wi-Fi every 3 minutes, so it recovers by itself when a router comes back.

### Optional: HTTPS on the Pi

See [HTTPS](#https-and-the-not-secure-warning) below.

### Updating the Pi

Copy the new code over as in step 2, then run `sudo sh deploy/install_pi.sh` again.

### Optional: remote help

Settings has a **Support access** switch. It only works if [Tailscale](https://tailscale.com) is installed and signed in on the Pi, and it lets the owner of that Tailscale network SSH in. It is off unless you turn it on, and the household controls it.

---

## First run: Get started

The first time you open the app it asks you to **choose a PIN** (4 to 8 digits). Every other tablet or phone asks for it once, then stays signed in for 30 days.

Then **Get started** walks you through eight short steps. You can skip it and return any time from **Settings, Get started**.

1. **Welcome.** Explains the steps and when alerts start.
2. **Connection check.** Tests that this device can reach the app, shows the address to use on other devices, checks that the date and time zone agree, and tells you whether the connection is secure. On a Raspberry Pi it also shows the Wi-Fi network and lets you change it.
3. **Your monthly bills.** Rent, insurance, phone and so on. Each one appears automatically every month.
4. **Your debts.** Cards, store cards, buy-now-pay-later loans. Enter the balance, interest rate (APR), credit limit and usual monthly payment.
5. **Catch up on past months.** Tick the bills you already paid, with the real amount and date. Months before the alert start are history and are never marked late.
6. **Check your balances.** Type what each account owes today from its statement or app.
7. **What you get paid.** Set up a **pay schedule** (below).
8. **Done.**

### Pay schedules

Pay changes from check to check, so you do not enter one fixed amount. Instead you tell it **how you are paid**, and it fills in every payday for the year as *expected*.

- **Every week** or **every two weeks:** enter your next payday. The weekday of that date, and the rhythm, set every payday for the year.
- **Once a month:** a date each month (the 15th, or the last day), **or** a weekday each month (for example the last Friday).
- **Twice a month:** two dates (the 15th and the last day, for example).
- **If a payday lands on a weekend:** paid the Friday before, the Monday after, or that day anyway. Pay rules differ by employer and state, so check the dates and move any single paycheck if needed.

Three days before each payday a yellow **Update pay** banner appears on every page showing the expected amount. Type what you will really take home and tap Confirm. Skip, move or change any single paycheck, or change the amount for all the later ones. The **Paydays** page (Settings) shows every payday of the year.

### Alerts

- **Yellow:** a bill is due within 3 days (you can change this in Settings).
- **Red:** due today or overdue. It stays red until you mark it paid.
- **Sound:** tap the "Sound alerts" pill once after opening the app so the browser allows audio. Keep the tablet awake and plugged in if you want chimes. Quiet hours are in Settings.
- **Alert start month:** nothing before this month is ever flagged late. Set it in Settings, Start tracking in.

---

## Put it on the tablet

1. Open the address in **Chrome** on the tablet.
2. For the best experience use [HTTPS](#https-and-the-not-secure-warning), then Chrome menu, **Install app**. It opens full screen like a normal app.
3. Set a **screen lock** on the tablet and turn the screen timeout up so alerts can sound.
4. Optional (Android): pin the app (Settings, Security, App pinning) so it stays on screen.

On plain HTTP the app works fine, but Chrome only offers a shortcut instead of a full-screen install, and shows "Not secure" in the address bar.

---

## HTTPS and the "Not secure" warning

HTTPS needs a certificate. On a home network the browser cannot trust one automatically, so you make a small private "certificate authority" once and install **its public certificate** on each tablet and computer once. After that you get the padlock and the full-screen app. Nothing is sent outside your house.

### Docker

```
echo CB_HOST=your-computers-name-or-ip >> .env
docker compose --profile https up -d
```

Open `https://<CB_HOST>:8443`. The certificate is made by a small Caddy container. Export its root certificate and install it on your devices:

```
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./counterbalance-root.crt
```

- **Android tablet or phone:** copy the file to the device, then Settings, search **CA certificate**, install it. (It lives in Android Settings, not Chrome's settings. A screen lock must be set first.)
- **Mac:** double-click the file, add it to the Keychain, open it, expand Trust and choose Always Trust.
- **Windows:** double-click, Install Certificate, Local Machine, "Trusted Root Certification Authorities".

Then reload the page. The padlock should show.

### Raspberry Pi

Do these on **your computer** (Mac or Linux with `openssl`), not on the Pi:

```
deploy/make_cert.sh ~/counterbalance-ca ./tls counterbalance.local
scp tls/server.crt tls/server.key YOURUSER@counterbalance.local:counterbalance-data/tls/   # make the folder first: ssh ... mkdir -p counterbalance-data/tls
```

Install `~/counterbalance-ca/ca.crt` on each device as described above. Keep `ca.key` private. Then on the Pi:

```
cd ~/counterbalance && sudo sh deploy/install_tls.sh
```

Use `--no-wifi` on that command too if you installed with `--no-wifi`. Open `https://counterbalance.local`. Port 80 stays available for the Wi-Fi setup page.

### Why not a "real" certificate?

Public certificate authorities will not issue certificates for names like `counterbalance.local` or private addresses. A private authority that you install on your own devices is the standard answer for a home network.

---

## Backups, upgrades, removal

**Back up** (do it monthly, and before an upgrade): in the app, **Settings, Download a backup**. You get one `.db` file.

**Restore:**
- *Docker:* `docker compose stop`, then copy the file over the database inside the volume:
  `docker run --rm -v counterbalance_counterbalance-data:/data -v "$PWD":/in alpine cp /in/YOURBACKUP.db /data/counterbalance.db`, then `docker compose up -d`. (The volume is named `<folder>_counterbalance-data`; check with `docker volume ls`.)
- *Raspberry Pi:* `sudo systemctl stop counterbalance`, copy the file to `~/counterbalance-data/counterbalance.db`, then `sudo systemctl start counterbalance`.

**Upgrade:**
- *Docker:* get the new code (`git pull`), then `docker compose up -d --build`. The database upgrades itself on start.
- *Pi:* copy the new code and run `sudo sh deploy/install_pi.sh` again.

**Forgot the PIN:**
- *Docker:* `docker compose exec counterbalance python -m counterbalance.cli reset-pin`
- *Pi:* `cd ~/counterbalance && CB_DB=~/counterbalance-data/counterbalance.db .venv/bin/python -m counterbalance.cli reset-pin`

The next person to open the app chooses a new PIN. Your data is not touched.

**Remove it:**
- *Docker:* `docker compose down -v` (this deletes the data; download a backup first).
- *Pi:* `sudo systemctl disable --now counterbalance counterbalance-wifi counterbalance-tls; sudo rm /etc/systemd/system/counterbalance*.service /etc/polkit-1/rules.d/50-counterbalance-networkmanager.rules /etc/NetworkManager/dnsmasq-shared.d/counterbalance-captive.conf; sudo systemctl daemon-reload`, then delete `~/counterbalance` and `~/counterbalance-data`.

---

## Troubleshooting

| Problem | What to try |
|---|---|
| The page does not open from the tablet | The tablet must be on the **same Wi-Fi** as the computer or Pi, not a guest network or mobile data. Use `http://` and the right port (`:8080` for Docker). Some mesh systems have "client isolation" or "AP isolation": turn it off. |
| `counterbalance.local` does not work | Use the Pi's IP address from your router instead. Some Android versions and some networks do not resolve `.local` names. |
| "Not secure" in the address bar | Expected over plain HTTP. For the padlock, set up [HTTPS](#https-and-the-not-secure-warning) and install the certificate on the device. |
| Due dates look a day off | The time zone is wrong. Docker: set `TZ` in `.env` and run `docker compose up -d`. The Connection check step in Get started tells you when the device and the app disagree. |
| No sound | Tap the screen once, check the "Sound alerts" pill says **on**, raise the media volume, and keep the screen awake. |
| The Pi opened `CounterBalance-Setup` | It lost its Wi-Fi (new password or router). Follow [the hotspot steps](#the-wi-fi-setup-hotspot-default-install). |
| `docker compose` says port is in use | Set `CB_PORT=8081` (or another free port) in `.env` and run `docker compose up -d`. |
| The Pi seems slow to install | Normal on a Pi Zero: installing Python packages can take 5 to 10 minutes. |

---

## How it works, and development

- **Stack:** Python and Flask, SQLite (money stored as whole cents), plain server-rendered pages with a little JavaScript. A single gunicorn worker, on purpose: SQLite is the database and a household is a handful of people.
- **Data:** one SQLite file plus a `photos` folder, in the Docker volume or `~/counterbalance-data`. Upgrades run numbered migrations automatically.
- **Privacy:** no network calls leave your house. The PIN gates the app on your network; do not expose the port to the internet.
- **Settings by environment variable:** `CB_DB` (database path), `CB_MODE` (`docker` or `plain` switches the Pi-only Wi-Fi extras off), `APP_NAME` and `APP_SHORT` (the name shown to people), `TZ`.

Run it from source:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
CB_DB=./counterbalance.db .venv/bin/python run.py        # http://localhost:8080
.venv/bin/python -m pytest                                # the test suite
```
