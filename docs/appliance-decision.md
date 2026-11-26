# KIRA Appliance vs. Fedora desktop app

A decision record, not a build plan for both. It answers one question: for the
dedicated AI box (Ryzen 5 5500 / 32 GB / RTX 3060 / 500 GB NVMe + 4 TB SkyHawk),
is a bootc appliance image the right packaging, or should this be a desktop app on
a Fedora install?

**Verdict: the appliance still wins — but narrowly, and only with the small scope
at the end of this file.** The desktop app's real advantage is "works today with no
build machinery", which the existing `docker compose` path already provides. What
it cannot fix is the thing that actually breaks this box: an NVIDIA/kernel pair
that fails on the machine instead of at build time.

---

## What the three options actually are

| | A. Fedora Workstation + KIRA app | B. Fedora atomic (Silverblue/Kinoite) + KIRA app | C. bootc appliance image |
| --- | --- | --- | --- |
| OS owner | user, `dnf` | user, `rpm-ostree` | you, built and pinned |
| What you build | tray app, autostart, supervision, RPM/Flatpak, update prompt | same app, worse host | one Containerfile, systemd units, first-boot |
| How KIRA starts | app in the user session | app in the user session | `kira.service`, before any login |
| NVIDIA arrives via | RPM Fusion akmod on the host | layered akmod on an atomic host | baked into the image with the kernel |
| Update unit | kernel, driver, docker, app — all separate | rpm-ostree deployment + separate layered akmod | one image deployment |
| Recovery | `dnf history undo`, or live USB + chroot | `rpm-ostree rollback` (driver may not roll back with it) | boot previous deployment / `bootc rollback` |
| Repeatable reinstall | no — every install is the same manual sequence | partly | yes — same ISO, same result |

Option B is the tempting middle and the worst of the three: a layered `akmod-nvidia`
is reported not to travel with the rollback deployment, and composing deployments
with layered akmods is a recurring failure on Silverblue (tracked issue #709, open
since Aug 2026). It gets atomic updates for everything except the one component
that matters.

---

## 1. Maintenance burden

**Appliance — additive, not a fork.** Everything KIRA runs on the AI box is already
containers; the only host-side surface is docker + compose, curl, openssl,
`envsubst`, the NVIDIA driver, the container toolkit and a mounted `/srv/media`.
The appliance bakes exactly that list and copies the existing
`compose/ai-box/docker-compose.yml` into the image. The compose file stays the
single source of truth for both paths, so the two do not drift. New artifacts to
maintain: one Containerfile, ~3 systemd units, a `config.toml` for the installer,
a Makefile. Estimated 1–2 days for a first working image, then ~15 minutes per
rebuild mostly unattended.

The cost the appliance adds that the desktop app does not: **an image
distribution point**. `bootc upgrade` wants a registry or a local container store.
Smallest honest answer is a tiny registry container on the HA box, or rebuilding
from a USB ISO each time (fine at one box, tedious at three). That is the real
price of this option and it should be named, not hidden.

**Desktop app — new code, and it is the part that does not exist yet.** There is no
Electron/Tauri shell, no tray, no autostart, no supervision in this repo today.
Building one means: a tray process, "close minimises with a warning", start at
login, process supervision with restart, a health surface, and packaging that can
actually run `docker compose` (a Flatpak cannot reach the host daemon without
`flatpak-spawn` gymnastics, so realistically an RPM plus a repo). On top of that
the OS itself becomes yours to keep: `dnf` upgrades of docker, kernel and driver,
plus an unmanaged repo checkout and `.env`.

Net: the appliance is ~200 lines of packaging you write once; the desktop app is a
new program plus an OS you now look after. The appliance wins here, and it is not
close.

## 2. NVIDIA and update risk

This is the axis that decides it.

**Mutable Fedora (A):** `akmod-nvidia` rebuilds against the new kernel at boot. When
that fails — missing `kernel-devel-matched`, kernel newer than the driver, the
recurring resolver conflict — the *box* is what is broken, and the failure surfaces
after a reboot. On a workstation the driver also drives the display, so a bad
update can mean no desktop at all. For KIRA specifically there is a nastier variant:
the module fails to load, Ollama silently drops to CPU inference, and nothing
errors. The house just reports that KIRA got stupid.

