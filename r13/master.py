"""Run the pinned Cloud C13 exporter after EmulationStation closes a MASTER scrape."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as XML

CLOUD = "417a4783399e2e0ae382eb1873e28a275ccbb92b"
GAME = re.compile(r"[A-Za-z0-9_-]{1,48}")
SYSTEM = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
LIMIT = 32 * 1024 * 1024


def read(path):
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if not raw or len(raw) > LIMIT:
        raise ValueError("Invalid editorial input size")
    return raw


def durable_replace(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as scratch:
        temp = Path(scratch.name)
        try:
            scratch.write(raw)
            scratch.flush()
            os.fsync(scratch.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def delta(plan, confirmation, scrapes, *, since=None):
    """Select only games whose launch resources have confirmed additions/changes."""
    changes = confirmation["changes"]
    if (confirmation["generation"] != plan["inventory_generation"]
            or changes["revision"] != plan["inventory_revision"] or changes["schema"] != 1):
        raise ValueError("Editorial inventory cursor mismatch")
    expected = confirmation["from_revision"]
    since = expected if since is None else since
    if type(since) is not int or not expected <= since <= changes["revision"]:
        raise ValueError("Invalid completed editorial cursor")
    current = {}
    for item in changes["operations"]:
        expected += 1
        if item["revision"] != expected or item["operation"] not in ("add", "modify", "remove"):
            raise ValueError("Unconfirmed editorial inventory sequence")
        current[item["path"]] = item
    if expected != changes["revision"]:
        raise ValueError("Incomplete editorial inventory sequence")

    paths = []
    for system, platform in plan["platforms"].items():
        if not SYSTEM.fullmatch(system):
            raise ValueError("Invalid editorial system")
        for game_id, game in platform["games"].items():
            if not GAME.fullmatch(game_id):
                raise ValueError("Invalid editorial game identity")
            launch = game["launch"]
            ids = [launch[key] for key in ("primary", "port_script") if key in launch]
            ids += launch.get("bios", []) + launch.get("discs", []) + launch.get("dependencies", [])
            for references in launch.get("disc_files", {}).values():
                ids += references
            changed = False
            for key in ids:
                resource = platform["resources"][key]
                item = current.get(resource["path"])
                if item is None:
                    continue
                if (item["operation"] == "remove" or item["size"] != resource["bytes"]
                        or item["sha256"] != resource["sha256"]):
                    raise ValueError("Editorial resource differs from confirmation")
                changed |= item["revision"] > since
            if changed:
                marker = scrapes / system / (game_id + ".cloud")
                if marker.is_symlink() or not marker.is_file() or marker.resolve() != marker:
                    raise ValueError("Invalid editorial marker path")
                paths.append(str(marker))
    return sorted(paths)


def stage_scrape(scrapes, stage, plan):
    """Snapshot native XML and artwork into the layout required by C13."""
    for system, platform in plan["platforms"].items():
        if not SYSTEM.fullmatch(system):
            raise ValueError("Invalid editorial platform")
        source = scrapes / system
        xml = read(source / "gamelist.xml").decode("utf-8")
        if "<!DOCTYPE" in xml:
            raise ValueError("Unexpected gamelist DTD")
        document = XML.fromstring(xml)
        target = stage / system
        images = target / "images"
        images.mkdir(parents=True)
        expected = {"./" + key + ".cloud" for key in platform["games"]}
        markers = [game.findtext("path") for game in document]
        if (document.tag != "gameList" or set(markers) != expected or len(markers) != len(expected)
                or any(game.tag != "game" or not game.findtext("name", "").strip() for game in document)):
            raise ValueError("Incomplete native gamelist")
        for game in document:
            for field in ("image", "thumbnail", "marquee"):
                node = game.find(field)
                if node is None or not node.text:
                    continue
                path = Path(node.text)
                path = path if path.is_absolute() else source / path
                if not path.is_relative_to(scrapes) or ".." in path.parts:
                    raise ValueError("Scraped image outside the editorial staging area")
                resolved = path.resolve(strict=True)
                if resolved != path or not resolved.is_file():
                    raise ValueError("Scraped image outside the editorial staging area")
                data = read(resolved)
                if len(data) > 8 * 1024 * 1024:
                    raise ValueError("Scraped image exceeds C13 size limit")
                name = hashlib.sha256(data).hexdigest() + resolved.suffix.lower()
                (images / name).write_bytes(data)
                node.text = "./images/" + name
        XML.ElementTree(document).write(target / "gamelist.xml", encoding="utf-8")
        for game_id, game in platform["games"].items():
            producer = game.get("producer")
            if producer is None:
                continue
            version = producer["version"]
            if not GAME.fullmatch(game_id) or not re.fullmatch(r"[0-9][A-Za-z0-9._-]{0,62}", version):
                raise ValueError("Invalid producer identity")
            for arch, reference in producer["manifests"].items():
                name = f"gaming/ports/{game_id}/{version}/{arch}.json"
                if arch not in ("ng", "ne") or reference["path"] != name:
                    raise ValueError("Invalid producer path")
                original = scrapes / name
                if original.resolve() != original:
                    raise ValueError("Producer staging path contains a symlink")
                duplicate = stage / name
                duplicate.parent.mkdir(parents=True, exist_ok=True)
                duplicate.write_bytes(read(original))


def closed_snapshot_key(stage, fingerprint):
    digest = hashlib.sha256(fingerprint.encode())
    for path in sorted(stage.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(stage).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(read(path)).digest())
    return digest.hexdigest().encode()


def pinned_exporter(root):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True)
    if git("rev-parse", "HEAD").strip() != CLOUD or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Cloud checkout differs from the audited exporter")
    return [sys.executable, "-IB", "-c",
            "import runpy,sys;sys.path[:0]=[sys.argv.pop(1),sys.argv.pop(1)];"
            "runpy.run_module('tools.gaming_emuelec_editorial',run_name='__main__')",
            str(root), str(root / "service.cloud.masqelec")]


def main(action):
    if os.environ.get("MASQELEC_C13_ROLE") != "MASTER":
        raise ValueError("C13 editorial close requires MASTER")
    config_path = Path(os.environ["MASQELEC_C13_EDITORIAL_CONFIG"])
    config = json.loads(read(config_path))
    plan_path, proof_path, scrapes, inbox, cloud = (
        Path(config[key]).resolve(strict=True)
        for key in ("plan", "confirmed_export", "scrapes", "inbox", "cloud"))
    targets = Path(os.environ["MASQELEC_C13_EDITORIAL_DELTA"])
    # The receipt is EmuELEC's local staging state, separate from Cloud ready.json.
    ticket = targets.with_suffix(".ticket")
    receipt = targets.with_suffix(".closed")
    plan_raw, proof_raw = read(plan_path), read(proof_path)
    plan = json.loads(plan_raw)
    proof = json.loads(proof_raw)
    fingerprint = config["library_id"] + hashlib.sha256(plan_raw).hexdigest() + hashlib.sha256(proof_raw).hexdigest()
    ready = inbox / "ready.json"
    previous = None
    if ready.is_file():
        marker = json.loads(read(ready))
        sha = marker.get("sha256", "")
        if marker.get("schema") != 1 or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise ValueError("Invalid existing C13 ready marker")
        raw = read(inbox / "generations" / sha / "editorial.json")
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("Existing C13 editorial snapshot changed")
        prior = json.loads(raw)
        previous = prior["inventory_revision"]
        if prior["revision"] >= plan["revision"]:
            expected = ("inventory_generation", "inventory_revision", "updated_at", "key_id")
            if prior["revision"] != plan["revision"] or any(prior[key] != plan[key] for key in expected):
                raise ValueError("C13 editorial revision has already been closed")
            if action == "prepare":
                durable_replace(targets, b"")
            return
    paths = delta(plan, proof, scrapes, since=previous)
    retirement_only = previous is not None and any(
        item["revision"] > previous and item["operation"] == "remove"
        for item in proof["changes"]["operations"]
    )
    selection = "".join(path + "\n" for path in paths).encode()
    if action == "prepare":
        durable_replace(ticket, fingerprint.encode())
        durable_replace(targets, selection)
        if receipt.is_file() and main("retry"):
            durable_replace(targets, b"")
            return
        if not selection and retirement_only:
            return main("close")
        return
    if ((not selection and not retirement_only) or read(ticket).decode() != fingerprint
            or targets.stat().st_size != len(selection) or targets.read_bytes() != selection):
        raise ValueError("Confirmed editorial input changed during scraping")
    with tempfile.TemporaryDirectory(prefix=".c13-export-", dir=scrapes.parent) as temp:
        stage = Path(temp)
        try:
            stage_scrape(scrapes, stage, plan)
        except (OSError, ValueError, XML.ParseError):
            if action == "retry":
                return False
            raise
        snapshot_key = closed_snapshot_key(stage, fingerprint)
        if action == "retry":
            if read(receipt) != snapshot_key:
                return False
        else:
            durable_replace(receipt, snapshot_key)
        if read(plan_path) != plan_raw or read(proof_path) != proof_raw:
            raise ValueError("Editorial input changed while staging")
        frozen_plan = stage / "plan.json"
        frozen_plan.write_bytes(plan_raw)
        published = subprocess.run(pinned_exporter(cloud) + [
            "--plan", str(frozen_plan), "--scrapes", str(stage), "--inbox", str(inbox),
            "--library-id", config["library_id"],
        ], cwd=cloud, check=True, timeout=90, stdout=subprocess.PIPE, text=True)
        sha = published.stdout.strip()
        if (not re.fullmatch(r"[a-f0-9]{64}", sha)
                or json.loads(read(ready)) != {"schema": 1, "sha256": sha}
                or hashlib.sha256(read(inbox / "generations" / sha / "editorial.json")).hexdigest() != sha):
            raise ValueError("Cloud exporter did not close the expected generation")
    return True



if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("prepare", "close"):
        raise SystemExit("usage: master.py prepare|close")
    main(sys.argv[1])
