# Workbench regression tests

Pure reducer / NDJSON tests need Node only:

```powershell
node --test tests/web/timeline.test.cjs
```

DOM tests use jsdom as an external development tool, not an application dependency.
Start `python -m uvicorn app:app --host 127.0.0.1 --port 8876` with `PYTHONPATH=src;tools`.
In another PowerShell terminal:

```powershell
npm install --prefix "$env:TEMP/ast-verifier-ui-test" --no-audit --no-fund jsdom
$env:AST_UI_NODE_MODULES = "$env:TEMP/ast-verifier-ui-test"
node --test tests/web/*.test.cjs
```

The DOM tests fetch `/api/demo` from that development server once, then mock analysis responses. They do not call an LLM. Set `AST_UI_BASE_URL` to the full alternative `/api/demo` URL if needed. Without jsdom, DOM tests explicitly skip; all frontend tests must pass without skips before release.

`presentation.test.cjs` checks the grouped technical model, disclosure, query merging, missing histories, loop methods and revised verdicts. The P0 DOM tests exercise the three-stage UI, five-control limit, bilingual text, trusted-ID requests, dynamic witness arithmetic, no fake VERIFIED trace, opt-in logs, HTTP/stream errors and late-response isolation.
