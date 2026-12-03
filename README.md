# news-blast

Daily local-news digest for Red Deer & area: research -> JSON -> static site -> GitHub Pages,
with a short post to Discord #news-blast linking the day's page.

```
digests/YYYY-MM-DD.json   one file per day (source of truth: headline, summary, outlet, url, image)
fetch_images.py           adds a lead photo per story (og:image) into images/ + writes it to the JSON
generate.py               JSON -> docs/ (index, per-day pages, archive, RSS, style.css, images)
publish.py                generate + git commit + push to GitHub (Pages serves main:/docs)
render_discord.py         newest digest -> compact <=1800-char chat post
images/                   downloaded photos (committed; generator copies them into docs/images)
docs/                     build output (committed; this is what Pages serves)
```

## Setup — already done on this host

Live at <https://quintary1.github.io/news-blast/> (repo `quintary1/news-blast`,
public, Pages serving `main:/docs`).

Auth uses the authenticated `gh` CLI: `publish.py` reads the token from
`GITHUB_TOKEN`/`GH_TOKEN`, then `gh auth token`, then `~/.hermes/.env`. `gh auth
setup-git` is configured, so plain `git push` also works.

### Rebuilding from scratch / another machine

```bash
gh auth login                                   # or: echo GITHUB_TOKEN=... >> ~/.hermes/.env
gh auth setup-git
gh repo create YOURNAME/news-blast --public
cp config.example.json config.json              # set repo + base_url
python3 publish.py --setup                      # build, push, enable Pages from main:/docs
```

`--setup` enables Pages *after* the first push on purpose: creating Pages on a repo
with no commits returns 404.

## Daily

```bash
cd ~/news-blast && python3 fetch_images.py --date $(TZ=America/Edmonton date +%F)   # photos
python3 publish.py                                                                    # rebuild + push
python3 render_discord.py                                                             # chat post text
```

`fetch_images.py` falls back to the `images.weserv.nl` proxy when a CDN is unreachable
(rdnewsNOW's `media-cdn.socastsrm.com` times out from this host) and prunes image files
no digest references. Pillow lives in `~/.venvs/imgen`; the script re-execs itself there.

## Layout note

Pages is configured for "main branch / docs folder". `.nojekyll` is written on every
build so Pages serves the files as-is. Publishing a new day only adds
`digests/<date>.html` and rewrites `index.html`, `archive.html`, `feed.xml`.
