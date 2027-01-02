"""Local-only retained signed release evidence; never an install or rollback source."""
from dataclasses import dataclass, asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import time

import connector_bundle as bundle
import connector_release_selection as selector
import plugin_catalog


class EvidenceMissing(bundle.PluginBundleError):
    pass


class EvidenceInvalid(bundle.PluginBundleError):
    pass


class EvidenceExpired(bundle.PluginBundleError):
    pass


@dataclass(frozen=True)
class ReleaseKey:
    release_tag: str
    plugin_id: str
    version: str
    target_platform: str
    image_store: str
    catalog_sha256: str


@dataclass(frozen=True)
class Evidence:
    key: ReleaseKey
    entry_sha256: str
    image_id: str
    image_archive_sha256: str
    image_archive_size: int
    published_at: int
    expires_at: int


@dataclass(frozen=True)
class AcceptedGeneration:
    """External accepted-generation proof projection, NOT issued/authenticated here."""
    reference: str
    evidence: Evidence
    accepted_at: int


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate JSON key')
        out[key] = value
    return out


def _validate_key(key):
    if (type(key) is not ReleaseKey or not isinstance(key.release_tag, str)
            or not selector._TAG.fullmatch(key.release_tag) or not isinstance(key.plugin_id, str)
            or not bundle.PLUGIN_ID_RE.fullmatch(key.plugin_id) or not isinstance(key.version, str)
            or not selector._VERSION.fullmatch(key.version)
            or not isinstance(key.target_platform, str) or key.target_platform not in ('linux/amd64', 'linux/arm64')
            or not isinstance(key.image_store, str) or key.image_store not in ('classic', 'containerd')
            or not bundle._valid_digest(key.catalog_sha256)):
        raise EvidenceInvalid('invalid exact release evidence key')


def _regular(path, max_bytes, private=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise EvidenceMissing('required evidence file missing') from None
    except OSError as error:
        raise EvidenceInvalid('invalid evidence file') from error
    stream = os.fdopen(fd, 'rb')
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= max_bytes
            or (private and (stat.S_IMODE(info.st_mode) != 0o600 or
                            info.st_uid != os.getuid() or info.st_nlink != 1))):
        stream.close()
        raise EvidenceInvalid('invalid evidence file size, type or permissions')
    return stream


def _copy(source, destination, limit):
    with _regular(source, limit) as inp:
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as out:
            total = 0
            while True:
                chunk = inp.read(bundle.CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise EvidenceInvalid('source exceeded evidence size bound')
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())


def _bytes(path, limit):
    with _regular(path, limit, private=True) as inp:
        data = inp.read(limit + 1)
    if len(data) > limit:
        raise EvidenceInvalid('evidence exceeded byte limit')
    return data


