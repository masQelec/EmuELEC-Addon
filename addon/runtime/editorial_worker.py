"""One bounded MASTER maintenance step. Provider results remain private until reviewed."""
import base64
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time

from c13_incremental import (decode, read_file, require_master, validate_metadata, validate_batch,
                             check_media, LIMIT as IMAGE_LIMIT, INBOX, safe_dir, marker, publish)
from editorial_queue import QUEUE, LIMIT, refresh, validate_state, current_ack, reconcile_ack
from gaming_mixed import canonical
from profile_storage import CONTROL, control_lock, idle, atomic_write

RESULT_LIMIT = 12 * 1024**2
REVIEW_LIMIT = 256 * 1024**2
MAX_ATTEMPTS = 5
UNIT = "masqelec-retro-editorial-lookup.service"
CLOUD = Path("/storage/.kodi/addons/service.cloud.masqelec")


def checked_result(result):
    if (not isinstance(result, dict) or set(result) != {"candidates", "truncated"}
            or type(result["truncated"]) is not bool or not isinstance(result["candidates"], list)
            or len(result["candidates"]) > 5):
        raise ValueError("Invalid provider result")
    seen = set()
    for row in result["candidates"]:
        if (not isinstance(row, dict) or set(row) != {"provider_id", "metadata", "cover"}
                or not isinstance(row["provider_id"], str) or not row["provider_id"].isdigit()
                or len(row["provider_id"]) > 16 or row["provider_id"] in seen):
            raise ValueError("Invalid provider candidate")
        seen.add(row["provider_id"])
        validate_metadata(row["metadata"])
        if "title" not in row["metadata"]:
            raise ValueError("Provider title missing")
        image = row["cover"]
        if image is not None:
            image_descriptor(image)
    return result


