# one-repo-to-rule-them-all

Signed Firefox add-ons, and the list Firefox checks for new versions.

- **TabRelay**: syncs tabs, groups and sessions through your own private repository
- **Blocklist Helper**: adds sites to a blocklist on GitHub
- **Tunnel Light**: shows whether an SSH tunnel is up

## Releasing a new version

1. Upload the new `-firefox.zip` to Mozilla and download the signed `.xpi`.
2. Here, choose **Add file → Upload files**, drop the `.xpi` in with any name, and commit.

GitHub renames it, removes the old version and rewrites `updates.json` within about a minute. Check the **Actions** tab if it doesn't. Firefox looks for updates about once a day on a computer and twice a day on Android.

Keep this repository's name and owner. Installed add-ons look for updates at this exact address.
