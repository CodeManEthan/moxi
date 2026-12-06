# Changelog

## 0.1.0 (unreleased)

- Add `moxi remote run`: ship a git worktree or an empty tree to a recorded machine,
  stream one command's output, and return its exit status.
- Keep each run's temporary files in its marked work directory and remove the directory
  when the command ends, times out, loses its sender or is interrupted here.
- Sweep stale marked run directories at the start of each run. Guard the configured
  `work_dir` here and on the far machine, and never follow links or reparse points.
