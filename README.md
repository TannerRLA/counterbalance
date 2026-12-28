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

> **Status:** private project, no licence yet (all rights reserved). The app is tested, and the Docker setup has been run on Linux. The Mac, Windows, NAS, tablet-kiosk and Home Assistant steps follow each product's standard settings but have not been run by us, so tell us if a step is out of date. The Raspberry Pi installer is written from a unit that runs this same code every day, but it has not yet been run start to finish on a freshly flashed Pi, so read the script before you run it and report anything odd.

---

## Contents

1. [Run it with Docker](#run-it-with-docker)
2. [Keep it running: Mac, Windows, Linux, NAS](#keep-it-running-mac-windows-linux-nas)
3. [Run it on a Raspberry Pi](#run-it-on-a-raspberry-pi)
4. [First run: Get started](#first-run-get-started)
5. [The buttons at the top](#the-buttons-at-the-top)
6. [Put it on the tablet](#put-it-on-the-tablet)
7. [HTTPS and the "Not secure" warning](#https-and-the-not-secure-warning)
8. [Backups, upgrades, removal](#backups-upgrades-removal)
9. [Troubleshooting](#troubleshooting)
10. [How it works, and development](#how-it-works-and-development)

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

Create a plain text file called `.env` (note the leading dot) next to `docker-compose.yml`. On Windows use Notepad, choose **Save as**, set the type to **All files**, and name it `.env`; do not create it with PowerShell's `echo`, which saves it in a format Docker cannot read.

```
TZ=America/Chicago
```

Use [your own zone name](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones). This matters: due dates and "today" roll over at *your* midnight, not UTC's. The default is `America/Los_Angeles`. Optional settings in the same file:

| Setting | Default | What it does |
|---|---|---|
| `TZ` | `America/Los_Angeles` | Your time zone |
| `CB_PORT` | `8080` | The port the app listens on |
| `CB_HOSTS` | (set by `./start.sh`) | Names and addresses the HTTPS certificate covers, comma separated (see [HTTPS](#https-and-the-not-secure-warning)) |
| `CB_HOSTS_EXTRA` | empty | More names or addresses for `./start.sh` to add |
| `CB_ALLOW_EMBED` | off | Set to `1` only to show the app inside a page on a *different address* over HTTPS, such as Home Assistant on another computer (see [Home Assistant](#using-it-with-home-assistant), Case B). Not needed for the usual same-computer setup |

### 4. Start it

**Mac or Linux (recommended: includes HTTPS):**

```
./start.sh
```

It finds the computer's name and address, makes a certificate for them, and starts everything. **Windows**, or if you want plain HTTP only:

```
docker compose up -d
```

(For HTTPS on Windows, see [HTTPS](#https-and-the-not-secure-warning).) The first run builds the image (a minute or two). Then open:

- On the computer itself: `http://localhost:8080`
- From a tablet or phone on the same Wi-Fi: `http://<computer-name-or-IP>:8080` (find the address in the computer's network settings, for example `http://192.168.1.20:8080`)

The first screen asks you to **choose a PIN**, then **Get started** walks you through the rest (see [First run](#first-run-get-started)). To get rid of the "Not secure" warning on phones and tablets, open **Settings, Secure connection** (or `/trust`) once on each device.

Before you rely on it, do the one-time steps for your system in [Keep it running](#keep-it-running-mac-windows-linux-nas) (sleep settings, starting Docker at boot, the firewall).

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

## Keep it running: Mac, Windows, Linux, NAS

CounterBalance only works while the computer running it is awake, on your network, and Docker is running. Do this once for your system. In all cases, find the address your tablet will use and give that computer a fixed address (a "DHCP reservation" or "static lease" in your router's settings) so the address does not change.

### Mac

1. Install Docker Desktop, open it, and in its **Settings, General** turn on **Start Docker Desktop when you sign in**.
2. **System Settings, Energy** (on a laptop: **Battery, Options**): turn on **Prevent automatic sleeping when the display is off**. A Mac that sleeps stops serving the app.
3. If the Mac restarts (updates), Docker only starts after someone signs in. For an unattended Mac, turn on automatic login in **System Settings, Users & Groups**, or accept that you sign in after a restart.
4. Find the address: in Terminal, `ipconfig getifaddr en0` (Wi-Fi) or `en1` (some wired Macs), or look in **System Settings, Network**. The tablet opens `http://THAT-ADDRESS:8080`.
5. If macOS asks whether Docker may accept incoming connections, choose **Allow**.

### Windows 10 and 11

1. Install Docker Desktop (it will offer to set up WSL 2; accept, and restart if asked). Install [Git for Windows](https://git-scm.com/download/win) if you want to use `git clone`, or use the zip download.
2. In Docker Desktop **Settings, General**, turn on **Start Docker Desktop when you sign in**.
3. **Settings, System, Power**: set sleep to **Never** while plugged in. Windows Update restarts can stop Docker until someone signs in; for an unattended PC, set **Active hours** so it restarts overnight.
4. Run the commands in this guide in **PowerShell** (open it in the CounterBalance folder with **Shift + right-click, Open in Terminal**).
5. Find the address: `ipconfig` and look for **IPv4 Address** under your Wi-Fi or Ethernet adapter. The tablet opens `http://THAT-ADDRESS:8080`.
6. If the tablet cannot connect, Windows Defender Firewall is usually blocking it. Open **Windows Security, Firewall & network protection, Allow an app through firewall**, and allow **Docker Desktop** on **Private** networks. Make sure your home network is set to **Private**.

### Linux

1. Install Docker Engine as in step 1 above. Then make it start at boot: `sudo systemctl enable --now docker`.
2. The container itself restarts automatically (`restart: unless-stopped`), so after that a reboot needs no action.
3. Find the address: `hostname -I` (use the first one that starts with 192.168 or 10.).
4. If you use a firewall: Ubuntu `sudo ufw allow 8080/tcp`; Fedora and similar `sudo firewall-cmd --permanent --add-port=8080/tcp && sudo firewall-cmd --reload`.
5. A laptop used as a server should not sleep when the lid is closed: set `HandleLidSwitch=ignore` in `/etc/systemd/logind.conf`, then `sudo systemctl restart systemd-logind`.

### NAS (Synology, QNAP, Unraid, TrueNAS and similar)

Most home NAS boxes can run Docker Compose projects. The details differ per brand, so use your NAS's own documentation for the screens. The pattern is the same:

1. Install the NAS's container app (Synology **Container Manager**, QNAP **Container Station**, Unraid's **Compose Manager** plugin, TrueNAS **Apps**).
2. Copy this whole folder to the NAS (a shared folder is fine) and create a **project** from the `docker-compose.yml` inside it. The project must be allowed to **build** the image from the `Dockerfile`; if your NAS only runs prebuilt images, build it on another computer first or use the Docker route on a computer instead.
3. Set the environment variables (`TZ` and optionally `CB_PORT`) in the project settings. Make sure the port is not already used by the NAS's own web interface; set `CB_PORT` to something free such as `8085`.
4. Start the project and open `http://NAS-ADDRESS:PORT` from the tablet. Set the project to start automatically.
5. Keep the data volume on a storage pool that your NAS backs up, and also download a backup from the app now and then.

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

On a phone or tablet on the same Wi-Fi go to **`http://counterbalance.local`**. Choose a PIN, then follow [Get started](#first-run-get-started). For HTTPS (no "Not secure" warning), open **`http://counterbalance.local/trust`** once on each device and follow the steps; after that use `https://counterbalance.local`.

### The Wi-Fi setup hotspot (default install)

If the Pi cannot reach your Wi-Fi for about 90 seconds, it creates a network called **CounterBalance-Setup**. The password is in the file `~/counterbalance-data/hotspot.json` (`cat ~/counterbalance-data/hotspot.json` over SSH, or look it up before you hand the box to someone). On a phone:

1. Join **CounterBalance-Setup**.
2. A sign-in page opens by itself. If it does not, open a browser and go to `http://10.42.0.1`.
3. Pick the home Wi-Fi, type its password, and tap Connect.
4. The box joins the Wi-Fi and stops its own network. Reconnect the phone to the home Wi-Fi and open `http://counterbalance.local`.

While the hotspot is up it retries the saved Wi-Fi every 3 minutes, so it recovers by itself when a router comes back.

### How to tell the Pi is connected

- **In the app:** Settings has a **Wi-Fi** row. It says "Connected to *your network*" with the box's address, or tells you the setup network is on, or that it is not connected. Tap **Change** to pick a different Wi-Fi. The Get started **Connection** step shows the same.
- **If the app will not open on the tablet:** look at the tablet's Wi-Fi list. If you can see **CounterBalance-Setup**, the Pi could not reach your Wi-Fi and is waiting for you: follow the hotspot steps above. If you see neither the app nor that network after three minutes, unplug the Pi for ten seconds and plug it back in, then wait three minutes.
- **After a router or Wi-Fi password change** the Pi cannot join by itself; it opens the setup network so you can type the new password.
- The Pi only supports **2.4 GHz** Wi-Fi. If your router puts 2.4 GHz and 5 GHz under one name, that is fine; if they have separate names, choose the 2.4 GHz one.

### Turning the Pi off safely

Pulling the plug on a running Pi can damage its memory card. Settings has a **Shut down the box** row, shown only on the Pi. Tap it, confirm, and wait about 30 seconds until the green light stops blinking and stays dark; then it is safe to unplug. To turn it back on, plug it in and wait a minute or two. It needs the one-line permission in `deploy/50-counterbalance-networkmanager.rules.in`, which `install_pi.sh` already installs with the Wi-Fi setup. On a Pi set up before this existed, re-run the installer or copy that rule into `/etc/polkit-1/rules.d/`.

### HTTPS on the Pi

The installer sets this up for you (skip it with `--no-tls`). See [HTTPS](#https-and-the-not-secure-warning) below.

### Updating the Pi

Copy the new code over as in step 2, then run `sudo sh deploy/install_pi.sh` again.

### Optional: remote help

Settings has a **Support access** switch, shown only on the Pi. It connects the Pi to a private [Tailscale](https://tailscale.com) network, so the owner of that network can SSH in from anywhere, with no router changes. It is off unless the household turns it on, and the row says whether it is connected right now.

Set it up once, while the Pi is on your own network:

1. On the Pi: `curl -fsSL https://tailscale.com/install.sh | sh`, then `sudo tailscale up --ssh --hostname=counterbalance` and open the link it prints to sign in. Check that the Pi shows up in your Tailscale admin page.
2. In the app, turn **Support access** off. Turn it on again and confirm the row says "Right now: connected".
3. From your computer (with Tailscale running): `ssh YOURUSER@counterbalance`.

After that, whoever has the Pi turns **Support access** on when you need to get in. It stays off after a reboot until they switch it on again. It needs the Pi to be on working Wi-Fi with internet: if the Pi is on its setup network instead, remote help cannot connect.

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
- **Once a month:** a date each month (the 15th, the last day, or the **last business day**, meaning the last Monday to Friday), **or** a weekday each month (for example the last Friday).
- **Twice a month:** two dates (the 15th and the last day, or the 15th and the last business day, for example).
- **If a payday lands on a weekend:** paid the Friday before, the Monday after, or that day anyway. "Last business day" is never moved by this rule, and it does not know bank holidays. Pay rules differ by employer and state, so check the dates and move any single paycheck if needed.

Three days before each payday a yellow **Update pay** banner appears on every page showing the expected amount. Type what you will really take home and tap Confirm. Skip, move or change any single paycheck, or change the amount for all the later ones. The **Paydays** page (Settings) shows every payday of the year.

### Alerts

- **Yellow:** a bill is due within 3 days (you can change this in Settings).
- **Red:** due today or overdue. It stays red until you mark it paid.
- **Sound:** tap the "Sound alerts" pill once after opening the app so the browser allows audio. Keep the tablet awake and plugged in if you want chimes. Quiet hours are in Settings.
- **Alert start month:** nothing before this month is ever flagged late. Set it in Settings, Start tracking in.

---

## The buttons at the top

Three buttons sit in the header of every page.

- **Company mode.** For when guests are over. Tap it and the budget is hidden and your photos play in a loop. Turning it on needs no PIN; **leaving it needs the PIN** (tap the screen, tap **Exit company mode**, enter the PIN). While it is on, the app refuses every budget page, so nothing financial can be reached from that screen. Add or remove photos in **Settings, Company mode, Photos**: up to 300 photos, each shrunk to save space, with location data removed.
- **Refresh.** A hard refresh for troubleshooting. It makes this device forget everything it saved about the app (the background worker and any stored copies of pages and files), downloads the page's files again from the app, then reloads. Use it when a page looks out of date after an upgrade, a button does nothing, or something looks wrong and you want to rule out stale files. It does not sign you out and does not change any data.
- **Sound alerts.** Tap once after opening the app so the browser allows audio (see [Alerts](#alerts)).

---

## Put it on the tablet

CounterBalance works in any modern browser, so almost any tablet or touch screen will do. The goal for a kitchen-counter device is simple: the page stays open, the screen stays on, and nobody can wander off into other apps by accident. This section covers the basics, then Android kiosk options, then other devices, then Home Assistant.

### The basics (any tablet)

1. Open the address in **Chrome** (or the device's main browser).
2. For the best experience use [HTTPS](#https-and-the-not-secure-warning), then Chrome menu, **Install app** (or **Add to Home screen**). It then opens full screen like a normal app, with no address bar. On plain HTTP the app works fine, but Chrome only offers a shortcut that opens in a normal browser tab, and shows "Not secure" in the address bar.
3. Keep it **plugged in** and the **screen awake** (see below). Alerts can only be seen and heard if the screen is on.
4. **Tap the screen once after every restart** if you want sound. Browsers block audio until someone has touched the page.

**Keeping the screen on (Android):** Over [HTTPS](#https-and-the-not-secure-warning), CounterBalance also asks Chrome to keep the screen awake while the app is open (a "wake lock"). Chrome only allows that on HTTPS, and it can refuse it in battery saver mode, so still do the settings below. Settings, Display, **Screen timeout**: set the longest option. Then turn on Developer options (Settings, About tablet, tap **Build number** seven times), and in Settings, System, Developer options enable **Stay awake** (while charging). A tablet that is plugged in 24/7 is fine, but if your tablet offers a battery protection or charge limit setting (many do, under Battery), turn it on to be kind to the battery.

### Android: pin the app (built in, free)

Screen pinning locks the tablet to one app until you unpin it. It is the simplest option and needs nothing extra.

1. Install CounterBalance from Chrome as described above, so it has its own icon and opens without browser controls.
2. Turn pinning on: Settings, Security (or Security and privacy, More security settings), **App pinning** (some tablets call it **Pin windows**). Also turn on **Ask for PIN before unpinning**.
3. Open CounterBalance, open the recent apps screen (swipe up and hold, or the square button), tap the app's icon at the top of its card, and choose **Pin**.
4. To unpin: with gesture navigation swipe up and hold; with buttons hold **Back** and **Overview** together. It asks for the tablet's PIN.

Limits: pinning does not restart the app after a reboot, does not keep the screen awake by itself, and does not recover the page if it crashes. The tablet's lock-screen PIN is your protection against someone unpinning it. Menu names differ between makers (Samsung, Lenovo, Pixel), so search the Settings app for "pin".

### Android: a kiosk browser (more robust)

A kiosk browser is an app whose whole job is showing one web page. [Fully Kiosk Browser](https://www.fully-kiosk.com/) is a popular one for exactly this use. Free in basic form, with a one-time paid licence per tablet for the advanced features (check the current price on their site).

1. Install **Fully Kiosk Browser** from the Play Store.
2. In its settings, **Web Content Settings, Start URL**: enter your CounterBalance address (for example `http://192.168.1.20:8080`).
3. **Device Management**: turn on **Keep Screen On**, and (if licensed) **Launch on Boot** so it comes back after a power cut.
4. **Kiosk Mode**: turn on **Kiosk Mode** and set a **Kiosk exit PIN**, so only you can leave it. Optional: hide the status bar and navigation bar.
5. **Web Auto Reload**: turn on **Reload on Network Reconnect** so the page recovers after a Wi-Fi blip.
6. Look in Web Content Settings for an **autoplay** option and allow it, so alert chimes can play without a tap (the name varies by version).

Which settings are free and which need the licence changes over time, so check them on your own tablet. Other kiosk apps exist; any one that opens a fixed URL, stays on, and has an exit PIN will do.

### Which tablet?

Any of these works:

- **An Android tablet** with a current Chrome. This is the easiest path, and the one this guide is written around. The author used this one: [Cheap Android Tablet](https://www.amazon.com/dp/B0DWJXGM7Q). Any similar 8 to 11 inch Android tablet is fine; you do not need a fast one.
- **A cheap tablet is fine, but pick one that gets security updates** and has enough storage for Chrome to stay current. A tablet that is stuck on a years-old browser will eventually fail to load the app.
- **An iPad or iPhone:** Safari, Share, **Add to Home Screen**, then lock it to the app with **Guided Access** (Settings, Accessibility, Guided Access; triple-click the side or home button to start). Sound needs one tap after each restart.
- **A Fire tablet:** it runs Fire OS, which has no Google Play Store by default, so use the Silk browser's **Add to Home screen**, or install Fully Kiosk Browser from the Amazon Appstore.
- **A Windows touch screen or laptop:** Edge, menu, **Apps, Install this site as an app**. To lock the device to it, use Windows **Assigned Access** (Settings, Accounts, Other users, **Set up a kiosk**) with Edge in kiosk mode.
- **A Chromebook:** Chrome, menu, **Cast, save and share, Install page as app**. Managed kiosk mode needs a school or business admin account; for a home device, just install the app and keep it open.
- **Any monitor with a Raspberry Pi or mini PC behind it:** run Chromium full screen. For example: `chromium-browser --kiosk --noerrdialogs --disable-infobars http://192.168.1.20:8080` (on newer Raspberry Pi OS the command is `chromium`). Add that line to the desktop session's autostart so it opens at boot.

Wall mounts and stands for tablets are cheap and make a big difference to whether the family actually uses it.

### Using it with Home Assistant

If you already run [Home Assistant](https://www.home-assistant.io/), CounterBalance can be **a tab on your dashboard**, next to your lights and media tabs, using the same tablet you already have on the wall. CounterBalance has no Home Assistant integration (no sensors or notifications); this only shows the app inside a tab.

**1. Pick your case.**

- **Case A (most people): Home Assistant opens over plain `http://` and runs on the same computer as CounterBalance (Docker).** Nothing to turn on, no certificate, no setting. Browsers treat a different *port* on the same address as the same site, so the PIN login works inside the tab. Do the three steps below.
- **Case B: CounterBalance is on a different computer than Home Assistant (for example the Raspberry Pi), or Home Assistant is opened over `https://`.** An `https://` page refuses to show an `http://` page inside it, and a different address counts as a different site, which drops the login cookie. You need [HTTPS](#https-and-the-not-secure-warning) (install the certificate on each tablet first, via `/trust`) and embedding switched on:
  - *Docker:* add `CB_ALLOW_EMBED=1` to your `.env` file, then `docker compose --profile https up -d`.
  - *Pi:* run `sudo systemctl edit counterbalance-tls`, add these two lines, save, then `sudo systemctl restart counterbalance-tls`:
    ```
    [Service]
    Environment=CB_ALLOW_EMBED=1
    ```
  Then use your `https://` address as the card `url` in step 3 instead of the `/local/...` one, and read "Where it does not work" below. If that is too much, use the button at the end of this section.

**Case A, one-time file (this is what makes it survive an address change).** Copy `home_assistant/counterbalance_card.html` from this folder into the `www` folder inside your Home Assistant configuration folder (create `www` if it does not exist; the first time you create it, restart Home Assistant). Home Assistant then serves it at `/local/counterbalance_card.html`. The page only does one thing: it shows CounterBalance inside the card, on whatever address Home Assistant itself was opened with. So if your computer's IP address changes, or you switch to a `.local` name, the tab keeps working and you edit nothing. If you changed `CB_PORT`, open the file and change `PORT` to match. (For HTTPS, set `SCHEME` to `"https"` and `PORT` to `8443`; that is Case B below.) (If the computer's address changes, the Home Assistant app on your tablet needs the new address anyway, since it has the old one saved; reserving the address in your router avoids that, but it is not required for CounterBalance.)

**2. Install the iframe card (one time).** The [Ingress webpage card](https://github.com/lovelylain/ha-addon-iframe-card) is a free custom card for Home Assistant that shows a web page in a card. Install it through [HACS](https://hacs.xyz/): **HACS, three-dot menu, Custom repositories**, add `https://github.com/lovelylain/ha-addon-iframe-card` as type **Dashboard**, search for "Ingress webpage card", **Download**, then reload your browser. Its card type is `custom:addon-iframe-card`. (Despite the name, "ingress" only matters for Home Assistant add-ons. For a normal address like ours it behaves exactly like Home Assistant's built-in Webpage card, which is `type: iframe`. If you would rather not install anything, use `type: iframe` in the YAML below instead.)

**3. Add the tab.** Open your dashboard, three-dot menu, **Edit dashboard**, three-dot menu, **Raw configuration editor**, and add this as another entry under `views:` (keep your existing views). Case A uses the line below as it is. In Case B, change `url` to your `https://` address.

```yaml
  - type: sections
    title: Budget
    path: budget
    icon: mdi:cash-multiple
    max_columns: 1
    top_margin: false
    sections:
      - type: grid
        cards:
          - type: custom:addon-iframe-card
            url: /local/counterbalance_card.html
            aspect_ratio: 150%
            grid_options:
              columns: full
              rows: auto
```

Save, and a **Budget** tab appears in your dashboard header. If you want the app to fill more or less of the screen, change `aspect_ratio`: it is the card's height as a percentage of its width, so a bigger number makes it taller (try 100% to 200% to suit your tablet).

**What "allow embedding" changes.** The login cookie is normally restricted so other websites cannot make your browser send requests to the app. With embedding on, that browser protection is relaxed, so the app adds its own check: it rejects any change request that did not come from its own pages. Keep it off unless you use a card, and keep the app on your home network only.

**Where it does not work**

- **Safari and iPad, and Firefox:** they block login cookies inside embedded pages by default, so the tab will keep asking for the PIN. Use the button below.
- **The Home Assistant phone/tablet app, and kiosk apps built on Android's WebView (including Fully Kiosk):** may reject a certificate from your own certificate authority, or block the cookie. We have not tested these. If the tab fails there, use the button.
- These apply to Case B. For Case A, we checked in Chrome that the PIN is saved and the login survives a reload when the app is framed from another port on the same address; it also loads inside the Home Assistant Android app on a tablet (Home Assistant opened over plain `http://` on the same computer).
- Chrome on Android and on a computer is the combination to use for Case B. We checked the login cookie behaviour in Chrome, inside a page from another address. We have not run the card itself, or Home Assistant, end to end.

**The simple fallback: a button that opens it as a full page.** This needs no HTTPS, no embedding and no extra card, and it works on every device. Add a Button card to any view:

```yaml
type: button
name: Budget
icon: mdi:cash-multiple
tap_action:
  action: url
  url_path: http://192.168.1.20:8080
```

Tapping it opens CounterBalance as its own page. Use the browser's back button to return to Home Assistant.

**One tablet, both apps.** Run Home Assistant's dashboard in Fully Kiosk Browser as the start page, with the Budget tab above. Fully Kiosk also has a Home Assistant integration that lets Home Assistant control the tablet's screen (wake it when someone walks by, turn it off at night): search "Fully Kiosk Browser" in **Settings, Devices and services, Add integration**.

Keep CounterBalance's PIN. It is the app's own login and is not connected to your Home Assistant accounts.

---

## HTTPS and the "Not secure" warning

Your tablet and phone are on your own Wi-Fi, and CounterBalance never talks to the internet. Plain `http://` is fine for that, but browsers label it **Not secure**, a phone may ask "are you sure?" before sending your PIN, and Chrome will not install the app full-screen. HTTPS fixes all of that.

**How it works, in one paragraph.** HTTPS needs a certificate that your devices trust. A public certificate cannot be issued for a name like `counterbalance.local` or an address like `192.168.1.20`, so CounterBalance makes its **own small certificate authority** the first time it starts, and a certificate for the computer's name and addresses. Each phone, tablet and computer needs to trust that authority **once**, by installing one small file. After that, every address on the certificate just works, with the padlock.

**What the authority can and cannot do.** It is limited by the certificate itself to `.local` names, `localhost` and private home-network addresses (10.x, 172.16-31.x, 192.168.x, 100.64-127.x). Even if someone stole its key they could not use it to impersonate a real website. Its private key never leaves your computer or Pi.

### Docker

**Mac or Linux:** `./start.sh`. It writes your computer's name and address into `.env` as `CB_HOSTS`, makes the certificate, and starts the containers. Run it again if the computer's address changes (or use the `.local` name, which does not change). Add more names or addresses with `CB_HOSTS_EXTRA=name.local,192.168.1.30` in `.env`.

**Windows:** put this in `.env` (Notepad), using your computer's name and address (`ipconfig` shows the address), then start it:

```
CB_HOSTS=my-pc.local,192.168.1.20
docker compose --profile https up -d --build
```

Then open `https://<name>.local:8443`.

### Raspberry Pi

Nothing to do: `deploy/install_pi.sh` makes the authority and the certificate, serves HTTPS on port 443, and checks every 15 minutes that the certificate still matches the Pi's name and address (if your router gives it a new address, it makes a new certificate by itself). Use `--no-tls` to leave HTTPS out.

### Trust it on each device (once)

On each phone, tablet and computer open **`/trust`** in the app (Docker: `http://<name>.local:8080/trust`, Pi: `http://counterbalance.local/trust`), or **Settings, Secure connection**. The page has the download, a QR code so you can open it from another device, and step-by-step instructions for Android, iPhone and iPad, Mac and Windows. Then use the `https://` address it shows. Firefox keeps its own list of authorities (the page says where).

Keep `/trust` in mind if you replace a tablet or buy a phone: a new device needs the same one-time step.

### Why not a "real" certificate?

Public certificate authorities will not issue certificates for names like `counterbalance.local` or private addresses. If you own a domain name, you can use a real certificate instead (for example, put a reverse proxy such as Caddy or nginx in front with a Let's Encrypt certificate for a name that points at your computer's private address), and nobody needs to install anything. That needs a domain and a little DNS work, so it is not the default.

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

### Forgot the PIN

There is no "email me a reset link", because there are no accounts and nothing leaves your house. Instead, whoever has control of the computer (or Pi) running CounterBalance clears the PIN with one command. Your bills, balances and history are not touched.

- *Docker (Mac, Windows, Linux, NAS):* open a terminal in the CounterBalance folder and run:
  `docker compose exec counterbalance python -m counterbalance.cli reset-pin`
  (On a NAS, use the container's **Terminal** or **Console** feature and run `python -m counterbalance.cli reset-pin`.)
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
| The app looks out of date, or a button does nothing | Tap **Refresh** in the header (next to Company mode). It clears this device's saved copies of the app and reloads, without signing you out or touching your data. If it still looks wrong after an upgrade, make sure the new code was copied and the app restarted (see [Backups, upgrades, removal](#backups-upgrades-removal)). |
| Forgot the PIN | Your data is safe and the PIN can be cleared from the computer that runs the app (a PIN is not stored anywhere you could read it). Follow [Forgot the PIN](#forgot-the-pin). |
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