def image_descriptor(image):
    if (not isinstance(image, dict) or set(image) != {"type", "data"}
            or not isinstance(image["data"], str) or len(image["data"]) > (IMAGE_LIMIT+2)//3*4):
        raise ValueError("Invalid provider cover")
    data = base64.b64decode(image["data"], validate=True)
    sha = hashlib.sha256(data).hexdigest()
    desc = {"type": image["type"], "bytes": len(data), "sha256": sha}
    if image["type"] not in ("image/png", "image/jpeg", "image/webp") or not 0 < len(data) <= IMAGE_LIMIT:
        raise ValueError("Invalid provider cover")
    check_media({sha: desc}, {sha: data})
    return desc, data


def prepare_selected(record, selection, view, *, rights_confirmed=False):
    """Build the exact partial delta from reviewed data; never authorize rights itself."""
    if rights_confirmed is not True:
        raise PermissionError("Provider redistribution rights not confirmed")
    key, revision = record["game"], record["resource_revision"]
    row = view.games.get(key)
    if record["library"] != view.library or row is None or row.get("resource_revision") != revision:
        raise ValueError("Provider result is stale")
    if type(selection) is not int or not 0 <= selection < len(record["result"]["candidates"]):
        raise ValueError("Invalid review selection")
    candidate = checked_result(record["result"])["candidates"][selection]
    # Enrich only absent fields. Title is not replaced from a search result.
    metadata = {k:v for k,v in candidate["metadata"].items()
                if k != "title" and (k not in row or row[k] == "")}
    images, media = {}, {}
    if candidate["cover"] and "cover" not in row["images"]:
        descriptor, data = image_descriptor(candidate["cover"])
        images["cover"] = descriptor
        media[descriptor["sha256"]] = data
    batch = {"schema":2, "library":view.library, "inventory_generation":view.generation,
             "games":{key:{"resource_revision":revision,"metadata":metadata,"images":images}}}
    validate_batch(batch)
    return batch, media


def provider_process(root, job, credential):
    """Start under the session lock, then wait outside it.

    A private output file avoids a pipe blocking systemd's start acknowledgement.
    The fixed unit name is protected by a separate worker lock.
    """
    from path_trust import TrustedTree
    from supervisor import Systemd
    executable = root / "runtime/scraper_service.py"
    tree = TrustedTree(root, ("runtime/scraper_service.py",))
    def call(*args, **kwargs):
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=10, **kwargs)
    with tree.open() as (_, expected), tempfile.TemporaryDirectory(dir=CONTROL) as temporary:
        files = []
        for name, raw in (("catalog.json", canonical(job)), ("provider.json", credential)):
            path = Path(temporary) / name
            atomic_write(path, raw)
            files.append(f"--property=LoadCredential={name}:{path}")
        output = Path(temporary) / "result.json"
        atomic_write(output, b"")
        command = ["/usr/bin/systemd-run", "--quiet", "--collect", f"--unit={UNIT}",
                   "--property=Type=exec", "--property=DynamicUser=yes",
                   "--property=RuntimeMaxSec=40s", "--property=TimeoutStopSec=3s",
                   "--property=RemainAfterExit=yes",
                   "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
                   "--property=PrivateTmp=yes", "--property=PrivateDevices=yes",
                   "--property=NoNewPrivileges=yes", "--property=CapabilityBoundingSet=",
                   "--property=RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
                   "--property=InaccessiblePaths=-/storage -/flash -/run/systemd/private -/run/dbus",
                   "--property=LimitFSIZE=12582912",
                   f"--property=StandardOutput=file:{output}", "--property=StandardError=null",
                   f"--property=LoadCredential=scraper.py:{executable}", *files,
                   "/usr/bin/python3", "-IB", f"/run/credentials/{UNIT}/scraper.py",
                   "editorial-lookup"]
        system = Systemd(root)
        started = False
        try:
            with control_lock(CONTROL, "launch.lock"), control_lock(CONTROL):
                idle(call)
                if system.unit_status(UNIT)[0] not in ("inactive", "failed"):
                    raise RuntimeError("Prior editorial job still active")
                system.verify_empty_cgroup("/system.slice/" + UNIT)
                started = True
                try:
                    subprocess.run(command, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=10, check=True)
                except BaseException:
                    call("systemctl", "stop", UNIT, check=False)
                    raise
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                status = call("systemctl", "show", UNIT, "-p", "ActiveState",
                              "-p", "SubState", "-p", "Result", check=False)
                fields = dict(line.split("=", 1) for line in status.stdout.splitlines()
                              if "=" in line)
                if fields.get("ActiveState") == "active" and fields.get("SubState") == "exited":
                    if fields.get("Result") != "success":
                        raise RuntimeError("Editorial provider failed")
                    tree.verify(expected)
                    return checked_result(decode(read_file(output, RESULT_LIMIT)))
                if fields.get("ActiveState") == "failed":
                    raise RuntimeError("Editorial provider failed")
                if fields.get("ActiveState") not in ("active", "activating"):
                    raise EditorialCancelled("Editorial provider interrupted")
                time.sleep(0.25)
            raise TimeoutError("Editorial provider timeout")
        finally:
            if started:
                call("systemctl", "stop", UNIT, check=False)
                if system.unit_status(UNIT)[0] not in ("inactive", "failed"):
                    raise RuntimeError("Editorial unit did not stop")
                system.verify_empty_cgroup("/system.slice/" + UNIT)



class EditorialCancelled(RuntimeError):
    pass


