# Ollama on the AI box (NVIDIA CUDA, 12 GB)

KIRA's answers come from a local model. This file covers the three things that
decide whether that feels good or broken: the GPU, the context window, and
keeping the model warm.

## CUDA and the RTX 3060

The AI-box profile uses the normal CUDA Ollama image and reserves the NVIDIA GPU
through Docker Compose. The host needs two pieces before the container can see
the card:

```bash
nvidia-smi                       # driver works
nvidia-ctk --version             # NVIDIA Container Toolkit is installed
```

Register the Docker runtime once, then restart Docker:

```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

Check that Docker knows about the runtime:

```bash
docker info --format '{{json .Runtimes}}'
```

If Ollama starts but `ollama ps` says `100% CPU`:

1. Confirm `nvidia-smi` works on the host, outside Docker.
2. Confirm the compose service still has the `deploy.resources.reservations`
   GPU block and that `nvidia-ctk runtime configure` was run.
3. Check `docker logs kira-ollama` for a CUDA/driver mismatch. Update the host
   driver rather than trying to install CUDA inside the container.
4. As a temporary fallback, CPU inference works; it is just slow.

The 12 GB card is shared with the optional Frigate detector and the vision
model. Frigate defaults to CPU detection, which is fine for two cameras at
5 fps and leaves the GPU to Ollama. If you enable TensorRT detection, watch
`nvidia-smi` and expect the brain to reload under memory pressure.

## The context window (the silent failure)

Ollama defaults to **2048 tokens**. Hermes' system prompt plus tool schemas is
larger than that, so the model starts truncating its own instructions: it forgets
tools, repeats itself, or answers as if it had no Home Assistant access. It looks
like a bad model. It is a bad setting.

The supplied `config/ollama/Modelfile` fixes it:

```
FROM hermes3:8b
PARAMETER num_ctx 65536
```

and `install-ai-box.sh` creates the model:

```bash
docker compose --env-file .env -f compose/ai-box/docker-compose.yml \
  exec -T ollama ollama create hermes3:8b-64k -f /kira/Modelfile
```

Verify — this is the check people skip:

```bash
docker exec kira-ollama ollama ps
# NAME              ID     SIZE     PROCESSOR    CONTEXT   UNTIL
# hermes3:8b-64k    ...    6.1 GB   GPU/CPU      65536     23 hours
```

`CONTEXT 65536` and a GPU share are the target. If it says 2048, the model was
created from the wrong base or Hermes is pointed at `hermes3:8b` instead of
`hermes3:8b-64k` (check `config/hermes/config.yaml` after rendering).

### The VRAM trade-off

The 8B Q4 weights take about 4.7 GB. The 12 GB card leaves more room for the KV
cache than the old 8 GB reference build, so 64k with `q8_0` KV and flash attention
has useful headroom. The vision model is the other resident; if both are loaded
and answers slow down, inspect `ollama ps` and `nvidia-smi` rather than guessing.

If answers crawl:

```bash
# 32k is still far above the 2048 default and fits with more headroom.
docker compose --env-file .env -f compose/ai-box/docker-compose.yml exec -T ollama \
  sh -c 'sed -i "s/num_ctx 65536/num_ctx 32768/" /kira/Modelfile'
# then re-create hermes3:8b-64k from the edited file and restart hermes
```

Do not go below 16k: Hermes' tool schemas plus the KIRA persona will start
getting cut.

## Keeping the model warm

A cold 8B load takes 10–30 seconds on this class of hardware, which is a terrible
first answer of the evening. Three settings in compose handle it:

- `OLLAMA_KEEP_ALIVE=24h` — do not unload after five idle minutes.
- `OLLAMA_MAX_LOADED_MODELS=2` — brain and vision model can both be resident.
- `install-ai-box.sh` sends a warm-up `keep_alive` request after creating the model.

After a reboot, the first request is slow again unless something warms it. If you
care, add a cron:

```cron
@reboot sleep 60 && curl -fsS http://127.0.0.1:11434/api/generate \
  -d '{"model":"hermes3:8b-64k","keep_alive":"24h"}'
```

## Vision model

`qwen2.5vl:7b` describes camera snapshots. It is pulled by the installer but not
loaded until a person is detected, then it stays for its own keep-alive. With
12 GB the brain and vision model have more room than on the 8 GB reference box,
but a long context plus TensorRT detection can still force reloads. If you see
the brain reloading after every camera event, lower the vision `num_predict`
(already 120), use a smaller vision model, or leave Frigate’s detector on CPU.

## Models and their jobs

| model | job | where configured |
| --- | --- | --- |
| `hermes3:8b-64k` | all reasoning, tool calls, conversation | `KIRA_BRAIN_MODEL`, Hermes config |
| `qwen2.5vl:7b` | describe an unknown person from a snapshot | `KIRA_VISION_MODEL`, bridge |

There is deliberately no second conversational model. One brain, one personality,
one memory.
