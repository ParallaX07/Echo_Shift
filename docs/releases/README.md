# Release notes

One Markdown file per version, named `<version>.md`, where the version matches
`version` in `pyproject.toml`. The release workflow uses the file verbatim as
the body of the GitHub Release, so write it as the release page.

- [0.2.0](0.2.0.md)
- [0.1.0](0.1.0.md)

## Optional itch.io upload

After a tag release has been published, the workflow can also push the
portable builds to itch.io with `butler`. It does this only when both settings
exist in the repository:

- the secret `BUTLER_API_KEY`: an itch.io API key
- the variable `ITCH_TARGET`: the page address, as `user/game`

Without them the step does nothing and the release is unaffected. It never
runs for manual runs. The channels are `windows` (the unzipped portable
folder), `linux` (the unpacked tarball) and `mac` (the Apple silicon app), each
uploaded with `--userversion` set to the version number. Intel Macs keep using
the GitHub release asset. Publishing the itch.io page stays a manual step.
