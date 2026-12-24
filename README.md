# runpod-ad-remover

Docker image for RunPod that removes ads and text burned into videos, with ProPainter. Minimal, with CUDA and without ComfyUI; made for ads that come and go in different places.

You mark the ads in your browser with `web/ad_marker.html`. The pod then cleans only a crop around each ad, at full resolution, and pastes it back. The frames just before and after an ad show the real background, so they are used to fill it.

Use it on videos you own or have permission to edit.

## Tags

| Tag | Model | GPU |
|---|---|---|
| `propainter` | ProPainter v0.1.0 | RTX 4090 (24 GB) |

There is no `latest` tag. After a successful build on `main`, older images are deleted, with their commit tags.

## RunPod Template

- Image: `ghcr.io/x8hq/runpod-ad-remover:propainter`
- CUDA version filter: 12.8 and everything newer
- Volume disk: mounted at `/workspace`, with room for about three times the video
- Start command: leave it empty; SSH and Jupyter come from the RunPod base image

The image has PyTorch 2.13, the newest version RunPod offers for CUDA 12.8. PyTorch 2.15 needs a CUDA 13 driver. Do not use Blackwell GPUs (RTX 50 series, RTX PRO 6000) with it: the torchvision operators that ProPainter needs do not work on them in the CUDA 12 builds.

### Without the Image

On a pod with the plain template `runpod/pytorch:3.1.1-cu1281-torch2130-ubuntu2404`:

```bash
apt-get update && apt-get install -y fonts-dejavu-core
/workspace/runpod-ad-remover/image/install.sh
```

Run it again after the pod has been stopped, because only `/workspace` is kept.

## Usage

1. On your computer, open `web/ad_marker.html` in a browser and open the video. The video is not uploaded.
2. Draw a box around an ad, mark its first and last frame, and repeat for every ad. Include any fade in the marked time.
3. Save `ads.txt` and copy it to `/workspace` together with the video, as `original.mp4`.
4. On the pod:

```bash
tmux new -s ads
cd /workspace
ad_tool check original.mp4
ad_tool all original.mp4
```

`check` writes previews with the red boxes to `check/`. The result is `final.mp4`. If a run stops, start it again; ads that are done are skipped.

| Command | What It Does |
|---|---|
| `ad_tool sheet` | timestamped overview pictures in `sheets/` |
| `ad_tool check` | a preview of every box in `check/` |
| `ad_tool cut` | the crops and masks, for use in other tools |
| `ad_tool clean` | fills the ads, into `cleaned/` |
| `ad_tool paste` | builds `final.mp4` from `cleaned/` |
| `ad_tool all` | `cut`, `clean` and `paste` |

A box can be at most 1248 x 688 pixels. Videos need a constant frame rate.

## Files

| Path | What It Is |
|---|---|
| `Dockerfile` | RunPod PyTorch image plus the tool |
| `image/install.sh` | installs ProPainter and `ad_tool` |
| `image/ad_tool.py` | cuts, cleans and pastes the ads |
| `image/requirements.txt` | pinned Python packages |
| `web/ad_marker.html` | marks the ads and saves `ads.txt` |
| `.github/` | builds the image and deletes old ones |

## License

MIT, see [LICENSE](LICENSE). ProPainter has its own license, NTU S-Lab License 1.0, for non-commercial use only. Its weights are downloaded on the first run. Font Awesome Free and JetBrains Mono are embedded in the page under their own licenses.
