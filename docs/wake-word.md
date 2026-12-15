# Training the "KIRA" wake word

KIRA does not ship a wake-word model. It ships the pipeline and the training
recipe, because a wake word trained on someone else's voice, in someone else's
room, is a worse experience than one you train yourself. Training takes under an
hour on a free Google Colab GPU.

Everything below is open source (Apache-2.0, dscripka/openWakeWord). Nothing is
uploaded except the synthetic clips Colab generates.

## The notebook

Start with the simple one — it is an end-to-end form, no code editing:

**<https://colab.research.google.com/drive/1q1oe2zOyZp7UsB3jJiQ1IFn8z5YfjwEb>**

The detailed notebook, if you want to tune the training (recommended once the
simple one works):

**<https://colab.research.google.com/github/dscripka/openWakeWord/blob/main/notebooks/automatic_model_training.ipynb>**

## Steps

1. Open the notebook in Colab. Runtime → Change runtime type → **T4 GPU**.
2. Set the target phrase to exactly:

   ```python
   target_word = "kira"
   ```

   Two syllables, hard K. It works well. Do **not** train "hey kira" unless you
   always want to say "hey" — the model matches what you train.

3. Number of positive clips: leave the default (`n_samples = 50000`) for the
   first run. It takes roughly 20–40 minutes on a T4.
4. Run all cells. When training finishes, the notebook writes a model to the
   output folder (usually `my_custom_model/kira.tflite`, or `model.tflite` you
   rename). Download it.
5. Put it in the repo:

   ```bash
   cp ~/Downloads/kira.tflite config/wakeword/kira.tflite
   ```

   The file is gitignored: models are build artefacts, not source.

6. Restart the wake service so it picks the model up:

   ```bash
   docker compose --env-file .env -f compose/ai-box/docker-compose.yml restart openwakeword
   docker compose --env-file .env -f compose/ai-box/docker-compose.yml logs -f openwakeword
   ```

   You should see it discover `kira` (2.1.0 logs `Ready`; the old `--preload-model` flag is
   gone because that version ignores it). If it says the model is missing, the file
   name and the model's internal name must both be `kira` — openWakeWord uses the
   `.tflite` filename as the model name.

7. For each satellite, either copy the same file to `~/kira.tflite` before
   running the installer, or let the satellite use the AI box's wake service:

   ```bash
   bash scripts/satellite/pi-zero-2w-install.sh --name kira-hall --wake-url 192.168.1.20:10400 --yes
   ```

## Tuning

| symptom | fix |
| --- | --- |
| wakes on the TV or on "Kiera/Cairo" | raise the threshold: `WAKE_THRESHOLD=0.7` in `.env`, restart `openwakeword` |
| has to be shouted | lower to `0.5`, and check the mic gain on the satellite (auto-gain 15 is a good start) |
| wakes constantly with no speech | the model overfit; retrain with more negative clips, or train with a different target phrase length |
| misses when music is playing | expected with openWakeWord; audio enhancement on the satellite helps, and a 2Mic HAT beats a bare USB mic |

`WAKE_THRESHOLD` is passed to the container as `--threshold`. There is no single
right value: tune it in the room, at the volume the house actually uses.

## Verifying without Home Assistant

The wake service is a plain Wyoming server. You can talk to it directly:

```bash
printf '{"type":"describe"}\n' | nc -w 2 127.0.0.1 10400
```

and, with `--debug` on the container, it prints the detection score for every
frame. A well-trained model produces a clear spike above 0.6 when you say the
word and stays under 0.1 for normal speech.

## Why a custom model at all

The stock openWakeWord models are `hey_jarvis`, `ok_nabu`, `hey_mycroft` and a
handful of others. None of them are "KIRA", and borrowing one would mean the
panel's name and the wake word disagree. Training takes an hour; renaming the
product takes longer.
