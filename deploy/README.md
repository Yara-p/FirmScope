# Private FirmScope on Android

This package runs the full web app on an Ubuntu VM. Your computer can stay off. Android connects over a private Tailscale HTTPS address. The public GitHub Pages site remains a separate snapshot. This guide assumes a fresh VM and an empty library. Nothing from your personal database is bundled.

## 1. Choose a VM

In the Oracle Cloud home region, look for an **Always Free** Ubuntu 24.04 LTS Ampere A1 Flex instance. A suggested starting point is 1 OCPU, 6 GB RAM and a 50 GB boot disk. Check existing usage and a zero estimated charge before creating it. Availability varies, and Oracle can reclaim idle instances. Keep a separate backup. [Oracle limits and reclamation rules](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

Allow SSH from your own IP using a key. Keep port 8000 closed to the internet. Allow outbound internet access for package installation, Tailscale, SEC and data providers.

## 2. Install the server

Use the prepared `release/FirmScope-linux.tar.gz`. To rebuild from the Git checkout on the development computer, run `npm ci` and `npm run build` in `frontend`, then `python deploy/package.py` at the root. The archive includes the full frontend, backend, configuration and deployment files. It excludes local databases, passwords and API keys.

From the project root on your computer, substitute the VM address and the path to your SSH key.

```sh
scp -i KEY_PATH release/FirmScope-linux.tar.gz ubuntu@VM_IP:~/
ssh -i KEY_PATH ubuntu@VM_IP
```

On the VM, use the normal Ubuntu account with sudo access.

```sh
tar -xzf FirmScope-linux.tar.gz
cd FirmScope
bash deploy/install.sh
sudoedit /etc/firmscope.env
```

Set `SEC_USER_AGENT` to your real name and contact email inside quotes. Save the generated `FIRMSCOPE_PASSWORD` in your password manager. Keep this file on the VM with permissions 0600. The login screen requires this password. Changing it and restarting the service invalidates existing sessions.

Optional providers are configured separately. Leave their fields empty until you want to enable them.

| Setting | Purpose |
| --- | --- |
| `ALPHAVANTAGE_API_KEY` | Market prices and estimates, subject to plan limits |
| `FMP_API_KEY` | Secondary financial checks |
| `FRED_API_KEY` | Credit market series requiring FRED access |
| `ANTHROPIC_API_KEY` | AI extraction, interpretation and chat using the API |

Claude desktop sign-in does not transfer. Use a server-side API key with access to the models in `config/llm_routing.yaml` if you want AI. Check your spending limits first. [Claude API billing](https://support.claude.com/en/articles/9876003-why-is-claude-api-usage-billed-separately-from-my-paid-claude-plan) is separate from subscriptions. Optional Ollama embeddings require a compatible model service accessible from the VM. SEC or other providers may limit requests from cloud addresses.

## 3. Start and check

```sh
sudo systemctl enable --now firmscope
sudo systemctl status firmscope --no-pager
curl -fsS http://127.0.0.1:8000/api/auth/status
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/health
sudo systemctl start firmscope-data
```

The login status should show `required=true` and `authenticated=false`. Health should return 401 without a login. If the server is still starting, wait for migrations and retry. The last command imports Damodaran and Census benchmarks and can take several minutes. Rerun it to refresh the datasets. Check failures with `sudo journalctl -u firmscope -u firmscope-data -n 60 --no-pager`.

## 4. Connect Android

Install Tailscale on [Ubuntu](https://tailscale.com/download/linux) and [Android](https://tailscale.com/download/android). Sign in to your own private network on both. Restrict access to your devices if other users belong to the network. Enable tailnet HTTPS when prompted.

```sh
sudo tailscale up
sudo tailscale serve --bg 8000
sudo tailscale serve status
```

Open the printed HTTPS URL in Chrome on your phone. Sign in with the generated password and search for a ticker to import. Select **Install app** or **Install and create shortcut → Install** in Chrome. Keep Tailscale connected. Use [Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) for private access and leave public Funnel disabled.

To restrict access to your account, set `FIRMSCOPE_TAILSCALE_LOGIN` in `/etc/firmscope.env` to your exact Tailscale login and restart FirmScope before enabling Serve. The app also requires the FirmScope password. This option relies on [Serve identity headers](https://tailscale.com/docs/features/tailscale-serve#identity-headers). Keep Uvicorn bound to loopback with no other reverse proxy. Missing or mismatched identities, including tagged clients and direct local checks without the header, will now receive HTTP 403. Test the login screen over the private HTTPS address from a personal device on your account.

After setup, test over cellular with the computer off. Save a favorite and restart the VM to check persistence. Keep the private app icon separate from the public sample.

## Backups and updates

Server state lives under `/var/lib/firmscope` on persistent disk. Stop the service before copying SQLite and its sidecars together. Keep encrypted copies of your data and server configuration outside the VM. Never put them into Git.

```sh
sudo systemctl stop firmscope
sudo sh -c 'umask 077 && tar -C /var/lib/firmscope -czf /root/firmscope-$(date +%Y%m%d-%H%M%S).tar.gz .'
sudo systemctl start firmscope
```

To update, back up first, extract a fresh package in a separate folder and stop the service. Move the old application directory to an unused backup path such as `/opt/firmscope-previous`. Run the new installer, which keeps the existing environment file and state directory. Restart and repeat the login checks. Retain the matching database backup in case a schema migration needs to be rolled back.
