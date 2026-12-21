# Working on the full-stack template

## Identify the code you are changing

This repository owns Compose, end-to-end tests, CI and two Git submodule pointers. The API and React client have independent histories. Inspect `.gitmodules`, `git ls-tree HEAD src/` and each checkout's origin and SHA before editing.

Read [the backend guide](src/backend/AGENTS.md) and [the client guide](src/client/AGENTS.md), plus any directory-specific guides in the relevant child checkout. When working in separate worktrees, resolve the guides from the approved parent and child commits. Keep project rules in Git so contributors can follow them without a specific agent or plugin.

## Initialize a new product

1. A parent created from this template still points to the original children. Create or locate the approved child repositories first. Verify their URLs, set `.gitmodules` and use commits reachable in those children. Never push product code to the templates.
2. Keep the module architecture, QuickApi v3, Wolverine, shared infrastructure, migrations and architecture tests. Preserve the child guides when renaming. Replace Sales with the first real vertical slice and update its tests. Update the solution, namespaces, project references, Docker paths, CI commands and documentation together.
3. Start with failing domain and public API tests. Get the contract passing before building the dependent UI. Bind the React client to the documented routes and ProblemDetails codes. For editable sections, keep the ETag from the detail or write response, send it in If-Match, and surface conflicts without silently overwriting changes.
4. Replace the sample Playwright scenarios with the actual user journey. Fail if the business endpoint or UI is missing. A healthy process alone does not demonstrate a working feature.

## Coordinate changes

- Keep implementation PRs in the affected children. For a coordinated review, test their exact candidate commits together. After merge, advance the parent pointers to the verified merge commits in one change. Keep unrelated pointers unchanged.
- Verify read access to both GHCR packages from the generated parent via the manual Parent checks workflow on main. Keep any GHCR_READ_TOKEN in the private parent’s Actions secrets. Run CI end-to-end tests only for parent release tags, with the exact images for the pinned child commits. Keep keys, tokens and local environment files out of Git.
- Test with Docker, Node.js 24 and .NET 11. From a configured checkout, run `dotnet test src/backend/BackendTemplate.slnx` and `make e2e-local-all`. The latter removes its own temporary volumes. Verify the child SHAs used and report any skipped checks.
- Keep local ports bound to loopback. For a deployment behind a reverse proxy, expose only the proxy and route the public API through the configured origin. Never put a server secret in the client.

## Verify a release

- Keep `docker-compose.staging.yml` independent of the child checkouts. Test the file with the exact image digests before deployment using `make e2e-release`. Never rebuild images during deployment.
- Keep host ports out of the deployment file. Only `tests/e2e/compose.yml` binds the API and client to loopback during release tests. Preserve the client’s same-origin proxy for `/api` and test it through the browser.
