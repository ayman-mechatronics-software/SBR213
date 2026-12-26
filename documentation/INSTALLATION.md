# Installation on Windows

From an empty PC to a working demonstration. Allow about 30 minutes, most of it waiting, and an Internet connection for step 1. Everything runs on your own computer: nothing depends on the authors' one.

1. [Install Odoo 17](#1-install-odoo-17) · 2. [Install SBR213](#2-install-sbr213) · 3. [Start and sign in](#3-start-and-sign-in) · [Access Credentials](#access-credentials) · [Configuration](#configuration) · [Update](#update) · [Problems](#problems) · [Uninstall](#uninstall)

## What you need

- Windows 10 (tested) or Windows 11 (not tested), 64 bits, with administrator rights for step 1.
- About 10 GB of free disk space.

## 1. Install Odoo 17

The download page of Odoo now offers newer versions. SBR213 needs version **17.0**, from the official build server:

- tested version: [odoo_setup_17.0.20261124.exe](https://nightly.odoo.com/17.0/nightly/windows/odoo_setup_17.0.20261124.exe) (about 280 MB);
- if it is no longer there: [all versions of Odoo 17 for Windows](https://nightly.odoo.com/17.0/nightly/windows/).

Run it, and keep every proposed value:

1. Type of installation: **Odoo Server And PostgreSQL Server**. PostgreSQL is downloaded during the installation.
2. PostgreSQL accounts: keep the proposed ones for a demonstration. They are listed in [Access Credentials](#access-credentials).
3. Folder: keep `C:\Program Files\Odoo 17...`.
4. On the last page, untick *Start Odoo*: SBR213 has its own start button.

If PostgreSQL is already installed on the PC, Odoo uses it and does not install it again: enter the accounts of that installation.

## 2. Install SBR213

1. Get the package `SBR213-2.1.1-windows.zip` from the [Releases](https://github.com/ayman-mechatronics-software/SBR213/releases) page and extract it, for example in `C:\SBR213`. Or clone the repository:

   ```powershell
   git clone https://github.com/ayman-mechatronics-software/SBR213.git C:\SBR213
   ```

   Keep this folder: it holds the start button.
2. Double-click **Install.bat**. Windows may show a warning for a downloaded file, because the scripts are not signed. You can read them in the `scripts` folder before running them.
3. The first time, type the PostgreSQL account of Odoo: user `odoo`, password `odoopwd` if you kept the proposed values. The password stays invisible while you type.
4. Wait 5 to 10 minutes: it creates a complete simulated factory.

| The installer | Where |
|---|---|
| Copies the six modules. An older copy is moved to the backup folder first | `C:\odoo-custom-addons` |
| Writes the configuration if there is none. Only you and the administrators can read it | `C:\odoo-custom-addons\odoo.conf` |
| Creates the database `smart_factory`, or saves it and updates it | PostgreSQL |
| Offers a desktop shortcut | Desktop |

It downloads nothing and changes no Windows service, firewall rule or security setting. The server accepts connections from this PC only.

## 3. Start and sign in

1. Double-click **Start.bat**. It starts the server in the background and opens the browser when it is ready (about 10 seconds). Running it twice is harmless.
2. Sign in at <http://localhost:8070> with `admin` / `admin`.
3. Choose **SBR213** in the applications menu, then follow the [demonstration](DEMONSTRATION.md).

**Stop.bat** stops this server, and no other program.

## Access Credentials

These accounts are for a **local demonstration** only. They exist on your PC after the installation, and give access to nothing else.

**PostgreSQL**, the database server. Needed once, by `Install.bat`:

| Account | User | Password | Used for |
|---|---|---|---|
| Odoo | `odoo` | `odoopwd` | The one to give to `Install.bat` |
| Administrator | `openpg` | `openpgpwd` | Administration of PostgreSQL only |

Address: `localhost`, port `5432`. These are the values proposed by the Odoo setup. If you chose others, use yours.

**Odoo**, the application:

| Address | Database | User | Password |
|---|---|---|---|
| <http://localhost:8070> | `smart_factory` | `admin` | `admin` |

Every new database starts with `admin` / `admin`. The eight demonstration users have no password, so nobody can sign in with them until an administrator sets one, in *Settings > Users*.

> **Mandatory:** [change these passwords](SECURITY.md#default-credentials-change-them) before entering real data or opening the server to anyone else.

## Configuration

`C:\odoo-custom-addons\odoo.conf` is written by the installer. [odoo.conf.example](../odoo-custom-addons/odoo.conf.example) shows its content without passwords.

| Setting | Default | Meaning |
|---|---|---|
| `http_port` | 8070 | Port of SBR213. The service of Odoo itself uses 8069 |
| `http_interface` | 127.0.0.1 | Only this PC can connect |
| `db_user`, `db_password` | Typed at the installation | PostgreSQL account of Odoo |
| `data_dir`, `logfile` | `C:\odoo-data` | Files and log |
| `list_db` | False | The database manager is closed |

Another database, installed then started:

```powershell
.\Install.bat -Database my_factory
```

```powershell
.\Start.bat -Database my_factory
```

`start_odoo.bat my_factory` keeps the server in a visible window, which is useful to develop. The OEE module can also be loaded alone: see the [demonstration](DEMONSTRATION.md#5-the-core-module-alone).

## Update

Extract the new package and run its **Install.bat**. The modules and the database are saved in `C:\odoo-data\backup` before anything changes. To go back, see [SECURITY.md](SECURITY.md#backup-and-recovery).

## Problems

| Message | Solution |
|---|---|
| Odoo 17 is not installed | Do step 1, in the proposed folder |
| PostgreSQL does not answer | Open `services.msc` and start *PostgreSQL_For_Odoo* |
| PostgreSQL refused the connection | Correct `db_user` and `db_password` in `odoo.conf`, then run Install.bat again |
| Port 8070 is used by another program | Close it, or change `http_port` in `odoo.conf` |
| The server stopped during its start | Read the last lines of `C:\odoo-data\odoo.log` |

Lines such as `Unexpected indentation` or `Title underline too short` during the installation are harmless: they concern the description of a module.

## Uninstall

Run Stop.bat, then delete the extracted folder, the shortcut and the six `industrial_*` folders of `C:\odoo-custom-addons`. The databases stay in PostgreSQL until you delete them.

## What was tested

Complete installation, second installation, start, double start, wrong database, busy port and stop, on Windows 10 with Odoo 17.0.20261124, in new folders with a space in their name. The installation was repeated on a new, separate PostgreSQL server with the credentials above. **Not tested:** the Odoo setup itself on a new computer, and Windows 11.
