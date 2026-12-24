# AGENTS.md: Rules for runpod-ad-remover

Docker image for RunPod that removes burned-in ads from videos with ProPainter.
`README.md` has the usage and the list of files.

## Rules

- Pin every version: the base image, `image/requirements.txt` and the
  ProPainter commit in `image/install.sh`. Newest stable, no pre-releases.
- Keep a base image that runs on CUDA 12.8 drivers; the README says why.
- `image/install.sh` must also work on a plain RunPod PyTorch template.
- `web/ad_marker.html` stays one file that works offline and contains only
  ASCII: icons and special characters are escaped, never literal.
- All text on the page is in US title case (AP style), and every element sits on
  a 4px grid.
- The web page never starts without `WEB_PASSWORD`. No password in the image or
  the logs; they come from the RunPod template.
- The weights are downloaded at run time and checked against the checksums in
  `image/ad_tool.py`; they are not part of the image.
- A push to `main` that changes the image files builds and publishes the image,
  then deletes the older ones.

## Branches, Commits, and Pull Requests

- Branches: `type/topic`, with the types of the commits, in lower case with
  hyphens, e.g. `feat/sam-masks`. `main` is the only branch that stays.
- Commits: conventional commits with a scope, e.g.
  `feat(tool): add the clean command`. No attribution lines.
- Pull request titles: written the same way as commits.
- Never push without being asked.
