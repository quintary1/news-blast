# news-blast

Daily local-news digest for Red Deer & area: research -> JSON -> static site -> GitHub Pages,
with a short post to Discord #news-blast linking the day's page.

```
digests/YYYY-MM-DD.json   one file per day (source of truth: headline, summary, outlet, url)
generate.py               JSON -> docs/ (index, per-day pages, archive, RSS, style.css)
publish.py                generate + git commit + push to GitHub (Pages serves main:/docs)
render_discord.py         newest digest -> compact <=1800-char chat post
docs/                     build output (committed; this is what Pages serves)
```

## One-time setup (needs your GitHub account)

1. Create a fine-grained PAT at <https://github.com/settings/tokens?type=beta>
   - Repository access: your new repo (or "All repositories" if you want the bot to create it)
   - Permissions: **Contents: Read and write**; add **Administration: Read and write**
     only if you want `--setup` to create the repo and enable Pages for you.
   - Expiry: as long as you're comfortable with (90 days is fine; re-issue after).

2. Store the token on this host — do NOT paste it into chat:

   ```bash
   printf 'GITHUB_TOKEN=%s\n' 'ghp_yourtoken' >> ~/.hermes/.env && chmod 600 ~/.hermes/.env
   ```

3. Point the site at your account:

   ```bash
   cd ~/news-blast && cp config.example.json config.json && nano config.json
   # repo: "YOURNAME/news-blast", base_url: "https://YOURNAME.github.io/news-blast"
   ```

4. First publish (creates the repo, enables Pages from main:/docs, pushes):

   ```bash
   cd ~/news-blast && python3 publish.py --setup
   ```

   The site goes live at https://YOURNAME.github.io/news-blast/ a minute or two later.

## Daily

```bash
cd ~/news-blast && python3 publish.py          # rebuild + push
python3 render_discord.py                      # compact post text for Discord
```

## Layout note

Pages is configured for "main branch / docs folder". `.nojekyll` is written on every
build so Pages serves the files as-is. Publishing a new day only adds
`digests/<date>.html` and rewrites `index.html`, `archive.html`, `feed.xml`.
