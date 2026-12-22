#!/usr/bin/env python3
"""punct_server.py: resident punctuation + truecasing server for oido_worker.py.

Runs in the ~/sherpa venv (it needs sherpa_onnx, which the moonshine venv the
worker runs in does not have). Protocol is one line in, one line out on stdin/
stdout: the parent writes a phrase of lowercase, unpunctuated words and reads
back the same words with punctuation and capitalization. A blank line in -> a
blank line out. It prints "READY" to stderr once the model is loaded.

Model: sherpa-onnx-online-punct-en (CNN-BiLSTM, English). Override the folder
with OIDO_PUNCT_MODEL. ~115 ms per phrase on the Pi's CPU, single thread; the
GPU does the speech, so the cores are free.
"""
import os
import sys

MODEL_DIR = os.environ.get(
    "OIDO_PUNCT_MODEL",
    os.path.expanduser("~/models/sherpa-onnx-online-punct-en-2024-08-06"),
)


def load():
    import sherpa_onnx
    onnx = os.path.join(MODEL_DIR, "model.int8.onnx")
    if not os.path.isfile(onnx):
        onnx = os.path.join(MODEL_DIR, "model.onnx")
    cfg = sherpa_onnx.OnlinePunctuationConfig(
        model_config=sherpa_onnx.OnlinePunctuationModelConfig(
            cnn_bilstm=onnx,
            bpe_vocab=os.path.join(MODEL_DIR, "bpe.vocab"),
            num_threads=int(os.environ.get("OIDO_PUNCT_THREADS", "1")),
            provider="cpu",
        )
    )
    return sherpa_onnx.OnlinePunctuation(cfg)


def clean(text):
    text = text.strip()
    # the model sometimes ends a phrase on a comma; that reads badly as the last
    # word of a dictated line, so drop a trailing comma (the worker adds the
    # sentence-ending period itself, honouring OIDO_AUTO_PERIOD).
    while text and text[-1] in ", ":
        text = text[:-1]
    return text


def main():
    try:
        punct = load()
    except Exception as e:
        sys.stderr.write("punct load failed: %s\n" % e)
        sys.stderr.flush()
        return 1
    sys.stderr.write("READY\n")
    sys.stderr.flush()
    for line in sys.stdin:
        text = line.rstrip("\n")
        if not text.strip():
            sys.stdout.write("\n")
            sys.stdout.flush()
            continue
        try:
            result = clean(punct.add_punctuation_with_case(text))
        except Exception as e:
            sys.stderr.write("punct error: %s\n" % e)
            sys.stderr.flush()
            result = text          # pass the words through unchanged
        sys.stdout.write(result.replace("\n", " ") + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
