# one-repo-to-rule-them-all

Signed Firefox add-ons, and the list Firefox checks for new versions.

- **TabRelay**: syncs tabs, groups and sessions through your own private repository
- **Blocklist Helper**: adds sites to a blocklist on GitHub
- **Tunnel Light**: shows whether an SSH tunnel is up
- **Do I Own This?**: marks books that are already in your Kavita library

## Releasing a new version

Merging a new version to `main` in `browser-extensions` sends its unsigned zip here. The action has Mozilla sign it, rewrites `updates.json`, and deletes all but the newest two versions of each add-on. Check the **Actions** tab if a version doesn't show up. Firefox looks for updates about once a day on a computer and twice a day on Android.

By hand, choose **Add file → Upload files** and drop in either the unsigned `-firefox.zip` or a signed `.xpi` from Mozilla. The first version of a brand-new add-on has to be submitted to Mozilla by hand.

**Going back a version:** Firefox never does this by itself. Remove the add-on's newest `.xpi` here so it isn't offered again, then install the previous one from this page. Removing the add-on from Firefox first would delete its settings, so install over it. Then raise the version number in `browser-extensions` before merging anything else there, or the next merge sends the removed version again. Older versions are in this repository's history.

Keep this repository's name and owner. Installed add-ons look for updates at this exact address.