**Appliance (C):** kernel and kmod are built into the same image and deployed
atomically, so the "rebuild on the host after a kernel bump" step does not exist. If
a Fedora kernel outruns the driver, the *image build* fails, you keep the image you
already have, and the box never sees it. That inversion is the whole argument:
failure moves from the household's machine into CI, where you can look at it.

Residual risks on the appliance, stated plainly:

- **Frozen driver.** The 3060 is fixed hardware, so this costs nothing until a new
  driver is actually needed — then you rebuild.
- **Docker's repo lagging a new Fedora release.** `docker-ce` comes from Docker's own
  repo; that repo usually trails a fresh Fedora by weeks. Mitigation: pin the image
  to Fedora **N-1**, never the newest, and never `:latest`.
- **Secure Boot.** A signed prebuilt kmod (ublue-os akmods) or a kmod you build in
  the image is only usable with Secure Boot off, or after a one-time MOK enrolment
  at the console. v1 says: Secure Boot off, documented. Do not pretend it is
  automatic.
- **CUDA/driver pairing.** Pinning the driver in the image also pins it against the
  `ollama/ollama` CUDA image, which is the pairing you actually want stable.

The desktop app inherits every one of these except that it can also break the
display. It cannot improve on any of them, because it does not own the driver.

## 3. Recovery

**Appliance.** A bad image is one reboot away from the previous deployment —
bootc stages A/B and `bootc rollback` flips the bootloader back. `/var` (docker
volumes, models, `kira.sqlite3`, the Frigate DB) is untouched by upgrades, and the
4 TB media disk is a separate mount, so reinstalling the OS never touches
recordings. Worst case is a reinstall from the same ISO, and the only data worth
saving is small: `.env` secrets and `aliases.yaml`.

Two caveats worth writing down before anyone relies on this:

- `bootc rollback` is one deployment deep. Keep the last known-good ISO/tag; do not
  assume you can walk back three updates.
- A reinstall wipes `/var` unless it is a separate mount. Playlists are
  re-derivable, the Frigate DB is rebuildable, models are re-downloadable — so the
  loss is bounded, but it is not zero, and it should be a documented step.

**Desktop app.** If a driver update takes the box down, the recovery procedure is
`dnf history undo` or a live USB and a chroot — unfamiliar, and it needs a monitor
and keyboard on a machine that is supposed to live under a desk. Worse, the app adds
a failure mode the appliance does not have: a tray process that lives in a user
session means the assistant's uptime depends on somebody being logged in. That
directly contradicts the requirement that KIRA starts with the PC and stays up until
explicitly closed. A system unit does not have that problem.

## 4. Time to a working box

Estimates, flagged as estimates:

| step | A/B (desktop + app) | C (appliance) |
| --- | --- | --- |
| build the packaging | 4–6 days (tray, autostart, supervision, RPM, docs) | 1–2 days (Containerfile, units, first-boot, BIB) |
| install the OS | 30 min, manually each time | flash ISO, unattended install, ~10 min |
| NVIDIA + docker | RPM Fusion, MOK, reboot, toolkit, restart docker | already in the image |
| model downloads | ~10 GB, unchanged | ~10 GB, unchanged |
| Home Assistant wiring | manual, unchanged | manual, unchanged |
| second machine | repeat everything by hand | same ISO |

The honest result: on **first** install the two are comparable, because the model
pull and the HA UI clicks dominate either way. The appliance wins on the **second**
install and on every update after that. And the desktop app's 4–6 days buy something
the user did not ask for — a window on a machine that is meant to be a headless
appliance.

---

## Where the desktop app genuinely wins

Do not bury this:

1. **Zero new machinery, today.** `./install-ai-box.sh` plus Fedora is a working box
   this afternoon. An image needs a registry, a build loop and a VM cycle first.
