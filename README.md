# runpod-ad-remover

Docker image for RunPod that removes ads and text burned into videos, with ProPainter. Minimal, with CUDA and without ComfyUI; made for ads that come and go in different places.

A web page on port 8080 does everything: upload the video, mark the ads, clean them, compare and download. Only a crop around each ad is cleaned, at full resolution, and pasted back. The frames just before and after an ad show the real background, so they are used to fill it.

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
- HTTP ports: 8080 for the web page, 8888 for JupyterLab
- TCP port: 22 for SSH
- Start command: leave it empty

### Environment Variables

```
WEB_PASSWORD={{ RUNPOD_SECRET_WEB_PASSWORD }}
JUPYTER_PASSWORD={{ RUNPOD_SECRET_JUPYTER_PASSWORD }}
```

`WEB_PASSWORD` is required for the web page; without it the page does not start, but the pod does. The browser asks for a user name too: any name works. Use a long random password, because the address of the pod is public.

`JUPYTER_PASSWORD` is optional; without it JupyterLab does not start. RunPod fills in `PUBLIC_KEY` for SSH from the key in your account.

The image has PyTorch 2.13, the newest version RunPod offers for CUDA 12.8. PyTorch 2.15 needs a CUDA 13 driver. Do not use Blackwell GPUs (RTX 50 series, RTX PRO 6000) with it: the torchvision operators that ProPainter needs do not work on them in the CUDA 12 builds.

### Without the Image

On a pod with the plain template `runpod/pytorch:3.1.1-cu1281-torch2130-ubuntu2404`:

```bash
apt-get update && apt-get install -y fonts-dejavu-core
/workspace/runpod-ad-remover/image/install.sh
tmux new -s web ad_marker
```

Set the same ports and variables. Run it again after the pod has been stopped, because only `/workspace` is kept.

## Usage

1. Open port 8080 of the pod from the RunPod console and enter the password.
2. Open the video. It is uploaded while you mark the ads; if the upload stops, open the same file again to go on.
3. Draw a box around an ad, mark its first and last frame, and repeat for every ad. Include any fade in the marked time.
4. Press "Clean Video". You can close the page; the pod keeps working.
5. Compare with "Show Result", then download.

Everything is kept in `/workspace/videos`, one directory per video. Stop the pod when you are done, or it keeps billing.

### Command Line

`web/ad_marker.html` also works as a file on your computer, without the pod: mark the ads and save `ads.txt`. Copy it to `/workspace` with the video, then:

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
| `image/install.sh` | installs ProPainter, `ad_tool` and `ad_marker` |
| `image/ad_tool.py` | cuts, cleans and pastes the ads |
| `image/server.py` | serves the web page and runs `ad_tool` |
| `image/post_start.sh` | starts the web page with the pod |
| `image/requirements.txt` | pinned Python packages |
| `web/ad_marker.html` | the web page |
| `.github/` | builds the image and deletes old ones |

## License

MIT, see [LICENSE](LICENSE). ProPainter has its own license, NTU S-Lab License 1.0, for non-commercial use only. Its weights are downloaded on the first run. Font Awesome Free and JetBrains Mono are embedded in the page under their own licenses.
