---
title: Hilda the Séance Oracle
emoji: 🔮
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: A 5-minute bilingual voice tarot séance, 100% Kyutai models
---

# Hilda the Séance Oracle: lobby

This free CPU Space is the front door of the game. It wakes the GPU copies of the game and sends you to the
first one that is ready:

- [Chakoh/seance](https://huggingface.co/spaces/Chakoh/seance) (NVIDIA L4)
- [Chakoh/hilda-A10G](https://huggingface.co/spaces/Chakoh/hilda-A10G) (NVIDIA A10G)

Hugging Face gives a sleeping Space's GPU back, and on wake-up it may find none free. Two copies on different GPU
types, behind a lobby that never needs a GPU, keep the game reachable. GPUs are only woken while someone waits on
this page.

Code, credits and licences: https://github.com/Constantin-Paris/hilda-seance-oracle (`lobby/` folder).

Setup: add a Space secret `HF_TOKEN`, a fine-grained token with write access to the two game Spaces only.
