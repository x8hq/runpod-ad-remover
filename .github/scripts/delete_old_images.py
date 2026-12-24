"""Delete the images on GHCR that no live tag uses any more. Runs after a successful build on main."""

import json
import os
import re
import subprocess
import urllib.request


def old_versions(versions, sha, parts_of):
    """Return the versions to delete, tagged ones first; parts_of gives the digests inside an image."""
    commit_tag = re.compile(r"-[0-9a-f]{7}$")
    live = [v for v in versions if any(not commit_tag.search(tag) for tag in v["tags"])]
    if not any(tag.endswith("-" + sha[:7]) for v in live for tag in v["tags"]):
        raise SystemExit("The new image is not live, nothing is deleted.")
    keep = {v["digest"] for v in live}
    for digest in sorted(keep):
        keep |= set(parts_of(digest))
    return sorted((v for v in versions if v["digest"] not in keep), key=lambda v: not v["tags"])


def gh(*args):
    return subprocess.run(["gh", "api", *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def get(url, **headers):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as answer:
        return json.load(answer)


def main():
    image = os.environ["GITHUB_REPOSITORY"]
    owner, name = image.split("/")
    path = f"users/{owner}/packages/container/{name}/versions"
    lines = gh("--paginate", path + "?per_page=100", "--jq", ".[] | {id, digest: .name, tags: .metadata.container.tags} | tojson")
    versions = [json.loads(line) for line in lines.splitlines()]
    token = get(f"https://ghcr.io/token?scope=repository:{image}:pull")["token"]
    accept = "application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json"

    def parts_of(digest):
        manifest = get(f"https://ghcr.io/v2/{image}/manifests/{digest}", Authorization="Bearer " + token, Accept=accept)
        return [part["digest"] for part in manifest.get("manifests", [])]

    for version in old_versions(versions, os.environ["GITHUB_SHA"], parts_of):
        gh("-X", "DELETE", f"{path}/{version['id']}")
        print("deleted", version["digest"], *version["tags"], flush=True)


if __name__ == "__main__":
    main()
