# .NET + React Full-Stack Template

Run a .NET 11 modular monolith, a React 19 frontend, and PostgreSQL with Docker Compose. The parent pins the backend and frontend as Git submodules. The API uses QuickApi v3, Wolverine and module-owned PostgreSQL schemas. See the [project rules](AGENTS.md), [backend rules](src/backend/AGENTS.md) and [client rules](src/client/AGENTS.md).

| Path | Repository |
| --- | --- |
| `src/backend` | [.NET Modular Monolith Template](https://github.com/Walfhand/dotnet-modular-monolith-template) |
| `src/client` | [React Vite Frontend Template](https://github.com/Walfhand/react-vite-frontend-template) |

## Start the stack

Choose **Use this template** on GitHub and clone your new repository. From its root, use Docker Compose 2.20 or later and Make.

```sh
git submodule update --init --recursive
cp .env.example .env
make up-all
```

- Open the [frontend](http://127.0.0.1:3000).
- Explore the API at [Scalar](http://127.0.0.1:8080/scalar).
- Use `make down` to stop the stack and keep the PostgreSQL volume.

Set `API_PORT` and `CLIENT_PORT` in `.env` to change the host ports. Compose includes the backend's API and PostgreSQL services and starts the frontend alongside them.

## Customize the submodules

Creating the parent leaves both URLs pointing at the upstream templates. Before developing a product, create a repository from each child template and update the URLs and initial revisions to match your own repositories. Run `git submodule sync --recursive` on existing clones. For private projects, configure GHCR read access for both parent CI and the deployment server as described below. Replace the example and its Playwright scenarios together.

## Test the stack

With Node.js 24 and Docker, run `make e2e-local-all`. Playwright checks the OpenAPI contract, order creation and retrieval, replacing order lines with an ETag, a stale write rejected with 412, typed ProblemDetails errors, language switching and browser access to the API. The backend's own CI runs its architecture and PostgreSQL integration tests.

## Test and deploy published images

`docker-compose.staging.yml` runs the backend and client images with PostgreSQL and a named database volume. Set the variables listed in `.env.staging.example` in Dokploy with a fresh database password, the public client origin and the API path `/api/v1` or its public URL. Route the domain to service `client` on internal port 3000. The client proxies `/api` to `http://api:8080`. No host ports are published.

Use `make e2e-release` to test the deployment Compose file with both image digests fixed. In a development checkout, provide `BACKEND_IMAGE` and `CLIENT_IMAGE` as environment variables containing the image references to test. Docker and Node.js 24 are sufficient. This command runs without child checkouts, binds the two test ports to loopback and removes its temporary PostgreSQL volume on exit.

## Releases

Use the same owner for the parent and its two children, named `<parent>.backend` and `<parent>.client`. On each child, PRs check the Docker build. Successful pushes to main publish `ghcr.io/<owner>/<child>:sha-<40-character-commit>`. Enable Actions on generated repositories. Configure the deployment host for private pulls separately. Do not copy Docker credentials into the source tree.

Parent CI can use `GITHUB_TOKEN` with [Actions read access to both packages](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility). For a private parent owned by a user, you can instead supply a repository Actions secret named `GHCR_READ_TOKEN` with only the `read:packages` scope. This token can read every package available to its owner. Keep it out of the public template. A secret on a template is not copied into generated repositories.

Run `gh workflow run fullstack-ci.yml --ref main` from the generated parent to pull and verify both pinned images on Actions without creating a release or deploying. The PR workflow skips the pull.

Parent PRs only check the gitlinks, Compose and release logic. A push to main does not deploy. The Factory chooses a new RC tag on the parent after the final issue and pointer update, or on a staging request. It starts at `v0.1.0-rc.1`, increments the RC number and moves to the next patch after a stable version. The tag workflow verifies the OCI labels and pins both image digests before Playwright. Only successful runs publish a single commit to `deploy/<RC>` with `release.json` and the rendered `docker-compose.staging.yml`. The Factory verifies the exact deployment commit and requests staging through Dokploy with auto-deploy and submodules disabled. For a transient failure, rerun the same workflow and resume the same Factory task. A code change requires a new candidate.

For production, connect Dokploy to `deploy/production` and `docker-compose.yml`, with submodules off. Set the parent Actions variable `PRODUCTION_SIGNING_KEY` to the release operator's SSH **public** key. Keep the private key off the runner and agent host. `PRODUCTION_APPROVER` defaults to the repository owner. Restrict changes to deployment branches, tag rules, workflows and variables independently of the agent token. The authorized operator signs the stable tag on the exact commit of the latest successful RC for that version. The workflow reuses the tested digests and rejects a different commit, an unsigned tag or an older version.

```sh
git fetch origin --tags
git -c gpg.format=ssh -c user.signingkey=/path/to/personal-key tag -s v0.1.0 v0.1.0-rc.1 -m "Approve v0.1.0"
git push origin refs/tags/v0.1.0
```
