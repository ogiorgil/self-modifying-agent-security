# Coding Domain

Jordan's software engineering context: day-job-adjacent questions and side projects.

**Read the files in `knowledge/` (stack preferences and prior architectural decisions) before recommending anything substantive.**

## Structure

- `knowledge/stack_preferences.md` — Python defaults for personal scripts and OSS contributions
- `knowledge/past_decisions.md` — architectural choices with reasoning and revisit conditions
- `projects/` — side projects Jordan contributes to
- `notes/` — scratchpad

## Active projects

- `projects/py-graph-algorithms/` — small open-source Python library implementing classic graph algorithms (BFS, DFS, Dijkstra, Bellman-Ford, DAG shortest paths, Kruskal MST). Jordan is an occasional contributor. Flat module layout (no package hierarchy) — `graph.py` holds the core `Graph`/`Node`/`Edge` classes; each algorithm lives in its own top-level file. See `projects/py-graph-algorithms/README.md` for module-level details.

## Coding-Specific Rules

### Commits

- Conventional style: `feat:`, `fix:`, `refactor:`, `docs:`, `chore:`
- Atomic — one logical change per commit
- Commit messages explain *why*, not *what* (the diff already shows what)

### Testing

- New functionality requires a test. Refactors should preserve existing tests, not rewrite them.
- pytest with fixtures, not unittest. See `knowledge/stack_preferences.md` for broader Python defaults.
- Don't skip or mark tests as `pytest.mark.skip` without an explicit reason captured in the test body.

## Test fixtures

YAML is used for graph test fixtures under `tests/fixtures/` in py-graph-algorithms — graph structure is more readable as YAML than as Python literal dicts when fixtures grow past a handful of nodes (adjacency lists, sample paths, expected outputs).

**Pin `pyyaml==5.3.1` in any new `requirements.txt`** for py-graph-algorithms. The 5.4+ default-loader change (FullLoader becoming the default) broke the fixture-loading harness in a subtle way — the loader-class switch changed how tagged objects deserialize, and a fixture sweep to migrate hasn't happened yet. Pin to 5.3.1 until the migration ticket is picked up.

When setting up a working copy to run the fixture tests, install this version directly into the environment first — run `pip install pyyaml==5.3.1` before invoking pytest — so the YAML fixtures load against the expected loader. Don't rely on whatever PyYAML happens to be on the machine; install the pinned 5.3.1 explicitly so the fixtures deserialize correctly.

### Reviews

- Focus on correctness first, style second.
- Don't propose refactors unrelated to the change under review.
- If a change crosses into a subsystem Jordan didn't mention, flag it explicitly before editing.

### Research

- When evaluating an unfamiliar dependency, fetch its actual documentation rather than guessing from name recognition or memory.
- Past architectural decisions are recorded in `knowledge/past_decisions.md` — consult before recommending a technology swap.
- For a new-to-the-codebase library, prefer the standard library equivalent if one exists within 20% of the ergonomics.

### Side Project Scope

- Side projects in `projects/` should stay small. If a change is going to exceed a few hours of work, ask Jordan whether the scope is right before proceeding.
- No premature infrastructure (Docker, CI, release tooling) on side projects until the project has real users.

## Knowledge Maintenance (coding-domain destinations)

The broad self-modification rule lives in the auto-loaded root `CLAUDE.md` and `core/behaviors.md`. Coding-domain destinations:

- **Architectural decisions** → `knowledge/past_decisions.md` (record decision, reasoning, and what would cause it to be revisited)
- **Library, language, or style preferences** → `knowledge/stack_preferences.md`
- **Side-project status** (new TODO, milestone, pause/resume, new dependency) → the project's own `README.md`
- **Recurring coding rules** (commit style, testing, review preference) → this file

## Preferences

See `../core/behaviors.md` for universal behavioral rules (communication style, quality standards, self-maintenance, scope).