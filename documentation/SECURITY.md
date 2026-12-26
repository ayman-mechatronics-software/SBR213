# Security

## Roles

Eight roles and one technical account type, each with the least rights its work needs. An administrator assigns them on the user form, in *Settings > Users*.

| Role | Can do | Cannot do |
|---|---|---|
| Management viewer | Read every screen | Change anything |
| Production user | Report breakdowns, enter readings and inspections | Change a calculated result |
| Production manager | Also lines, shifts, OEE thresholds, machines | Manage work orders of maintenance |
| Technician | Work orders assigned to them or to nobody; readings | Touch a colleague's order, delete an order |
| Maintenance manager | All orders, plans, limits; train the model; accept recommendations | Administer sales or stock |
| Quality manager | Control points, non-conformities, corrective actions | Change production or maintenance |
| Inventory manager | Spare parts and stock | Change work orders |
| Administrator | All of the above, simulator | |
| Machine gateway (technical) | Send readings through one method | Read orders, open the control center |

Workflow states change only through buttons that check the transition. Closed orders and recorded inspection results are locked. Records are separated by company.

**Checked:** 23 access attempts were made as these users, through the server and not the interface: editing a closed order, writing a state directly, sending readings without the role, and so on. All 23 were allowed or refused as designed.

## Protection by subject

| Subject | Measure |
|---|---|
| Authentication | Odoo accounts. The gateway uses an API key, which can be revoked alone |
| Network | `http_interface = 127.0.0.1`: only this PC can connect. On a real network, put an HTTPS reverse proxy in front |
| Input | Server-side checks: unknown points, impossible values and lists over 500 readings are refused; SQL always uses parameters |
| Secrets | `odoo.conf` is ignored by Git; only `odoo.conf.example`, without passwords, is published. The simulator reads its key from the environment. The installer creates a random master password and limits the file to you and the administrators |
| Elevated rights | `sudo()` is used where a role needs the effect but not the access: machine stop, native request, calculated results |
| Logging | Changes of orders, alerts and equipment are kept in their history. Server errors go to `C:\odoo-data\odoo.log` |
| Demonstration users | Created **without password**: nobody can sign in with them until an administrator sets one |

## Backup and recovery

```powershell
powershell -ExecutionPolicy Bypass -File scripts\backup_database.ps1 -Database smart_factory
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\restore_database.ps1 -Backup C:\odoo-data\backup\<folder> -Database smart_factory_restored
```

The backup holds the database and its files. A restore always goes to a new database and never overwrites one. Schedule the first command every night with the Windows Task Scheduler, and copy the folder to another disk: a backup on the same disk does not survive its failure.

## Default credentials: change them

**Mandatory before anyone else can reach the server, and before any real data is entered.** The demonstration keeps `admin` / `admin` only because the server accepts connections from this PC alone.

| Account | Default | Risk | Change |
|---|---|---|---|
| Odoo administrator | `admin` / `admin` | Full control of the database | Step 1 |
| PostgreSQL account of Odoo | `odoo` / `odoopwd`, proposed by the Odoo setup | Read and change the databases of Odoo | Step 2 |
| PostgreSQL administrator | `openpg` / `openpgpwd`, proposed by the Odoo setup | Full control of **all** databases of the PC | Step 2 |
| Master password (`admin_passwd`) | None with `Install.bat`: a random one is created. `CHANGE_ME` in the example file | Create, copy or delete databases | Step 3 |
| Self-registration | Closed by SBR213 (Odoo leaves it open) | None | Nothing to do |
| Demonstration users | No password, e-mail or key | None: sign-in is refused | Nothing to do |

Use a **different** password for each account: at least 12 characters, impossible to guess from your name, school or product. Keep them in a password manager. Never write them in a chat, an e-mail or a file of the project.

**1. Odoo administrator.** Sign in, open the menu under your initial (top right), then *My Profile > Account Security > Change password* (*Preferences* on some installations). Do it in each database: every new one has its own password, and a restored one has the password of its backup. SBR213 keeps running.

**2. PostgreSQL.** Double-click **ChangeDatabasePassword.bat** and type the current password, then the new one twice.

| Account | Effect on SBR213 |
|---|---|
| `openpg`, not used in `odoo.conf` | None: change it while SBR213 runs |
| The one in `db_user` of `odoo.conf` | Run Stop.bat first and Start.bat after: about 20 seconds. `odoo.conf` is updated in the same operation |

For the second case:

```powershell
.\ChangeDatabasePassword.bat -Account odoo
```

The program checks that Odoo can connect before and after. If a check fails, it puts the previous password back. If the PC stops in the middle, write the new password in `db_password`. When the Windows service `odoo-server-17.0` is used too, write the new password of its account in its own file, `server\odoo.conf` in the Odoo folder.

**3. Master password.** In `C:\odoo-custom-addons\odoo.conf`, give `admin_passwd` a long random value and keep `list_db = False`.

**Check:** sign out, then try `admin` / `admin`. It must be refused.

## Protection of odoo.conf

This file holds passwords in clear text, because Odoo needs them to start. Only you, the administrators and the system should read it. `Install.bat` does this for a file it creates. For an older file, look first, then protect:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\protect_config.ps1 -Check
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\protect_config.ps1
```

`-Undo` puts the previous rights back. SBR213 must be started by the same Windows user, or by an administrator.

## Before a real use

The demonstration settings are not production settings:

- [ ] change every default credential, as described above;
- [ ] check that `list_db = False`, which closes the database manager (the installer writes it);
- [ ] use HTTPS and enable two-factor authentication;
- [ ] do not install `industrial_plant_demo`.

## Known limits

- Odoo gives every internal user access to native maintenance requests, limited to their own by its record rules. This behaviour was kept.
- The gateway role is an internal user, so it can read a few common Odoo lists such as equipment and users.
- No external penetration test was made.
