# Shell agent host notes

Use one absolute private directory under the temporary directory (`$TMPDIR`, or `/tmp` when it is unset) for the whole migration. Confirm that the directory is outside the workspace file tree, Git, and all bundle sync roots.

Use the CLI's current profile or environment settings. Never read credential files such as `~/.databrickscfg` or print tokens; use `databricks current-user me -o json` to confirm the identity.

In one shell that stays open for the whole migration:

```sh
work="$(mktemp -d "${TMPDIR:-/tmp}/bundle-migration.XXXXXXXX")" || exit 1
work="$(cd "$work" && pwd -P)" || exit 1
readonly work
trap 'rm -rf -- "$work"' EXIT
```

If each command runs in a new shell, as in Claude Code or Codex, the trap would delete the directory when the first command ends. Create the directory once with the same `mktemp` and `pwd -P` lines but no trap, and note its absolute path. Start every later command with these lines, which stop unless the path is a staging directory that `mktemp` made in the temporary directory:

```sh
work=<that path>
test "$(dirname "$work")" = "$(cd "${TMPDIR:-/tmp}" && pwd -P)" || exit 1
case "$(basename "$work")" in bundle-migration.?*) ;; *) exit 1 ;; esac
test -d "$work" || exit 1
```

Run `rm -rf -- "$work"` after them in the same turn that the migration finishes, stops, or is cancelled, and tell the user. If the host denies the removal, name the folder that is left.

Make the isolated copy before you show the proposal (Discover and propose, step 5). Copy the bundle once to `$work/bundle` without following symlinks. Omit `.databricks/`, which holds deployment state, but copy each target's `.databricks/bundle/<target>/variable-overrides.json` that exists to the same path: validation reads variable values from it. Stop if the copy is incomplete or contains symlinks. From `$work/bundle`, run `databricks bundle validate -t <target> -o json` for each target that core.md's step 3 validated (a new bundle skips these runs: core.md's step 5 names its first result). Then apply every proposed copy, create, and edit inside the copy once, and run the same validations again. Compare each target's two results before approval as core.md's step 5 says.

Reuse `$work` for the export and the plan. A host may not show its command rules until a command runs (Claude Code asks per command), so probe before any bundle write: save one of the staged validation outputs above into `$work` the way you will save the plan, below. If the rules allow neither shell redirection nor a script that writes a command's stdout to a file, or the probe fails or is denied, the plan cannot be saved, so describe the move but do not execute it. Unless the rules leave out shell redirection, save the complete plan with it, with the type file's plan key, such as `jobs.$key` for a job:

```sh
databricks bundle plan --select "jobs.$key" -t "$target" -o json > "$work/plan.json"
```

If they leave out shell redirection but let you run a script, for example with `python`, do not try redirection: save the plan with a short script that runs the same command and writes its stdout to `$work/plan.json`. Never retype the plan into a file: deploy applies the file as it is. If the user, a permission prompt, or a policy denies a write that the rules allowed, do not try it another way. If the plan cannot be saved, stop before deploy and follow the `Bound, deploy declined` row of core.md's "If the move stops" table.

Inspect the whole file before deployment. Migration approval is the user's explicit yes in chat to the whole shown proposal, not a CLI or tool permission prompt, a saved allow rule, or auto mode. An answer to a clarifying question, such as which target to use, is not approval: show the proposal and wait for an explicit yes. Do not write bundle files, run `databricks bundle deployment bind ... --auto-approve`, or make any other binding or deployment write until that yes. The same yes covers the bind after a passing validation. Get the deploy approval in chat as well, after you show the plan. If the shell cannot retain the same staging directory across approval waits, do not execute the migration. Cleanup removes only staging; it does not undo bundle writes, binding, or deployment.

Before the first bundle write, keep the reviewed previous contents of every file you will edit, the root include too, in `$work`. If a validation after writing fails, roll back at once, before any other step: delete each file you created and restore each file you edited from its reviewed previous contents, but only while it still holds exactly what you wrote. Leave and report any file changed since. Then report what you restored.