def step(directory, view, lookup, now=None):
    now = int(time.time()) if now is None else now
    path = directory/(view.library+".json")
    prior = validate_state(decode(read_file(path,LIMIT)))
    state, _ = refresh(view,prior)
    review = directory/"review"
    safe_dir(review,directory,create=True)
    if review.is_symlink() or stat.S_IMODE(review.stat().st_mode)!=0o700 or review.stat().st_uid!=os.geteuid():
        raise PermissionError("Unsafe editorial review directory")
    # Keep one result per exact library/game/revision; no automatic deletion.
    size = sum(p.stat().st_size for p in review.glob("*.json") if not p.is_symlink())
    def save():
        raw = canonical(state)
        if len(raw)>LIMIT:
            raise ValueError("Editorial queue exceeds local limit")
        atomic_write(path,raw)
    for key, job in sorted(state["jobs"].items()):
        if job["status"]!="PENDING" or job.get("retry_after",0)>now:
            continue
        file=review/(view.library+"-"+key+"-"+job["resource_revision"]+".json")
        if os.path.lexists(file):
            record=decode(read_file(file,RESULT_LIMIT))
            if (record.get("library"),record.get("game"),record.get("resource_revision"))!=(view.library,key,job["resource_revision"]):
                raise ValueError("Invalid review identity")
            result=checked_result(record["result"])
        else:
            if size+RESULT_LIMIT>REVIEW_LIMIT:
                raise ValueError("Review storage limit reached")
            try:
                result=checked_result(lookup({"system":view.games[key]["platform"],"title":view.games[key]["title"]}))
            except EditorialCancelled:
                return {"status":"CANCELLED"}
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
                attempts=job.get("attempts",0)+1
                job.update(attempts=attempts,retry_after=now+min(86400,3600*2**(attempts-1)),
                           status="REVIEW" if attempts>=MAX_ATTEMPTS else "PENDING")
                save()
                return {"status":"RETRY" if attempts<MAX_ATTEMPTS else "REVIEW","title":view.games[key]["title"],"candidates":[]}
            record={"library":view.library,"game":key,"resource_revision":job["resource_revision"],"result":result}
            if (not result["truncated"] and len(result["candidates"]) == 1
                    and result["candidates"][0]["metadata"]["title"].casefold() == view.games[key]["title"].casefold()):
                record["selected"] = 0
            raw=canonical(record)
            if len(raw)>RESULT_LIMIT:
                raise ValueError("Oversized review result")
            atomic_write(file,raw)
        job.update(status="REVIEW" if result["candidates"] else "NO_MATCH",attempts=0,retry_after=0)
        save()
        return {"status":job["status"],"title":view.games[key]["title"],
                "candidates":[row["metadata"]["title"] for row in result["candidates"]]}
    save()
    return {"status":"EMPTY","title":"","candidates":[]}


RIGHTS = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/gaming-navigation-v1/editorial-v2.json")


def rights_authorized():
    from path_trust import TrustedTree
    try:
        with TrustedTree(RIGHTS.parent, (RIGHTS.name,)).open() as (fd, expected):
            info = os.fstat(fd)
            if info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o700:
                return False
            file = RIGHTS.lstat()
            if file.st_uid != 0 or stat.S_IMODE(file.st_mode) != 0o600 or file.st_nlink != 1:
                return False
            result = decode(read_file(RIGHTS, 4096))
            TrustedTree(RIGHTS.parent, (RIGHTS.name,)).verify(expected)
            return (isinstance(result, dict) and set(result) == {"schema", "redistribution_authorized"}
                    and type(result["schema"]) is int and result["schema"] == 2
                    and result["redistribution_authorized"] is True)
    except (OSError, ValueError, RuntimeError):
        return False


def selected_batch(directory, view, state, *, authorized=False):
    if not authorized:
        return None
    batch = {"schema":2, "library":view.library, "inventory_generation":view.generation, "games":{}}
    media = {}
    limit = 8 * 1024**2  # bounded batch; never stage an entire library
    for key, job in sorted(state["jobs"].items()):
        if job["status"] != "REVIEW":
            continue
        file = directory / "review" / (view.library+"-"+key+"-"+job["resource_revision"]+".json")
        try:
            record = decode(read_file(file, RESULT_LIMIT))
        except FileNotFoundError:
            continue
        if (record.get("game"), record.get("library"), record.get("resource_revision")) != (key, view.library, job["resource_revision"]):
            raise ValueError("Editorial result identity mismatch")
        if record.get("selected") is None:
            continue
        delta, images = prepare_selected(record, record["selected"], view, rights_confirmed=True)
        row = delta["games"][key]
        if not row["metadata"] and not row["images"]:
            continue
        merged = {**media, **images}
        if sum(map(len, merged.values())) > limit:
            break
        batch["games"][key] = row
        media = merged
        if len(batch["games"]) >= 8:
            break
    if batch["games"]:
        validate_batch(batch)
        return batch, media
    return None


def deliver_selected(directory, view, state, inbox, receipt, *, authorized=False):
    # A pending delivery is never replaced before its exact terminal ACK.
    if not authorized or (marker(inbox / "ready-v2.json") is not None and receipt is None):
        return None
    result = selected_batch(directory, view, state, authorized=authorized)
    if result is None:
        return None
    raw, _ = validate_batch(result[0])
    if receipt is not None and hashlib.sha256(raw).hexdigest() == receipt[1]["sha256"]:
        return None
    return publish(inbox, *result)



