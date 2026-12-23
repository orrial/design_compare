# DC-45: Add `list_tree` and `read_file` to `Session`

## As Is

`Session` in `app/receiver/github.py` provides GitHub REST calls for the
welcome and dispatch flows. It has no way to enumerate a commit tree or
read a file by content — both are needed by the welcome flow to inspect
the target repo's default branch.

## To Be

`Session` gains two read methods that the welcome flow can call without any
fallback: `list_tree` and `read_file`. Both follow the existing `get_json`
pattern and raise `ApiError` on a non-2xx response.

## Requirements

1. `Session.list_tree(repo: str, sha: str) -> list[str]` calls
   `GET /repos/{repo}/git/trees/{sha}?recursive=1` and returns every file
   path in the tree as a flat list of strings.

2. `Session.read_file(repo: str, path: str, ref: str) -> str` calls
   `GET /repos/{repo}/contents/{path}?ref={ref}`, base64-decodes the
   `content` field, and returns the file content as a UTF-8 string.

3. Both methods raise `ApiError` on any non-2xx response (the existing
   `_request` → `get_json` chain already does this; no extra handling is
   required).

## Acceptance Criteria

**R1** (`list_tree`):
- Given a successful response, returns exactly the `path` field of every
  object in the tree's `tree` array, in order.
- Given a non-2xx response, raises `ApiError`.

**R2** (`read_file`):
- Given a successful response whose `content` field is base64-encoded text,
  returns the decoded UTF-8 string.
- Given a non-2xx response, raises `ApiError`.

**R3** (interface contract):
- `Session` exposes `list_tree` as a callable attribute.
- `Session` exposes `read_file` as a callable attribute.

## Testing Plan

Layer allocation:
- **L1 (component)** — unit tests in `tests/unit/test_receiver_github.py`:
  mock `urllib.request.urlopen` to control the response; prove the return-
  value logic and the error path.
- **L2 (contract)** — single test in
  `tests/integration/test_receiver_contract.py`: assert both methods are
  present and callable on `Session`.

No L3/L4 coverage is added here; the welcome flow's subsystem test
(test_receiver_subsystem.py) is the natural higher-level home once the
welcome flow uses these methods, but that is out of scope for DC-45.

Test cases:

| ID | Layer | Scenario | Expected |
|----|-------|----------|----------|
| TC-01 | L1 | `list_tree` with 3-item tree response | Returns `["a.py", "b.py", "c.txt"]` |
| TC-02 | L1 | `list_tree` with 404 response | Raises `ApiError` |
| TC-03 | L1 | `read_file` with base64 `hello` content | Returns `"hello"` |
| TC-04 | L1 | `read_file` with 404 response | Raises `ApiError` |
| TC-05 | L2 | `Session` has `list_tree` attribute | Attribute is callable |
| TC-06 | L2 | `Session` has `read_file` attribute | Attribute is callable |

## Implementation Plan

1. **Write unit tests (TC-01..TC-04)** in `tests/unit/test_receiver_github.py`
   — verify they fail (methods not yet present).
   Verify: `pytest tests/unit/test_receiver_github.py` exits non-zero.

2. **Write contract test (TC-05..TC-06)** in
   `tests/integration/test_receiver_contract.py`
   — verify it fails.
   Verify: `pytest tests/integration/test_receiver_contract.py -k github_session` exits non-zero.

3. **Add `list_tree` and `read_file` to `Session`** in
   `app/receiver/github.py` (in the `# -- Reads` section, after `get_contents`).
   Verify: `pytest tests/unit/test_receiver_github.py tests/integration/test_receiver_contract.py` exits zero.

4. **Run full unit + integration suites** to confirm no regressions.
   Verify: `pytest tests/unit/ tests/integration/` exits zero.
