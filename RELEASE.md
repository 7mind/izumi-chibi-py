# Release Process

This project uses **single-source versioning** - you only need to update the version in one place.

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
uv run python scripts.py matrix    # the tests on Python 3.12, 3.13 and 3.14
uv run python scripts.py mutants   # every listed change to the library must fail a test
uv run python scripts.py dist      # build into a temporary directory and check what the distributions hold
```

### 2. Update Version

Edit `src/izumi/__init__.py` and change the version:

```python
__version__ = "0.2.1"  # or whatever the new version is
```

### 3. Commit and Tag

```bash
git add src/izumi/__init__.py
git commit -m "Bump version to 0.2.1"
git tag v0.2.1
git push origin main --tags
```

### 4. Build and Publish

```bash
# Clean previous builds
rm -rf dist/

# Build package (version is read automatically from __init__.py)
uv build

# Check the build
ls -lh dist/
twine check dist/*

# Upload to PyPI (test first)
twine upload --repository testpypi dist/*

# Upload to production PyPI
twine upload dist/*
```

## Notes

- **No need to edit `pyproject.toml`** for version changes
- Git tag should match the version (e.g., `v0.2.1` for version `0.2.1`)
- The build system automatically extracts `__version__` from `__init__.py`
- This ensures version consistency across package metadata and Python imports
- The sdist holds only what `[tool.hatch.build.targets.sdist]` in `pyproject.toml` lists, and
  `scripts.py dist` fails if a distribution holds anything else: build from a clean checkout all
  the same
