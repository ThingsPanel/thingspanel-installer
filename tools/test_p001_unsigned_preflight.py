"""Review-only tests. Real baseline signatures; no generated keys/signatures."""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest

import preflight_p001_unsigned as preflight


class P001Preflight(unittest.TestCase):
    def setUp(self):
        self.lock = preflight.read_lock()
        self.template = {
            "id": "http-poll", "version": "1.0.1", "kind": "service",
            "description": "HTTP active GET polling (read-only)",
            "image_id": "sha256:" + "0"*64, "image_platform": "linux/arm64",
            "entrypoint": "/app", "args": [],
            "env": copy.deepcopy(preflight.P001_ENV),
            "env_user": copy.deepcopy(preflight.P001_ENV_USER),
            "health": {"port": 9001, "path": "/health"},
            "platform": {"binding": "none", "service_identifier": "http-poll", "http_port": 9001,
                         "service_plugin": {"name": "http-poll", "description": "HTTP active GET polling (read-only)",
                                            "service_type": 2, "config": {"sub_topic_prefix": "plugin/http-poll/",
                                                                         "http_address": "{alias}:{http_port}"}}},
            "identity": {"token_env": "TP_PLUGIN_RUNTIME_TOKEN"},
        }

    def test_strict_shape_and_cidr(self):
        e = preflight.validate_template(json.dumps(self.template))
        self.assertEqual(e["env"], preflight.P001_ENV + ["SERVICE_SYNC_INTERVAL=10s"])
        self.assertEqual(e["env_user"], preflight.P001_ENV_USER)
        self.assertEqual(e["platform"]["network_alias"], "http-poll")
        pattern = re.compile(preflight.CIDR_PATTERN)
        for denied in ("", "0.0.0.0/0", "::/0", "0.0.0.0/00", "not-cidr", "192.0.2.1/32,0.0.0.0/0"):
            self.assertIsNone(pattern.fullmatch(denied))
        for valid in ("192.0.2.1/32", "2001:db8::1/128", "192.0.2.1/32, 2001:db8::1/128"):
            self.assertIsNotNone(pattern.fullmatch(valid))

    def test_reject_unsafe_or_unreviewed_template(self):
        mutations = [
            lambda d: d.update(id="other"), lambda d: d.update(version="1.0.0"),
            lambda d: d.update(entrypoint="/bin/sh"), lambda d: d.update(args=["-c"]),
            lambda d: d.update(mounts=["/"]), lambda d: d.update(image_id="sha256:"+"1"*64),
            lambda d: d["env"].append("HTTP_POLL_ALLOWED_CIDRS=0.0.0.0/0"),
            lambda d: d["env_user"]["HTTP_POLL_ALLOWED_CIDRS"].update(default="192.0.2.1/32"),
            lambda d: d["env_user"]["HTTP_POLL_ALLOWED_CIDRS"].update(required=False),
            lambda d: d["env_user"]["HTTP_POLL_ALLOWED_CIDRS"].update(required=1),
            lambda d: d["env_user"]["HTTP_POLL_ALLOWED_CIDRS"].update(secret=0),
            lambda d: d["env_user"]["HTTP_POLL_ALLOWED_CIDRS"].update(pattern=".*"),
            lambda d: d["env_user"].update(EXTRA={"required": True}),
            lambda d: d["platform"].update(network_alias="other"),
            lambda d: d["platform"]["service_plugin"]["config"].update(http_address="host:1234"),
        ]
        for i, mutate in enumerate(mutations):
            with self.subTest(index=i):
                d = copy.deepcopy(self.template)
                mutate(d)
                with self.assertRaises(ValueError):
                    preflight.validate_template(json.dumps(d))

    def test_actual_four_existing_signed_baselines_and_mutation_refusal(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            trust = temp / "public.pem"
            trust.write_bytes(preflight.official_public_trust(preflight.ROOT, self.lock))
            for rel, pin in self.lock["baselines"].items():
                with self.subTest(baseline=rel):
                    d = preflight.verify_baseline(preflight.ROOT, rel, pin, trust, self.lock)
                    self.assertEqual(len(d["plugins"]), 69)
                    prev = copy.deepcopy(d)
                    e = preflight.validate_template(json.dumps(self.template))
                    meta = self.lock["images"][pin["arch"]]
                    e.update(image_id=meta["manifest_id"] if pin["store"] == "containerd" else meta["image_id"],
                             image_platform="linux/"+pin["arch"], image_archive_sha256=meta["image_archive_sha256"],
                             image_archive_size=meta["image_archive_size"], source_commit=self.lock["source_commit"],
                             installer_commit=self.lock["installer_commit"])
                    r = preflight.preview_append(d, e, pin)
                    self.assertEqual(d, prev)
                    self.assertEqual(r["unchanged_existing_count"], 69)
                    self.assertEqual(r["proposed_total_count"], 70)
                    for forbidden in ("schema", "plugins", "published_at", "expires_at", "signature"):
                        self.assertNotIn(forbidden, r)
                    wrong = copy.deepcopy(d)
                    wrong["plugins"][0]["id"] = "http-poll"
                    with self.assertRaises(ValueError):
                        preflight.preview_append(wrong, e, pin)
                    copy_path = temp / rel
                    copy_path.parent.mkdir(parents=True, exist_ok=True)
                    signed_path = preflight.ROOT / rel
                    shutil.copyfile(signed_path, copy_path)
                    copy_sig = Path(str(copy_path)+".sig")
                    shutil.copyfile(Path(str(signed_path)+".sig"), copy_sig)
                    copy_path.write_bytes(copy_path.read_bytes()+b" ")
                    with self.assertRaises(ValueError):
                        preflight.verify_baseline(temp, rel, pin, trust, self.lock)
                    shutil.copyfile(signed_path, copy_path)
                    copy_sig.write_bytes(copy_sig.read_bytes()+b" ")
                    with self.assertRaises(ValueError):
                        preflight.verify_baseline(temp, rel, pin, trust, self.lock)

    def test_reject_wrong_source_and_wrong_archive(self):
        with self.assertRaises(ValueError):
            preflight.read_exact_template(preflight.ROOT, self.lock)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"unrelated.txt"
            path.write_bytes(b"not an archive")
            with self.assertRaises(ValueError):
                preflight.verify_archive(path, "amd64", self.lock)

    def test_actual_exact_candidate_archives_when_supplied(self):
        source = os.environ.get("TP001_PREFLIGHT_SOURCE")
        images = os.environ.get("TP001_PREFLIGHT_IMAGES")
        if not source or not images:
            self.skipTest("set both paths to the independently verified exact candidate source and archives")
        report = preflight.preflight(source, images)
        self.assertEqual(report["source_commit"], self.lock["source_commit"])
        self.assertTrue(report["no_release_no_signature"])
        self.assertEqual(report["verified_archive_metadata"], self.lock["images"])
        self.assertEqual(len(report["previews"]), 4)
        self.assertEqual({(x["baseline_platform"], x["baseline_image_store"]) for x in report["previews"]},
                         {(f"linux/{a}", s) for a in preflight.ARCHES for s in preflight.STORES})
        for forbidden in ("schema", "plugins", "published_at", "expires_at", "signature"):
            self.assertNotIn(forbidden, report)
        for arch in preflight.ARCHES:
            other = "amd64" if arch == "arm64" else "arm64"
            with self.assertRaises(ValueError):
                preflight.verify_archive(Path(images)/f"http-poll-image-linux-{other}.tar", arch, self.lock)
        # Tamper a temporary copy of real archive. Never write original.
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)/"tampered.tar"
            shutil.copyfile(Path(images)/"http-poll-image-linux-amd64.tar", dest)
            with dest.open("r+b") as f:
                f.seek(1024)
                old = f.read(1)
                f.seek(1024)
                f.write(bytes([old[0] ^ 1]))
            with self.assertRaises(ValueError):
                preflight.verify_archive(dest, "amd64", self.lock)


if __name__ == "__main__":
    unittest.main()
