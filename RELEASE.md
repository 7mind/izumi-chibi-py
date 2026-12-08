# Release Process

This project uses **single-source versioning** - you only need to update the version in one place.
A release is published by the workflow `.github/workflows/ci.yml` when a tag `v*` is pushed.

## Version Management

The version is defined **only** in `src/izumi/__init__.py`:

```python
__version__ = "0.2.0"
```

The `pyproject.toml` dynamically reads this version using hatchling's version plugin:
```toml
[project]
dynamic = ["version"]

[tool.hatch.version]
path = "src/izumi/__init__.py"
```

## Release Steps

### 1. Check

```bash
uv run python scripts.py check     # tests, ruff, mypy, pyright
uv run python scripts.py matrix    # the tests and pyright on Python 3.12, 3.13 and 3.14
uv run python scripts.py mutants   # every listed change to the library must fail a test
uv run python scripts.py dist      # build into a temporary directory and check what the distributions hold
```

### 2. Update Version

Edit `src/izumi/__init__.py` and change the version:

```python
__version__ = "0.2.1"  # or whatever the new version is
```

### 3. Try the distributions (optional)

Whatever is to be tried outside the repository is tried now, before the tag: once the tag is
pushed, the version is on PyPI and cannot be uploaded again.

```bash
rm -rf dist/
uv build
twine check dist/*
twine upload --repository testpypi dist/*   # needs an account on TestPyPI
```

### 4. Commit and Tag

```bash
git add src/izumi/__init__.py
git commit -m "Bump version to 0.2.1"
git push origin main            # wait until the workflow has passed on main
git tag -a v0.2.1               # the message of the tag becomes the text of the GitHub release
git push origin v0.2.1
```

The first 20 lines of the message of an annotated tag are the text of the release; a lightweight
tag (`git tag v0.2.1`) gives the message of its commit instead. Pushing the branch first shows
whether the workflow passes before the tag makes it publish: a tag whose run fails stays behind.

### 5. The workflow publishes

The push of the tag starts `.github/workflows/ci.yml`, which does the rest by itself:

- `test`: lint, type checks and the tests on Python 3.12, 3.13 and 3.14;
- `build`: `scripts.py dist`, `uv build` and `twine check`, and the distributions as an artifact;
- `publish`: uploads that artifact to PyPI;
- `release`: creates the GitHub release of the tag with the wheel and the sdist attached; a tag
  with a hyphen in its name is marked as a pre-release.

There is no manual upload after the tag. `publish` and `release` both wait for `build` and do not
wait for each other: when `test` or `build` fails, nothing is published. A version that has
reached PyPI cannot be uploaded again; a mistake in it is corrected under a new version.

## Notes

- **No need to edit `pyproject.toml`** for version changes
- Git tag should match the version (e.g., `v0.2.1` for version `0.2.1`)
- The build system automatically extracts `__version__` from `__init__.py`
- This ensures version consistency across package metadata and Python imports
- The sdist holds only what `[tool.hatch.build.targets.sdist]` in `pyproject.toml` lists, and
  `scripts.py dist` fails if a distribution holds anything else
