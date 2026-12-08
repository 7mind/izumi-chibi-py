# Claude Code Instructions

## Code Style Guidelines
- Always use explicit imports without "if TYPE_CHECKING" pattern
- Use actual types instead of quoted class names in type annotations
- Follow the existing code style and patterns in the project
- Never add backward compatibility or legacy support code
- Adhere to fail-fast approach, use assertions instead of conditional fallbacks
- Always remove debug scripts and other artifacts after debugging

## Development Commands

### Quick Commands
- Run all checks: `uv run python scripts.py check` (tests, ruff, mypy for Python 3.12 and 3.14, pyright for the Python of the environment)
- Run tests only: `uv run python scripts.py test`
- Run the tests and pyright on Python 3.12, 3.13 and 3.14: `uv run python scripts.py matrix`
- Run linting only: `uv run python scripts.py lint`
- Run type checking only: `uv run python scripts.py typecheck`
- Build the distributions and check what they hold: `uv run python scripts.py dist`
- Check that the tests notice every listed mutant: `uv run python scripts.py mutants`

### Individual Commands
- Run tests: `uv run pytest`
- Run linting: `uv run ruff check`
- Run type checking: `uv run mypy src tests tools examples` or `uv run pyright` (pyright checks for the Python of its environment: code for one version only, such as the branch for 3.14 in `functoid.py`, is checked by `matrix` and by the CI)
- Auto-fix formatting: `uv run ruff format .`
- Auto-fix linting: `uv run ruff check --fix`

## Type Checking
The package has no runtime dependency and makes no runtime type checks of components:
- That an implementation fits its key is stated by the static signatures of the DSL (`type[T]`, `Callable[..., T]`)
- `mypy --strict` and pyright in strict mode must pass on `src/`; mypy also checks `tests/`, `tools/` and `examples/`, pyright also `tests/**/typing_cases.py`
- mypy runs with the error code `type-abstract` disabled, because keys are often abstract classes or protocols
- No `# type: ignore`, `# pyright: ignore` or `noqa` without a reason on the same line
- Every `match` on an enumeration or a closed union ends in `case _: assert_never(value)`

## Tests
- Tests are packages: every directory under `tests/` has an empty `__init__.py`, and support code is imported by its qualified name (`from tests.conformance.model import ...`)
- A warning fails a test (`filterwarnings = ["error"]`)
- `tests/docs/` executes every Python block of `README.md` and `docs/*.md` that is not marked as a fragment, and compares quotations and outputs; `tests/docs/support.py` describes the markers
- The numbers of blocks per document are asserted in `tests/docs/test_documents.py` and change with the documents

## Project Structure
This is `chibi-izumi`, a Python dependency injection library (import `izumi.distage`) that ports the core of Scala's distage.
- `src/izumi/distage/`: the package; `_solver/` holds the rule that selects bindings, on integers; `cli/` the command line of role applications; `roles/` the role launcher
- `tests/`: `solver`, `conformance` (recorded answers of Scala distage), `definition`, `planner`, `provision`, `cli`, `roles`, `docs`
- `tools/mutate/`: the mutant runner and the list of mutants
- `examples/`: `quickstart.py`, which the README quotes, `shop/` (also a role application: `python -m examples.shop :help`) and `benchmark.py`
- `docs/`: the specification of selection (`activation-semantics.md`), `roles.md`, `architecture.md`, `design-decisions.md`, `upstream-reference.md`, `migration-0.2.md`