def retire_acknowledged(directory, state, receipt):
    if receipt is None:
        return
    batch, ack = receipt
    for key, status in ack["games"].items():
        revision = batch["games"][key]["resource_revision"]
        job = state["jobs"].get(key)
        if not job or job["resource_revision"] != revision:
            continue
        file = directory/"review"/(batch["library"]+"-"+key+"-"+revision+".json")
        try:
            record = decode(read_file(file, RESULT_LIMIT))
        except FileNotFoundError:
            continue
        if (record.get("library"), record.get("game"), record.get("resource_revision")) != (batch["library"],key,revision):
            raise ValueError("Invalid review identity")
        if status in {"STALE","INVALID"}:
            if record.get("rejected_ack") != ack["sha256"]:
                record.pop("selected", None)
                record["rejected_ack"] = ack["sha256"]
                atomic_write(file, canonical(record))
        elif job["status"] == "COMPLETE" and type(record.get("selected")) is int:
            # Remove only data whose selected metadata/cover matches the ACKed delta.
            candidate = checked_result(record["result"])["candidates"][record["selected"]]
            delta = batch["games"][key]
            if any(candidate["metadata"].get(k) != v for k,v in delta["metadata"].items()):
                continue
            if delta["images"]:
                if not candidate["cover"] or delta["images"] != {"cover":image_descriptor(candidate["cover"])[0]}:
                    continue
            file.unlink()
            from profile_storage import fsync_directory
            fsync_directory(file.parent)

def _run_master(root):
    """Snapshot under the session lock; perform network work outside it.

    A second invocation cannot start a provider while its unit is active.
    Commit only against the same inventory and exact pending job.
    """
    from cloud_navigation import Navigation
    from gaming_v1 import installed_command
    from path_trust import TrustedTree
    from scraper_credentials import load, prepare_directory
    from editorial_queue import update_file
    from supervisor import Systemd

    def call(*args, **kwargs):
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=10, **kwargs)

    def snapshot():
        from gaming_v1 import Gaming
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        response = Gaming(installed_command(CLOUD), boot).call("capabilities")
        if (response["mode"], response["result"]) != ("NORMAL", "OK"):
            raise EditorialCancelled("Cloud maintenance unavailable")
        command = installed_command(CLOUD, navigation=True)
        require_master(command)
        return Navigation(command, decode(command("view")))

    view = snapshot()
    with control_lock(CONTROL, "launch.lock"), control_lock(CONTROL):
        idle(call)
        system = Systemd(root)
        if system.unit_status(UNIT)[0] not in ("inactive", "failed"):
            return {"status": "BUSY"}
        system.verify_empty_cgroup("/system.slice/" + UNIT)
        credential = load()
        prepare_directory()
        QUEUE.mkdir(mode=0o700, exist_ok=True)
        with TrustedTree(QUEUE, ()).open() as (fd, _):
            if stat.S_IMODE(os.fstat(fd).st_mode) != 0o700:
                raise PermissionError("Editorial queue is not private")
            receipt = None
            if os.path.lexists(INBOX):
                with TrustedTree(INBOX, ()).open():
                    receipt = current_ack(INBOX, view.library)
            update_file(QUEUE, view, receipt)
            state = validate_state(decode(read_file(QUEUE / (view.library + ".json"), LIMIT)))
            retire_acknowledged(QUEUE, state, receipt)
            now = int(time.time())
            if os.path.lexists(INBOX) and rights_authorized():
                with TrustedTree(INBOX, ()).open():
                    delivered = deliver_selected(QUEUE, view, state, INBOX, receipt, authorized=True)
                if delivered:
                    return {"status": "DELIVERED", "sha256": delivered}
            pending = next(((key, job) for key, job in sorted(state["jobs"].items())
                            if job["status"] == "PENDING" and job.get("retry_after", 0) <= now), None)
            if pending is None:
                return {"status": "EMPTY"}
            key, job = pending
            query = {"system": view.games[key]["platform"], "title": view.games[key]["title"]}
    # The worker lock serializes lookups. The supervisor cancels the unit before Kodi handoff.
    try:
        result = provider_process(root, query, credential)
        failure = None
    except (EditorialCancelled, BlockingIOError):
        return {"status": "CANCELLED"}
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        result, failure = None, error
    fresh = snapshot()
    with control_lock(CONTROL, "launch.lock"), control_lock(CONTROL):
        idle(call)
        if (fresh.library, fresh.generation) != (view.library, view.generation):
            return {"status": "STALE"}
        with TrustedTree(QUEUE, ()).open():
            current = validate_state(decode(read_file(QUEUE / (view.library + ".json"), LIMIT)))
            if current != state:
                return {"status": "STALE"}
            def lookup(request):
                if request != query:
                    raise RuntimeError("Editorial job changed")
                if failure is not None:
                    raise failure
                return result
            return step(QUEUE, fresh, lookup, now=now)


