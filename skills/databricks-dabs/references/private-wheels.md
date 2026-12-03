# Private Wheels

Use this guide when a job installs a package from a private index. Keep the index token out of the bundle, the command line, and your answer.

## Download the wheel

Before each deploy, download only that package's wheel on the developer's machine, from the bundle root. Pass the index URL with the token in the `PIP_INDEX_URL` environment variable, never as a command-line argument, because other local users can read the command line:

```bash
PIP_INDEX_URL="https://${TOKEN}@<index-host>/simple" pip download -d dist <pkg>==<version> --no-deps --only-binary=:all: --python-version <cluster Python, for example 3.12>
```

- `--only-binary=:all:` fails instead of fetching a source archive.
- Get the cluster's Python version from the Databricks Runtime release notes. Pass it for every wheel, because a `py3-none-any` wheel can still declare a `Requires-Python` that the cluster does not meet.
- A platform wheel also needs the cluster's platform, for example `--platform manylinux2014_x86_64`.
- Never write the token's value into a file, a command, or your answer.

## Reference the wheel from the job

- Reference the wheel from the task, relative to the YAML file that defines the job: `- whl: ./dist/<pkg>-<version>-*.whl` in `databricks.yml`, and `../dist/...` in `resources/*.yml`.
- The file name uses the normalized package name: each run of `-`, `_` or `.` becomes one `_`, so `my-lib` and `my.lib` both become `my_lib-1.0.0-py3-none-any.whl`. Copy the letter case from the file that the index serves; do not assume lowercase.
- `bundle deploy` uploads the wheel, so the cluster never contacts the index.
