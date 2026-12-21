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

Creating the parent leaves both URLs pointing at the upstream templates. Before developing a product, create a repository from each child template and update the URLs and initial revisions to match your own repositories. Run `git submodule sync --recursive` on existing clones. For private projects, configure read-only CI access to each child. Replace the example and its Playwright scenarios together.

## Test the stack

With Node.js 24 and Docker, run `make e2e-local-all`. Playwright checks the OpenAPI contract, order creation and retrieval, replacing order lines with an ETag, a stale write rejected with 412, typed ProblemDetails errors, language switching and browser access to the API. The GitHub Actions workflow also runs the backend's architecture and PostgreSQL integration tests.
