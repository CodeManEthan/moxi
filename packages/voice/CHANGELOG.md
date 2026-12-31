# Changelog

## Unreleased

- `moxi voice hear FILE` prints the words spoken in a WAV file, turned into text on
  this computer's processor with sherpa-onnx; it asks before the model's first download.
  `moxi_voice.api.file_instructions(path)` names that command for a file.
- `moxi voice models list`, `install` and `remove`: the speech models table with each
  model's size, languages, maker and licence, and a download pinned by address and
  SHA-256 that asks first. An uninstall with `--purge` removes the models.
- Added the Voice module and the `moxi voice` command.
