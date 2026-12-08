# Price Lagbe — User guide

Price Lagbe reads StarTech and keeps **missolution.com.bd** in line with it.
**Nothing changes on your website until you approve it.**

## 1. Install

**Windows 10 / 11 (64-bit)**
- Installer: run `PriceLagbe-Setup-<version>.exe`, then open **Price Lagbe** from the Start menu or the desktop shortcut.
- Portable zip (no installation): unzip `PriceLagbe-<version>-windows-portable.zip` anywhere (e.g. Documents), open the `PriceLagbe` folder and double-click **PriceLagbe.exe**. Tip: right-click it → *Send to → Desktop (create shortcut)*.
- If Windows shows “Windows protected your PC”, click **More info → Run anyway** (the program is not code-signed). If your antivirus asks, allow it.

**Linux (Ubuntu 24.04+, Debian 13, Kali)**
- `.deb`: `sudo apt install ./pricelagbe_<version>_amd64.deb`, then open **Price Lagbe** from the applications menu (or run `pricelagbe`).
- Portable `.tar.gz` (no admin rights): unpack it, then run `./install.sh` inside the folder.

## 2. First start

When you start Price Lagbe, its small window opens (**Price Lagbe is running**). Click **Open Price Lagbe** to open it in your web browser.
Keep the small window open while you work — closing it stops Price Lagbe. When a run finishes you get a notification; click it to open the run.

Go to **Setup → Website**:
1. Website address: `https://missolution.com.bd`
2. Access key: paste the key (the same value as `PRICE_LAGBE_API_KEY` on the website server).
3. Click **Save and test connection**. It should say *Connected. Your website has N products.*

## 3. Daily use

| Button | What it does |
|---|---|
| **Update prices** | Compares your prices and stock with StarTech. |
| **Find new products** | Lists StarTech products you don't have. Approved ones are added with all photos and specs. |
| **Fix details** | Updates specs, brand and (optionally) photos of products you already have. |

Each works the same way:
1. **Choose** StarTech and the categories (ticking a main category ticks all its sub-categories). Click **Run**.
2. Wait for the **summary**. A whole section such as Desktop or Laptop takes under a minute; Fix details takes about 1.5 seconds per product.
3. Look through the tabs (**Price changes**, **Please check**, …). Tick the rows you agree with.
4. Click **Update selected on website** / **Add selected to website**. The **Result** column shows what happened for each row.

**While a run works** the page shows what it is doing: the category and page, the product, how many are done or failed, and how long it has been running.
- **Pause** stops after the current step and keeps its place. **Resume** continues from there, even after closing Price Lagbe.
- **Stop** ends it: a search is thrown away; when writing, what is already written stays and the rest is not written.
- If the **internet drops**, Price Lagbe tries again a few times and then pauses by itself. Press **Resume** when you're back online.
- If Price Lagbe is **closed or the computer shuts down** during a run, the run is paused. Open it and press **Resume**.

**Please check** rows: the names are almost the same but not exactly. Pick the right StarTech product from the list, or leave the row unticked.
If your website has the same product twice, the row says so — approve the one to keep and delete the other in the website admin.

## 4. If something goes wrong

1. Open **Setup → Log** (or use the small Price Lagbe window).
2. Click **Save support file**. It saves one `.zip` with the log, the app version and your system type.
   It **never** contains your access key.
3. Send that file to your developer.

**Open log folder** shows where the log files are:
- Windows: `%APPDATA%\PriceLagbe\logs`
- Linux: `~/.local/share/pricelagbe/logs`

Common messages:
| Message | Meaning |
|---|---|
| *Could not reach the website* | No internet, or the website is down. |
| *The website refused the access key* | The key in Setup is wrong or was changed on the server. |
| *Store API is too old* | The website needs the Price Lagbe update deployed. |

## Availability

Price Lagbe copies StarTech's availability to your website: **In stock** (with price), **Out of stock**, **Upcoming**, **Pre-order** and **Contact for price** (in stock but no price shown). Products without a price can be added too; your website then shows the status instead of a price, and only in-stock and priced pre-order products can be ordered.
| *This StarTech product is already linked to website product #N* | You have that product twice; keep #N. |
| *No photo could be downloaded* | StarTech's photo failed; try again later. |

## 5. Your data

All runs, the log and the saved access key are kept only on this computer:
- Windows: `%APPDATA%\PriceLagbe`
- Linux: `~/.local/share/pricelagbe`

Uninstalling the program keeps this folder; delete it to remove everything.
