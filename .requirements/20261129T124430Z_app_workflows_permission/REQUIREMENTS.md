# The app requests the Workflows permission and registers under the organization

Ticket: DC-24 (finding in comment 12742). Owner approval: 2026-11-29,
"approve A" (add the permission, rather than have installers add the caller
file by hand).

## 1. As Is

- `app/manifest.json` requests contents, actions and pull_requests, all
  `write`. R-H4 states the same set; a contract test pins it.
- R-H1's welcome pull request adds the caller file under `.github/workflows/`.
  GitHub says an app that edits files there needs the **Workflows**
  permission, so that step would probably be refused. Not tried live.
- `scripts/make_register_page.py` and `app/REGISTRATION.md` register the app on
  a **personal** account. The engine repository belongs to an organization, and
  a private app installs only on the account that owns it.

## 2. To Be

The manifest, R-H4, the contract test and the runbook include Workflows
(`write`). The registration page and runbook register the app under the
organization that owns the engine repository.

## 3. Requirements

1. The manifest requests `workflows: write` in addition to the three
   permissions it requests today, and nothing else.
2. R-H4 in the product requirements names the permission and why.
3. The registration page posts to the registration address of the organization
   that owns the repository named in the manifest's `url`.
4. The runbook tells the operator to register under that organization, where to
   find the app's settings there, and to verify every requested permission.
5. The design document records the decision, the alternative and the risk.

## 4. Acceptance criteria

| Req | Accepted when |
| --- | --- |
| 1 | The contract test fails if `workflows` is missing, weakened to `read`, or any other permission is added |
| 2 | R-H4 lists "workflows write" with the reason and the approval date |
| 3 | A unit test fails if the form's action is not `https://github.com/organizations/<owner of manifest url>/settings/apps/new` |
| 4 | A test fails if the runbook's verification table does not show every requested permission as "Read and write"; the runbook names no personal-account registration address as the one to use |
| 5 | The design document's M7a section states the four permissions, why installers do not add the file by hand, and what a stolen key could do |

## 5. Testing plan

L2 contract (manifest; runbook table against manifest) and L1 unit (form
address). Tests are changed first and watched failing. No live registration:
it is an owner action (runbook), and the permission's effect is first provable
when the receiver opens a welcome pull request (dev test case 3.1).

## 6. Implementation plan

1. Contract test: canonical set gains `workflows`; two named mutations. Red.
   Then the manifest. Green.
2. Unit test: organization address derived from the manifest `url`. Red. Then
   `FORM_URL`. Green.
3. Contract test: runbook table lists each manifest permission. Red. Then the
   runbook. Green.
4. R-H4, design document, dev test plan, new step file; step index check.

## Third-party facts

| Fact | Source |
| --- | --- |
| Editing files in `.github/workflows` needs the Workflows repository permission | [Choosing permissions](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/choosing-permissions-for-a-github-app) |
| `workflows` is a permission key of app tokens; manifest `default_permissions` maps permission name to level | [GitHub Apps REST](https://docs.github.com/en/rest/apps/apps), [manifest flow](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-from-a-manifest) |
| An organization registers through `github.com/organizations/ORGANIZATION/settings/apps/new`; an organization owner (or app manager) can register | [manifest flow](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-from-a-manifest), [registering an app](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app) |
| Adding permissions to a registered app needs each installation's approval | [Approving updated permissions](https://docs.github.com/en/apps/using-github-apps/approving-updated-permissions-for-a-github-app) |

## Out of scope

- A receiver rule limiting what it writes with this permission (proposed to
  DC-24; not yet a requirement).
- Registering the app (owner action), and the caller file's name (open, DC-24).
