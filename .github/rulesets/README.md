# Rulesets

GitHub only enforces rulesets on public repositories (or paid plans), so they're kept here and applied with:

```sh
for f in .github/rulesets/*.json; do gh api -X POST repos/parlorcade/parlorcade/rulesets --input "$f"; done
```

- **main.json:** `main` and the `release/**` branches can't be deleted or force-pushed. Every change arrives by squash-merged pull request with CI passing (`check (3.8)`, `check (3.10)`, `check (3.12)`, `build`, `stand-in (systest-tv, ubuntu-latest)`, `stand-in (removal-tv, ubuntu-24.04-arm)`), organization owners' too. In an emergency an owner can merge a pull request before the checks finish, but not push directly.
- **release-tags.json:** only organization owners can create, move or delete `v*` tags, which publish releases.