def _write(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _private_dir(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        raise EvidenceMissing('required evidence directory missing') from None
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise EvidenceInvalid('evidence directory is not private and real')


class RetainedEvidenceCache:
    """POSIX owner-private local cache, cooperative writers; not a trust store.

    Trust derives from external official public key+catalog pin and every
    original signature/archive recheck. No install methods, archive paths,
    network, time override or trusted-generation issuance.
    """
    def __init__(self, root, trust_root):
        self.root = Path(root)
        if not self.root.is_absolute() or self.root.resolve() != self.root:
            raise EvidenceInvalid('cache root must be absolute and without symlinks')
        _private_dir(self.root)
        self.trust_root = Path(trust_root)

    def _lock(self):
        _private_dir(self.root)
        fd = os.open(self.root / '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
                    stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise EvidenceInvalid('invalid cache lock')
            fcntl.flock(fd, fcntl.LOCK_EX)
            return os.fdopen(fd, 'rb')
        except BaseException:
            os.close(fd)
            raise

    def _paths(self, key):
        _validate_key(key)
        variant = _sha(_json([key.release_tag, key.target_platform, key.image_store]))
        slug = _sha(_json([variant, key.plugin_id, key.version]))
        return self.root / ('variant-' + variant), self.root / ('entry-' + variant + '-' + slug)

    def _check(self, directory, key):
        _private_dir(directory)
        raw = _bytes(directory / 'catalog.json', bundle.MAX_CATALOG_BYTES)
        signature = _bytes(directory / 'catalog.json.sig', bundle.MAX_SIGNATURE_BYTES)
        if _sha(raw) != key.catalog_sha256:
            raise EvidenceInvalid('retained catalog hash mismatch')
        # Same original verifier as stock active-bundle readback: signature
        # validation is separated from freshness; do not mock the clock.
        try:
            trust = selector._checked_trust_root(self.trust_root, self.root)
            verifier = plugin_catalog._verifier()
            # Stock verifier expects a file path: private temporary key snapshot.
            with tempfile.TemporaryDirectory(prefix='verify-', dir=self.root) as tmp:
                path = Path(tmp) / 'root.pem'
                _write(path, trust)
                verifier.verify_signature(raw, signature, verifier.load_trust_root(path))
            catalog = json.loads(raw, object_pairs_hook=_unique)
            if catalog['schema'] != plugin_catalog.SCHEMA:
                raise ValueError('schema')
            for entry in catalog['plugins']:
                plugin_catalog.check_entry(entry)
            plugin_catalog.validate_catalog_bundle(catalog)
            entries = bundle._validate_catalog(catalog, key.target_platform)
            if (catalog['release_tag'] != key.release_tag
                    or catalog.get('image_store', 'classic') != key.image_store
                    or type(catalog['published_at']) is not int
                    or type(catalog['expires_at']) is not int
                    or not 0 < catalog['published_at'] < catalog['expires_at']):
                raise ValueError('envelope')
            names = [bundle._release_image_name(e['id'], key.target_platform.split('/')[1])
                     for e in entries]
            if len(names) != len(set(names)):
                raise ValueError('asset name collision')
            matches = [e for e in entries if e['id'] == key.plugin_id
                       and e['version'] == key.version and e.get('delivery') == 'on-demand']
            if len(matches) != 1:
                raise ValueError('exact entry unavailable')
            entry = matches[0]
        except Exception as error:
            raise EvidenceInvalid('invalid signed retained catalog or selected entry') from error
        size = entry['image_archive_size']
        digest = hashlib.sha256()
        total = 0
        with _regular(directory / 'image.tar', size, private=True) as inp:
            for block in iter(lambda: inp.read(bundle.CHUNK_SIZE), b''):
                total += len(block)
                if total > size:
                    raise EvidenceInvalid('retained archive size mismatch')
                digest.update(block)
        if total != size or digest.hexdigest() != entry['image_archive_sha256']:
            raise EvidenceInvalid('retained archive size or digest mismatch')
        return Evidence(key, _sha(_json(entry)), entry['image_id'],
                        entry['image_archive_sha256'], size,
                        catalog['published_at'], catalog['expires_at'])

    @staticmethod
    def _fresh(evidence):
        now = int(time.time())
        if now < evidence.published_at:
            raise EvidenceInvalid('signed catalog not yet valid')
        if now >= evidence.expires_at:
            raise EvidenceExpired('retained catalog expired; no new selection')
        return evidence

    def _pin(self, variant, key, *, create=False):
        raw = key.catalog_sha256.encode('ascii')
        try:
            existing = _bytes(variant, 64)
        except EvidenceMissing:
            if not create or any(self.root.glob('entry-' + variant.name.removeprefix('variant-') + '-*')):
                raise
            # Atomic file publication; no replacement, even on crash/race.
            with tempfile.TemporaryDirectory(prefix='pin-', dir=self.root) as tmp:
                path = Path(tmp) / 'value'
                _write(path, raw)
                os.link(path, variant, follow_symlinks=False)
                path.unlink()
                _fsync_dir(self.root)
            return
        if existing != raw:
            raise EvidenceInvalid('release variant catalog pin collision')

    def retain(self, key, verified):
        """Copy and independently reverify existing review; fresh only."""
        variant, record = self._paths(key)
        if type(verified) is not selector.VerifiedConnectorRelease or (
                verified.release_tag, verified.plugin_id, verified.version,
                verified.target_platform, verified.image_store, verified.catalog_sha256) != (
                key.release_tag, key.plugin_id, key.version, key.target_platform,
                key.image_store, key.catalog_sha256):
            raise EvidenceInvalid('review identity mismatch')
        arch = key.target_platform.split('/')[1]
        name = f'catalog-linux-{arch}' + ('-containerd' if key.image_store == 'containerd' else '') + '.json'
        expected_paths = (verified.review_dir / name, verified.review_dir / (name + '.sig'),
                          verified.review_dir / bundle._release_image_name(key.plugin_id, arch))
        _private_dir(verified.review_dir)
        if (verified.catalog_path, verified.signature_path, verified.archive_path) != expected_paths:
            raise EvidenceInvalid('review paths differ from exact official assets')
        if type(verified.image_archive_size) is not int or not 0 < verified.image_archive_size <= 512 << 20:
            raise EvidenceInvalid('invalid review archive size')
        with self._lock():
            stage = Path(tempfile.mkdtemp(prefix='entry-staging-', dir=self.root))
            try:
                _copy(verified.catalog_path, stage / 'catalog.json', bundle.MAX_CATALOG_BYTES)
                _copy(verified.signature_path, stage / 'catalog.json.sig', bundle.MAX_SIGNATURE_BYTES)
                _copy(verified.archive_path, stage / 'image.tar', verified.image_archive_size)
                evidence = self._fresh(self._check(stage, key))
                if (evidence.image_id, evidence.image_archive_sha256, evidence.image_archive_size) != (
                        verified.image_id, verified.image_archive_sha256, verified.image_archive_size):
                    raise EvidenceInvalid('review archive identity mismatch')
                _write(stage / 'record.json', _json(asdict(evidence)))
                _fsync_dir(stage)
                self._pin(variant, key, create=True)
                if os.path.lexists(record):
                    existing = self._read_locked(record, key)
                    if (existing != evidence or _bytes(record / 'catalog.json.sig', bundle.MAX_SIGNATURE_BYTES)
                            != _bytes(stage / 'catalog.json.sig', bundle.MAX_SIGNATURE_BYTES)):
                        raise EvidenceInvalid('immutable record collision')
                    return self._fresh(existing)
                # Private root and flock serialize all cooperative writers.
                # Never overwrite any existing record (including corrupt).
                self._fresh(evidence)
                os.rename(stage, record)
                _fsync_dir(self.root)
                return evidence
            finally:
                if stage.exists():
                    shutil.rmtree(stage)

    def _read_locked(self, record, key):
        _private_dir(record)
        expected = {'catalog.json', 'catalog.json.sig', 'image.tar', 'record.json'}
        actual = set(p.name for p in record.iterdir())
        if actual - expected:
            raise EvidenceInvalid('unexpected retained inventory')
        if expected - actual:
            raise EvidenceMissing('incomplete retained inventory')
        evidence = self._check(record, key)
        if _bytes(record / 'record.json', 16384) != _json(asdict(evidence)):
            raise EvidenceInvalid('retained metadata mismatch')
        return evidence

    def _read(self, key):
        variant, record = self._paths(key)
        self._pin(variant, key)
        _private_dir(record)
        return self._read_locked(record, key)

    def review(self, key):
        """Fresh signed evidence metadata only; no install authority."""
        with self._lock():
            return self._fresh(self._read(key))

    def readback_accepted(self, key, reference, *, trusted_generation_lookup):
        """Readback evidence only, including expired records.

        Integration seam: caller MUST supply an independently authenticated
        lookup of an already accepted durable generation. No such production
        resolver exists in this change. Local tests use synthetic receipts.
        Never use this API to authorize installation/preparation/rollback.
        """
        if not isinstance(reference, str) or not reference or not callable(trusted_generation_lookup):
            raise EvidenceInvalid('accepted generation lookup required')
        accepted = trusted_generation_lookup(reference)
        if (type(accepted) is not AcceptedGeneration or accepted.reference != reference
                or type(accepted.accepted_at) is not int):
            raise EvidenceInvalid('accepted generation evidence unavailable')
        with self._lock():
            evidence = self._read(key)
            if (accepted.evidence != evidence or not evidence.published_at <= accepted.accepted_at
                    < evidence.expires_at or accepted.accepted_at > int(time.time())):
                raise EvidenceInvalid('accepted generation evidence mismatch')
            return evidence
