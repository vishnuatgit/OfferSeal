# Releasing

The workflow `.github/workflows/release.yml` runs when a GitHub release is published. It checks that the tag matches the version in `pyproject.toml`, builds the package, checks the wheel installs and works, records where it was built (provenance), and publishes `hireproof` to PyPI with Trusted Publishing, so no token is stored anywhere.

## Once, before the first release (owner only)

1. **Make the repository public.** Provenance attestations need a public repository on the free plan.
2. **PyPI.** On pypi.org, sign in, then Your projects > Publishing > "Add a new pending publisher": project name `hireproof`, owner `vishnuatgit`, repository `HireProof`, workflow `release.yml`, environment `pypi`.
3. **GitHub.** Settings > Environments > New environment named `pypi`. Add yourself as a required reviewer, so nothing is published without your approval. Under "Deployment branches and tags", allow only the tag rule `v*`.

## Each release

1. Make sure `version` in `pyproject.toml` is the version you are releasing (for example `0.1.0`) and `CHANGELOG.md` has its section.
2. Releases > Draft a new release: new tag `v0.1.0` on `main` (it must equal `v` plus the version), title `HireProof 0.1.0`, paste the changelog section, Publish release.
3. Approve the `pypi` deployment when the workflow asks.
4. Check: the Release run is green, https://pypi.org/project/hireproof/ shows the version, and `pipx install hireproof && hireproof --version` prints it.
5. Optional, for anyone: `gh attestation verify <file> --repo vishnuatgit/HireProof` on a downloaded wheel or sdist proves it was built by this repository's workflow.

Build tools (`build`, `twine`) are pinned in the workflow; bump them through a normal pull request.