def run_master(root):
    CONTROL.mkdir(mode=0o700, exist_ok=True)
    with control_lock(CONTROL, "editorial.lock"):
        return _run_master(root)


def review_rows(directory, view):
    """Only show current exact-revision candidates, at most 20 jobs per dialog."""
    state,_=refresh(view,validate_state(decode(read_file(directory/(view.library+".json"),LIMIT))))
    review=directory/"review"
    if not review.exists():
        return []
    safe_dir(review,directory)
    result=[]
    for key,job in sorted(state["jobs"].items()):
        if job["status"]!="REVIEW":
            continue
        path=review/(view.library+"-"+key+"-"+job["resource_revision"]+".json")
        try:
            record=decode(read_file(path,RESULT_LIMIT))
        except FileNotFoundError:
            continue
        if (record.get("library"),record.get("game"),record.get("resource_revision"))!=(view.library,key,job["resource_revision"]):
            raise ValueError("Invalid review identity")
        candidates=checked_result(record["result"])["candidates"]
        if candidates:
            result.append({"game":key,"revision":job["resource_revision"],"title":view.games[key]["title"],
                           "candidates":[candidate["metadata"]["title"] for candidate in candidates],
                           "selected":record.get("selected")})
        if len(result)>=20:
            break
    return result


def select_review(directory,view,key,revision,index):
    from c13_incremental import game_id,hex_digest
    if not game_id(key) or not hex_digest(revision) or view.games.get(key,{}).get("resource_revision")!=revision:
        raise ValueError("Editorial result changed")
    path=directory/"review"/(view.library+"-"+key+"-"+revision+".json")
    safe_dir(path.parent,directory)
    record=decode(read_file(path,RESULT_LIMIT))
    if (record.get("library"),record.get("game"),record.get("resource_revision"))!=(view.library,key,revision):
        raise ValueError("Invalid review identity")
    candidates=checked_result(record["result"])["candidates"]
    if type(index) is not int or not 0<=index<len(candidates):
        raise ValueError("Invalid review selection")
    record["selected"]=index
    # Operator's identification is not a license grant, and is not an ACK.
    atomic_write(path,canonical(record))
    return candidates[index]["metadata"]["title"]


def _master_review(selection=None):
    from cloud_navigation import Navigation
    from gaming_v1 import installed_command
    from path_trust import TrustedTree
    def call(*args,**kwargs):
        return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=10,**kwargs)
    with control_lock(CONTROL):
        idle(call)
        command=installed_command(CLOUD,navigation=True)
        require_master(command)
        view=Navigation(command,decode(command("view")))
        with TrustedTree(QUEUE,()).open():
            if selection is None:
                return review_rows(QUEUE,view)
            if os.path.lexists(INBOX):
                with TrustedTree(INBOX, ()).open():
                    pending = marker(INBOX / "ready-v2.json")
                    if pending is not None and current_ack(INBOX, view.library) is None:
                        raise RuntimeError("Wait for the pending editorial ACK")
            return select_review(QUEUE,view,*selection)


def master_review(selection=None):
    CONTROL.mkdir(mode=0o700, exist_ok=True)
    with control_lock(CONTROL, "editorial.lock"):
        return _master_review(selection)


if __name__ == "__main__":
    try:
        # Only the installed package on an authorized MASTER may invoke the provider.
        root = Path(__file__).resolve().parents[1]
        if root != Path("/storage/.kodi/addons/script.emuelec.masqelec"):
            raise PermissionError("Installed EmuELEC required")
        from path_trust import TrustedTree
        with TrustedTree(root, ("runtime/editorial_worker.py", "runtime/editorial_queue.py",
                                "runtime/scraper_service.py")).open():
            run_master(root)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit(2)
