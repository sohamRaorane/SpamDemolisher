# SpecOracle report viewer

Use Node 20.19+ or 22.12+ and npm. From the repository root, run

```sh
npm --prefix ui ci
npm --prefix ui run dev
```

Open the local URL printed by Vite. Choose or drop a SpecOracle Markdown report up to 16 MiB. The browser reads the file locally. Closing the tab clears the view.

For a PR check, start with the verdict and next step. Expand the failure to see its test name, file and assertion when available. Compare the original code, proposed code and original tests on the proposed code. Check **Not checked** before relying on the result.

If the report includes replay arguments, select Bash or PowerShell. Review the paths and trust assertion before copying the command. Run it from the original working directory with the same reviewed files and Docker image. The viewer never runs commands.

Older check and scope reports have separate summaries. Other files open as plain text.

## Verify

```sh
npm --prefix ui test
npm --prefix ui run build
npm --prefix ui run preview
```

The preview serves the compiled files from `ui/dist`.