2. **Someone else's machine.** If KIRA is ever installed on a PC that is also
   somebody's desktop — a gaming PC, the laptop with the eGPU — a tray app is the
   right shape. An appliance image is not installable there.
3. **Debuggability for a developer.** A mutable host with a shell is easier to poke
   at than an immutable image. That is exactly why the compose path should stay as
   the development and recovery route, not be replaced.

So the split is: **appliance for the dedicated box, compose for development and
recovery, tray app only if KIRA ever ships to a desktop.** That also means the
desktop app is not rejected — it is deferred to a product that does not exist yet.

---

## Smallest VM-testable MVP

If the appliance direction holds, this is the scope that proves it without building
the whole product. All of it is testable in QEMU except the GPU.

### Image shape

```
FROM quay.io/fedora/fedora-bootc:<pin N-1>        # pinned tag, never :latest

# 1. host tools the compose stack needs, pinned
#    docker-ce + compose plugin (Docker's Fedora repo), curl, openssl, envsubst
# 2. NVIDIA: prebuilt signed kmod baked with the kernel
#    (ublue-os akmods-nvidia), or built here against kernel-devel-matched
# 3. nvidia-container-toolkit, then nvidia-ctk runtime configure --runtime=docker
# 4. payload: compose/ai-box + config/ copied to /usr/share/kira (unmodified)
# 5. units enabled: kira.service, kira-prepare.service
```

### Runtime layout

Two services (`bridge`, `kira-core`) are built from source by compose rather than
pulled as images, so their build contexts travel inside the image too. A registry
would replace them with published images; the registry is out of scope for this
MVP, so `docker compose up` builds them once on the box.

| path | holds | survives upgrade |
| --- | --- | --- |
| `/usr/share/kira/compose`, `/usr/share/kira/config` | the repo's compose file and default configs | replaced by the image |
| `/etc/kira/` | `.env`, `aliases.yaml`, config overrides | yes (3-way merged) |
| `/var/lib/kira/` | rendered Hermes config, generated secrets | yes |
| `/var/lib/docker` | models, bridge SQLite, Frigate DB volume | yes |
| `/srv/media` | Frigate recordings, music, drop, movies — created and owned by `kira prepare`, never on the root filesystem | separate disk, untouched |

Units, in full:

- `kira-prepare.service` (oneshot, runs every boot, idempotent — `kira prepare`):
  create state, create and chown the media directories on the mounted disk,
  generate `KIRA_TOKEN` / `KIRA_HERMES_KEY` / `KIRA_RESEARCH_KEY` /
  `SEARXNG_SECRET` on first boot, write `/etc/kira/.env` mode 0600, then re-render
  the Hermes configs and its `.env` on every boot so a late `HASS_TOKEN` takes
  effect. It warns when `/srv/media` is not a mount point; `kira.service` is the
  unit that refuses to start without it (`RequiresMountsFor`), so a box with no
  disk still boots and is still reachable.
- `kira.service`: `RequiresMountsFor=/srv/media`, `After=docker.service`,
  `ExecStart=docker compose -f /usr/share/kira/compose/ai-box/docker-compose.yml up -d`,
  `ExecStop=... down`. A missing media mount is then a loud systemd failure, not
  recordings quietly filling the NVMe.
- `kira-models.service` (oneshot, not in the boot path): `ollama pull` +
  `ollama create … -f /Modelfile` + warm-up. Boot must not depend on 10 GB of
  downloads; this is a separate, resumable step.

### VM test loop (the acceptance criteria)

1. `make image` → `make qcow2` (bootc-image-builder, `--type qcow2`) → boot in QEMU
   with no GPU.
2. First boot: `systemctl is-system-running` reaches `running`; `kira-prepare`
   generated `/etc/kira/.env` 0600 and created the media directories once a
   second disk is mounted at `/srv/media`; `kira.service` is active.
3. `curl -fsS http://127.0.0.1:8787/healthz` from inside the VM; panel answers on
   8088.
4. Pull one small model, ask the bridge one question: routing still works with the
   GPU absent (CPU inference) — this is the degradation path that matters.
