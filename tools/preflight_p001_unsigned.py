#!/usr/bin/env python3
"""Read-only, P001-specific unsigned installer packager review report.

Consume the exact reviewed candidate Git checkout and both exact archives.
Verify the four existing signed connector baselines with their pinned public
trust root. Print a structural review report, never a catalog or signature.
This is NOT a release builder and has no publishing/network/signing interface.
"""
import argparse
import ast
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

import plugin_catalog
from build_connector_catalog import image_metadata, require

ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "packaging/p001-unsigned-preflight-lock.json"
ARCHES = ("amd64", "arm64")
STORES = ("classic", "containerd")
SOURCE_TEMPLATE = "plugin-catalog-entry.example.json"
P001_ENV = [
    "CONNECTOR_SERVICE_IDENTIFIER=http-poll",
    "CONNECTOR_INSTANCE_ID=http-poll-1",
    "THINGSPANEL_BACKEND_URL=http://backend:9999",
    "TP_MQTT_BROKER=tcp://mosquitto:1883",
]
CIDR_PATTERN = r"[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])(?: *, *[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))*"
P001_ENV_USER = {"HTTP_POLL_ALLOWED_CIDRS": {
    "required": True, "secret": False,
    "description": "Operator-approved exact device/API destination CIDRs, comma separated; /0 forbidden. No shared management or cloud metadata networks. Required explicit value.",
    "pattern": CIDR_PATTERN,
}}
ENTRY_KEYS = {"id", "version", "kind", "description", "image_id", "image_platform",
              "entrypoint", "args", "env", "env_user", "health", "platform", "identity"}


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def file_name(arch, store):
    suffix = "-containerd" if store == "containerd" else ""
    return f"plugins/connectors/catalog-linux-{arch}{suffix}.json"


def read_lock():
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    require(lock["id"] == "http-poll" and lock["version"] == "1.0.1", "only reviewed P001 1.0.1")
    require(lock["baseline_count"] == 69 and lock["baseline_version"] == "1.5.1" and
            lock["baseline_release_tag"] == "plugin-connectors-v1.0.3", "only reviewed 69-entry signed baseline")
    require(set(lock["images"]) == set(ARCHES), "review requires both architectures")
    require(set(lock["baselines"]) == {file_name(a, s) for a in ARCHES for s in STORES},
            "review requires all four signed baselines")
    for key in ("source_commit", "installer_commit", "installer_main_commit"):
        require(re.fullmatch("[a-f0-9]{40}", lock[key]), "invalid pinned " + key)
    require(re.fullmatch(r"ghcr.io/thingspanel/thingspanel-connector-http-poll@sha256:[0-9a-f]{64}",
                         lock["public_image"]), "expected immutable approved P001 public digest")
    for arch, meta in lock["images"].items():
        require(set(meta) == {"image_id", "manifest_id", "image_archive_size", "image_archive_sha256"},
                "unexpected archive metadata")
        require(all(re.fullmatch("sha256:[a-f0-9]{64}", meta[x]) for x in ("image_id", "manifest_id")),
                "invalid config/manifest digest")
        require(isinstance(meta["image_archive_size"], int) and 0 < meta["image_archive_size"] <= 512 << 20
                and re.fullmatch("[a-f0-9]{64}", meta["image_archive_sha256"]), "invalid archive pins")
    return lock


def read_exact_template(source, lock):
    """Git object and worktree template must both equal the pre-reviewed bytes."""
    source = Path(source).resolve(strict=True)
    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args], timeout=30)
    require(git("rev-parse", "--verify", "HEAD^{commit}").decode().strip() == lock["source_commit"],
            "source checkout is not exact reviewed P001 commit")
    raw = git("show", lock["source_commit"] + ":" + SOURCE_TEMPLATE)
    path = source / SOURCE_TEMPLATE
    require(path.is_file() and not path.is_symlink() and path.read_bytes() == raw,
            "source template worktree does not match committed object")
    require(sha_bytes(raw) == lock["template_sha256"], "source template hash mismatch")
    return raw


