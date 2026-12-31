# Moxi Voice

Voice turns speech into text on your own computer, for talking with the agent session you
have open. This version turns a sound file into text and gets and removes the speech
models; talking with a session comes later. It runs with the Moxi core and turns.

## Install

Until its first release the catalogue marks voice unreleased, so `moxi install voice`
wants `--from`. The install asks nothing and downloads no model.

## Commands

- `moxi voice hear FILE` prints the words spoken in an uncompressed PCM WAV file. The
  sound is turned into text on this computer's processor and goes nowhere else.
- `moxi voice models list` prints the models table: what each model is for, its
  languages, its size, where it comes from, its maker and its licence.
- `moxi voice models install [NAME]` downloads a model. `moxi voice models remove
  [NAME]` takes it away again. Without a name, both use the model the `speech_model`
  setting names.

## The speech model

Nothing is downloaded before you say yes. The first `hear`, or `models install`, asks:

    Download the speech model? 488 MB, once, from GitHub. Your voice is turned into text
    on this computer. The words then go to your agent, as if you had typed them.

With nobody at the keyboard, such as an agent running the command, it asks nothing,
downloads nothing and names `moxi voice models install` for you to run in your own
terminal. The download is checked against the size and SHA-256 this version of voice
pins. A download that breaks off, or a file that the publisher has changed, leaves
nothing behind, and the command says which of the two it was.

The models are unpacked in voice's data folder, under `models/`. `moxi voice models
remove` or `moxi uninstall voice --purge` removes them.

| model | languages | download | maker | licence |
|---|---|---|---|---|
| `parakeet`, the default: NVIDIA Parakeet TDT 0.6B v3, 8-bit, with punctuation | 25 European languages | 488 MB, from the [sherpa-onnx releases](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) | [NVIDIA](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |

The model runs through [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
(Apache-2.0), on the processor of any computer, on Linux, macOS and Windows; no
graphics card is needed. Speech in a language outside the table's has no model.

## For other modules

`moxi_voice.api.file_instructions(path)` is one line naming the command that turns that
sound file into text, for a module that has just written one to print.

## Settings

`speech_model` names the row of the models table to use: `parakeet`.