5. Rebuild with a bumped tag, `bootc upgrade`, reboot, confirm the stack comes back
   and `/var/lib/kira` and `/etc/kira` are intact.
6. `bootc rollback`, reboot, confirm the previous image boots with the same state.
7. `bootc status` shows exactly two deployments and the correct image reference.

Steps 1–5 and 7 are scripted: run `kira-acceptance` inside the booted image
(`--ask` also sends one routed question; needs a pulled model), and it checks
that Home Assistant answers on `HA_HOST` with the stored `HASS_TOKEN` — the
appliance is useless without that. It prints PASS/FAIL/SKIP and exits non-zero
on any failure. The upgrade and rollback in
step 5–6 stay manual — they need a rebuilt image to upgrade to.

That is the whole gate: OS, units, first-boot, secrets, state persistence, upgrade,
rollback. It does not prove the GPU, the model speed, Frigate, or the 4 TB mount
timing — those need the real box.

---

## Leave out of v1

| left out | why |
| --- | --- |
| Desktop session, kiosk, autologin wallpaper | KIRA CORE is a LAN page; a compositor is a whole second product and another update surface |
| Tray app / "close minimises" / GUI updater | needs a session; contradicts "runs until explicitly closed" |
| Secure Boot signing and auto-enrolment | one-time console step either way; v1 documents Secure Boot off |
| Automatic updates (`bootc-fetch-apply-updates.timer`) | an unattended reboot in the middle of an evening is worse than a stale image; v2 with a maintenance window |
| Formatting or mounting the 4 TB disk | `RequiresMountsFor` plus one documented fstab line is enough; disk ownership is a separate, riskier feature |
| Frigate acceptance | it starts with no cameras and logs that; do not gate v1 on cameras, zones or TensorRT |
| SearXNG / Chromium acceptance | present in the compose file, not part of the gate |
| Home Assistant box image | different machine, different job (see `docs/ha-box.md`) |
| Fleet management, auto-enrolment, remote telemetry | one box; there is nothing to manage and telemetry is out by policy |
| Branding, plymouth, OEM provisioning | cosmetic, and this is not cleared for public release |
| Model updates baked into the image | models are pulled at runtime into `/var`; baking them would make every rebuild a multi-GB download |

---

## What would change the verdict

Written down so this is a decision and not a preference:

- If the box must also be somebody's **desktop**, the appliance is out. Build the
  tray app.
- If maintaining **one more build artifact** (and a place to publish it) is
  unacceptable, stop at a Fedora branch in `install-ai-box.sh` plus a system unit —
  that gets most of the repeatability and none of the pipeline, and it is a
  legitimate choice. Accept that the kernel/NVIDIA failure stays on the box.
- If the image cannot be made to **boot and roll back reliably in a VM**, the
  premise fails and the compose path is the answer.

## Sources

- bootc upgrade/rollback semantics — <https://bootc.dev/bootc/upgrades.html>
- bootc-image-builder output types including `qcow2` and `bootc-installer` —
  <https://github.com/osbuild/bootc-image-builder>
- NVIDIA kmods for atomic images, prebuilt and signed by Universal Blue —
  <https://github.com/ublue-os/akmods>
- recurring rpm-ostree compose failures with layered `akmod-nvidia` (community
  report, still open) — <https://github.com/fedora-silverblue/issue-tracker/issues/709>

## Status

The MVP exists: [`appliance/Containerfile`](../appliance/Containerfile), the three
units in [`appliance/systemd/`](../appliance/systemd), the `kira` helper they call,
and `make -C appliance qcow2`. Deliberately still absent: kiosk, a registry, and
the `bootc-fetch-apply-updates.timer`.

Not run: the image has never been built here, so the qcow2, the first boot, the
upgrade and the rollback are all unverified. The two steps most likely to need
adjustment are the prebuilt NVIDIA kmods (they must match the exact kernel in
`fedora-bootc:44`) and Docker's Fedora repository. `install-ai-box.sh` and
`compose/ai-box/docker-compose.yml` remain the working install path until that
build is green on a real machine.