def validate_template(raw):
    """Narrow reviewed P001 schema and runtime; not generalized to other plugins."""
    d = json.loads(raw)
    require(set(d) == ENTRY_KEYS, "unexpected P001 entry keys")
    require(d["id"] == "http-poll" and d["version"] == "1.0.1" and d["kind"] == "service" and
            d["entrypoint"] == "/app" and d["args"] == [], "wrong P001 identity or runtime")
    require(d["image_id"] == "sha256:" + "0" * 64 and d["image_platform"] == "linux/arm64",
            "unexpected source image placeholder")
    require(d["env"] == P001_ENV and d["env_user"] == P001_ENV_USER and
            d["env_user"]["HTTP_POLL_ALLOWED_CIDRS"]["required"] is True and
            d["env_user"]["HTTP_POLL_ALLOWED_CIDRS"]["secret"] is False,
            "CIDR must be explicit required operator input; fixed/default CIDR forbidden")
    require(d["identity"] == {"token_env": "TP_PLUGIN_RUNTIME_TOKEN"} and
            d["health"] == {"port": 9001, "path": "/health"} and type(d["health"]["port"]) is int, "unexpected service identity/health")
    p = d["platform"]
    require(set(p) == {"binding", "service_identifier", "http_port", "service_plugin"} and
            p["binding"] == "none" and p["service_identifier"] == "http-poll" and
            type(p["http_port"]) is int and p["http_port"] == 9001,
            "unexpected platform registration")
    s = p["service_plugin"]
    require(set(s) == {"name", "service_type", "description", "config"} and
            s["name"] == "http-poll" and type(s["service_type"]) is int and s["service_type"] == 2 and
            d["description"] == s["description"] == "HTTP active GET polling (read-only)" and
            s["config"] == {"sub_topic_prefix": "plugin/http-poll/", "http_address": "{alias}:{http_port}"},
            "unexpected service configuration")
    d["env"].append("SERVICE_SYNC_INTERVAL=10s")
    p["network_alias"] = "http-poll"
    s["name"] = "HTTP 主动采集（只读） [http-poll]"
    d.update(delivery="on-demand", display_name=s["name"])
    plugin_catalog.check_entry(d)
    return d


def official_public_trust(root, lock):
    """Extract the public key literal from the native installer; no alternate key."""
    tree = ast.parse((root / "config/native/update.py").read_text(encoding="utf-8"))
    declarations = [n.value for n in tree.body if isinstance(n, ast.Assign) and
                    any(isinstance(t, ast.Name) and t.id == "PLUGIN_TRUST_PEM" for t in n.targets)]
    require(len(declarations) == 1, "unexpected official public trust declaration")
    key = ast.literal_eval(declarations[0])
    require(isinstance(key, bytes) and key.startswith(b"-----BEGIN PUBLIC KEY-----") and
            sha_bytes(key) == lock["official_public_trust_sha256"], "official public trust root changed")
    return key


def verify_archive(path, arch, lock):
    require(arch in ARCHES, "unreviewed architecture")
    expected = lock["images"][arch]
    require(path.is_file() and path.stat().st_size == expected["image_archive_size"] and
            sha_file(path) == expected["image_archive_sha256"], "pinned archive bytes differ")
    # This is the original stock validator, unmodified. It enforces exact
    # digest/OCI-vs-Docker, architecture, unprivileged UID/GID, entrypoint
    # and safe image defaults. No Docker calls or execution of image code.
    meta = image_metadata(path, arch, "http-poll")
    require(meta == expected, "stock archive metadata differs from reviewed lock")
    return meta


def verify_baseline(root, rel, pin, trust_root, lock):
    path = root / rel
    sig = Path(str(path) + ".sig")
    require(sha_file(path) == pin["catalog_sha256"] and sha_file(sig) == pin["signature_sha256"],
            "signed baseline bytes or signature differ; stop and refresh review")
    d = plugin_catalog.load_verified(path, trust_root)
    require(d["version"] == lock["baseline_version"] and d["release_tag"] == lock["baseline_release_tag"] and
            d["target_platform"] == "linux/" + pin["arch"] and
            d.get("image_store", "classic") == pin["store"] and d["agent_sha256"] == pin["agent_sha256"],
            "signed baseline identity or Agent pin differs")
    require(len(d["plugins"]) == lock["baseline_count"], "unexpected signed baseline count")
    ids = {p["id"] for p in d["plugins"]}
    require(len(ids) == lock["baseline_count"] and "http-poll" not in ids, "duplicate baseline or P001 already exists")
    for p in d["plugins"]:
        pl = p["platform"]
        require(pl.get("service_identifier") != "http-poll" and pl.get("network_alias") != "http-poll",
                "P001 service identifier or network alias already exists")
    return d


def preview_append(baseline, entry, pin):
    """Check all old entries in memory, never emit an installable catalog."""
    require(entry.get("id") == "http-poll" and entry.get("version") == "1.0.1" and
            entry.get("image_platform") == baseline["target_platform"], "wrong proposed P001")
    old = copy.deepcopy(baseline["plugins"])
    require(len(old) == 69 and len({p["id"] for p in old}) == 69 and
            all(p["id"] != "http-poll" for p in old), "cannot overwrite or duplicate P001")
    combined = copy.deepcopy(baseline)
    combined["plugins"].append(copy.deepcopy(entry))
    require(combined["plugins"][:-1] == old and len(combined["plugins"]) == 70,
            "existing signed plugin entries must remain byte-semantically unchanged")
    require(all(combined[k] == baseline[k] for k in baseline if k != "plugins"),
            "existing catalog envelope must remain unchanged for preview")
    plugin_catalog.validate_catalog_bundle(combined)
    plugin_catalog.check_entry(entry)
    # Deliberately omit schema, plugins array, expiration, publication/version
    # envelope, signature, asset name, and any installable output.
    return {
        "status": "UNSIGNED_PREFLIGHT_REVIEW_ONLY",
        "baseline_release_tag": baseline["release_tag"],
        "baseline_catalog_sha256": pin["catalog_sha256"],
        "baseline_signature_sha256": pin["signature_sha256"],
        "baseline_platform": baseline["target_platform"],
        "baseline_image_store": pin["store"],
        "unchanged_existing_count": len(old),
        "unchanged_ordered_entries_sha256": sha_bytes(json.dumps(old, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()),
        "proposed_total_count": len(combined["plugins"]),
        "unchanged_agent_sha256": baseline["agent_sha256"],
        "proposed_addition": entry,
    }


def preflight(source, images):
    lock = read_lock()
    require(sha_file(ROOT / "tools/build_connector_catalog.py") == lock["stock_image_metadata_source_sha256"],
            "original stock packager changed; separate maintainer review required")
    raw = read_exact_template(source, lock)
    template = validate_template(raw)
    images = Path(images).resolve(strict=True)
    archives = {arch: verify_archive(images / f"http-poll-image-linux-{arch}.tar", arch, lock)
                for arch in ARCHES}
    official = official_public_trust(ROOT, lock)
    reports = []
    # The public key (not a private signing key) is the only ephemeral file.
    with tempfile.TemporaryDirectory(prefix="p001-preflight-public-trust-") as temp:
        trust = Path(temp) / "official-public.pem"
        trust.write_bytes(official)
        for arch in ARCHES:
            for store in STORES:
                rel = file_name(arch, store)
                pin = lock["baselines"][rel]
                require(pin["arch"] == arch and pin["store"] == store, "baseline path/pin mismatch")
                baseline = verify_baseline(ROOT, rel, pin, trust, lock)
                meta = archives[arch]
                entry = copy.deepcopy(template)
                entry.update(image_id=meta["manifest_id"] if store == "containerd" else meta["image_id"],
                             image_archive_size=meta["image_archive_size"],
                             image_archive_sha256=meta["image_archive_sha256"],
                             image_platform="linux/"+arch,
                             source_commit=lock["source_commit"],
                             installer_commit=lock["installer_commit"])
                reports.append(preview_append(baseline, entry, pin))
                # Recheck disk inputs after validation. Nothing in preflight
                # writes to these signed files or edits their ordering.
                require(sha_file(ROOT / rel) == pin["catalog_sha256"] and
                        sha_file(ROOT / (rel+".sig")) == pin["signature_sha256"],
                        "signed baseline changed during review")
    return {
        "status": "UNSIGNED_PREFLIGHT_REVIEW_ONLY_NOT_AN_INSTALLABLE_CATALOG",
        "reviewed_installer_main": lock["installer_main_commit"],
        "verified_stock_v1410_source": lock["installer_commit"],
        "source_commit": lock["source_commit"],
        "template_sha256": lock["template_sha256"],
        "approved_public_image": lock["public_image"],
        "verified_archive_metadata": archives,
        "official_public_trust_sha256": lock["official_public_trust_sha256"],
        "no_release_no_signature": True,
        "previews": reports,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="exact reviewed P001 Git checkout")
    parser.add_argument("--images", required=True, type=Path, help="directory containing both pinned archive files")
    args = parser.parse_args()
    print(json.dumps(preflight(args.source, args.images), indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
