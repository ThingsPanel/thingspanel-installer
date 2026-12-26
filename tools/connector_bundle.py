#!/usr/bin/env python3
"""Fetch and stage one signed, per-architecture plugin bundle.

The returned directory is private and isolated. This module never extracts an
archive, executes the Agent, loads a Docker image, or changes an active bundle.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import plugin_catalog


DEFAULT_PAGES_BASE_URL = 'https://install.thingspanel.io'
DEFAULT_RELEASE_BASE_URL = 'https://github.com/ThingsPanel/thingspanel-installer/releases/download'
SUPPORTED_PLATFORMS = frozenset(('linux/amd64', 'linux/arm64'))
MAX_CATALOG_BYTES = 1024 * 1024
MAX_SIGNATURE_BYTES = 16 * 1024
MAX_AGENT_BYTES = 64 * 1024 * 1024
MAX_IMAGE_ARCHIVE_BYTES = 12 * 1024 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
SHA256_RE = re.compile(r'^[0-9a-f]{64}$')
PLUGIN_ID_RE = re.compile(r'[a-z0-9][a-z0-9-]{0,62}')
RELEASE_IMAGE_NAMES = {'homeassistant': 'ha', 'http-adapter': 'http'}


class PluginBundleError(RuntimeError):
    """The optional plugin bundle is absent, malformed, or untrusted."""


@dataclass(frozen=True)
class StagedPluginBundle:
    """Validated files in a new private directory; caller owns cleanup/promotion."""

    stage_dir: Path
    catalog_path: Path
    signature_path: Path
    agent_path: Path
    image_archives: dict
    catalog: dict


def _validate_https_base(value, *, release=False):
    parsed = urlsplit(value)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise PluginBundleError('bundle base URL must be an absolute HTTPS URL without credentials, query, or fragment')
    if release:
        normalized = value.rstrip('/')
        if normalized != DEFAULT_RELEASE_BASE_URL:
            raise PluginBundleError('release base URL must be the configured ThingsPanel GitHub Releases base')
    elif value.rstrip('/') != DEFAULT_PAGES_BASE_URL:
        raise PluginBundleError('catalog base URL must be the configured ThingsPanel Pages site')
    return value.rstrip('/')


def _safe_stage_parent(path):
    path = Path(path)
    try:
        info = path.lstat()
    except OSError as error:
        raise PluginBundleError('plugin stage parent is unavailable') from error
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise PluginBundleError('plugin stage parent must be a real directory')
    return path.resolve()


def _download_stream(url, destination, max_bytes, *, timeout=90):
    """Stream a URL to a new mode-0600 file, enforcing the byte limit while reading."""
    destination = Path(destination)
    request = Request(url, headers={'User-Agent': 'ThingsPanel-Plugin-Bundle/1'})
    try:
        with urlopen(request, timeout=timeout) as response:
            final = urlsplit(response.geturl())
            source = urlsplit(url)
            allowed_hosts = {source.hostname}
            if source.hostname == 'github.com':
                allowed_hosts.update(('release-assets.githubusercontent.com', 'objects.githubusercontent.com'))
            if final.scheme != 'https' or final.hostname not in allowed_hosts:
                raise PluginBundleError('bundle asset redirected outside its trusted HTTPS host')
            length = response.headers.get('Content-Length')
            if length is not None:
                try:
                    announced = int(length)
                except ValueError:
                    raise PluginBundleError('bundle asset has an invalid Content-Length') from None
                if announced < 0 or announced > max_bytes:
                    raise PluginBundleError('bundle asset exceeds its configured size limit')
            fd = os.open(str(destination), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            count = 0
            try:
                with os.fdopen(fd, 'wb') as output:
                    while True:
                        block = response.read(CHUNK_SIZE)
                        if not block:
                            break
                        count += len(block)
                        if count > max_bytes:
                            raise PluginBundleError('bundle asset exceeds its configured size limit')
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
            if count == 0:
                destination.unlink(missing_ok=True)
                raise PluginBundleError('bundle asset is empty')
    except PluginBundleError:
        raise
    except Exception as error:  # noqa: BLE001 - URL/client errors are an optional bundle failure.
        destination.unlink(missing_ok=True)
        raise PluginBundleError('bundle asset download failed') from error


def _download(fetcher, url, destination, max_bytes):
    """Call a testable downloader and enforce a postcondition on its output."""
    fetcher(url, destination, max_bytes)
    path = Path(destination)
    try:
        info = path.lstat()
    except OSError:
        raise PluginBundleError('bundle downloader did not create an asset') from None
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise PluginBundleError('bundle downloader returned a non-regular asset')
    if info.st_size <= 0:
        raise PluginBundleError('bundle asset is empty')
    if info.st_size > max_bytes:
        raise PluginBundleError('bundle asset exceeds its configured size limit')
    os.chmod(path, 0o600)


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(CHUNK_SIZE), b''):
            digest.update(block)
    return digest.hexdigest()


def _valid_digest(value):
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


def _validate_catalog(catalog, target_platform):
    if catalog.get('target_platform') != target_platform:
        raise PluginBundleError('plugin catalog target platform does not match Docker')
    try:
        bundle = plugin_catalog.validate_bundle_metadata(
            catalog.get('target_platform'), catalog.get('release_tag'), catalog.get('agent_sha256'))
    except (TypeError, ValueError) as error:
        raise PluginBundleError('plugin catalog bundle metadata is invalid') from error
    if bundle is None or not _valid_digest(catalog.get('agent_sha256')):
        raise PluginBundleError('plugin catalog Agent metadata is incomplete or invalid')
    entries = catalog.get('plugins')
    if not isinstance(entries, list) or not entries:
        raise PluginBundleError('plugin catalog has no plugin entries')
    ids = set()
    for entry in entries:
        plugin_id = entry.get('id') if isinstance(entry, dict) else None
        if not isinstance(plugin_id, str) or not PLUGIN_ID_RE.fullmatch(plugin_id) or plugin_id in ids:
            raise PluginBundleError('plugin catalog plugin IDs are malformed or duplicated')
        delivery = entry.get('delivery')
        if delivery is not None:
            size = entry.get('image_archive_size')
            if (delivery != 'on-demand' or type(size) is not int or not 0 < size <= 512 << 20 or
                    plugin_id in ('homeassistant', 'http-adapter', 'modbus') or
                    not re.fullmatch(r'plugin-connectors-v[0-9]+\.[0-9]+\.[0-9]+', catalog['release_tag'])):
                raise PluginBundleError('unsupported connector delivery policy')
        ids.add(plugin_id)
        if entry.get('image_platform') != target_platform:
            raise PluginBundleError('%s image platform does not match Docker' % plugin_id)
        if not _valid_digest(entry.get('image_archive_sha256')):
            raise PluginBundleError('%s image archive digest is invalid' % plugin_id)
        image_id = entry.get('image_id')
        if not isinstance(image_id, str) or re.fullmatch(r'sha256:[0-9a-f]{64}', image_id) is None:
            raise PluginBundleError('%s image ID is invalid' % plugin_id)
    return entries


def image_archive(root, plugin_id):
    if not isinstance(plugin_id, str) or not PLUGIN_ID_RE.fullmatch(plugin_id):
        raise PluginBundleError('invalid plugin ID for image archive')
    return Path(root) / 'plugins' / (plugin_id + '-image.tar')


def _release_image_name(plugin_id, arch):
    return '%s-image-linux-%s.tar' % (RELEASE_IMAGE_NAMES.get(plugin_id, plugin_id), arch)


def stage_plugin_bundle(target_platform, *, trust_root, stage_parent,
                        pages_base_url=DEFAULT_PAGES_BASE_URL,
                        release_base_url=DEFAULT_RELEASE_BASE_URL,
                        downloader=None, catalog_loader=None, accept_catalog=None, containerd=False,
                        connectors=False,
                        max_agent_bytes=MAX_AGENT_BYTES,
                        max_image_archive_bytes=MAX_IMAGE_ARCHIVE_BYTES):
    """Verify and download a per-platform bundle into a new private stage.

    ``downloader(url, destination, max_bytes)`` and ``catalog_loader(path,
    trust_root)`` are injectable for deterministic tests. The default loader is
    the existing ``plugin_catalog.load_verified`` implementation.
    """
    if target_platform not in SUPPORTED_PLATFORMS:
        raise PluginBundleError('unsupported Docker target platform')
    for limit in (max_agent_bytes, max_image_archive_bytes):
        if type(limit) is not int or limit <= 0:
            raise PluginBundleError('bundle size limits must be positive integers')
    trust_root = Path(trust_root)
    if not trust_root.is_absolute() or not trust_root.is_file():
        raise PluginBundleError('plugin trust root must be an available absolute package-external file')
    pages_base_url = _validate_https_base(pages_base_url)
    release_base_url = _validate_https_base(release_base_url, release=True)
    parent = _safe_stage_parent(stage_parent)
    trust_root = trust_root.resolve()
    try:
        trust_root.relative_to(parent)
    except ValueError:
        pass
    else:
        raise PluginBundleError('plugin trust root must be outside the plugin stage parent')
    fetcher = downloader or _download_stream
    loader = catalog_loader or plugin_catalog.load_verified
    arch = target_platform.split('/', 1)[1]
    stage = Path(tempfile.mkdtemp(prefix='tp-plugin-bundle-', dir=str(parent)))
    os.chmod(stage, 0o700)
    try:
        suffix = '-containerd' if containerd else ''
        catalog_path = stage / ('catalog-linux-%s%s.json' % (arch, suffix))
        signature_path = Path(str(catalog_path) + '.sig')
        catalog_base = pages_base_url + ('/plugins/connectors/' if connectors else '/plugins/')
        _download(fetcher, catalog_base + catalog_path.name,
                  catalog_path, MAX_CATALOG_BYTES)
        _download(fetcher, catalog_base + signature_path.name,
                  signature_path, MAX_SIGNATURE_BYTES)
        try:
            catalog = loader(catalog_path, trust_root)
        except Exception as error:  # noqa: BLE001 - verifier errors must remain fail-closed.
            raise PluginBundleError('plugin catalog signature or schema is invalid') from error
        entries = _validate_catalog(catalog, target_platform)
        if catalog.get('image_store', 'classic') != ('containerd' if containerd else 'classic'):
            raise PluginBundleError('Signed catalog does not match the Docker image store')
        if accept_catalog is not None and not accept_catalog(catalog):
            shutil.rmtree(stage)
            return None
        names = [_release_image_name(entry['id'], arch) for entry in entries]
        if len(names) != len(set(names)):
            raise PluginBundleError('plugin catalog release asset names collide')
        release_url = '%s/%s' % (release_base_url, catalog['release_tag'])
        agent_path = stage / ('tp-agent-linux-%s' % arch)
        _download(fetcher, release_url + '/' + agent_path.name, agent_path, max_agent_bytes)
        if _sha256(agent_path) != catalog['agent_sha256']:
            raise PluginBundleError('Agent binary digest does not match the signed catalog')
        archives = {}
        for entry, name in zip(entries, names):
            if entry.get('delivery') == 'on-demand':
                continue
            path = stage / name
            _download(fetcher, release_url + '/' + name, path, max_image_archive_bytes)
            if _sha256(path) != entry['image_archive_sha256']:
                raise PluginBundleError('%s image archive digest does not match the signed catalog' % entry['id'])
            archives[entry['id']] = path
        return StagedPluginBundle(stage, catalog_path, signature_path, agent_path, archives, catalog)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def arrange_staged_bundle(staged):
    """Arrange a newly verified stage for the existing Agent host helpers."""
    root = Path(staged.stage_dir)
    if root.is_symlink() or not root.is_dir():
        raise PluginBundleError('plugin stage is not a real directory')
    for name in ('bin', 'plugins'):
        (root / name).mkdir(mode=0o700)
    for source, relative in (
        (staged.catalog_path, 'plugins/plugin-catalog.json'),
        (staged.signature_path, 'plugins/plugin-catalog.json.sig'),
        (staged.agent_path, 'bin/tp-agent'),
        *((path, image_archive(root, plugin_id).relative_to(root))
          for plugin_id, path in staged.image_archives.items()),
    ):
        source = Path(source)
        if source.parent != root or source.is_symlink() or not source.is_file():
            raise PluginBundleError('plugin stage contains an invalid asset')
        os.replace(source, root / relative)
    os.chmod(root / 'bin/tp-agent', 0o700)
    return root


def _check_active_asset(path, maximum):
    try:
        info = path.lstat()
    except OSError:
        raise PluginBundleError('active plugin bundle is incomplete') from None
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 or info.st_size > maximum:
        raise PluginBundleError('active plugin bundle contains an invalid asset')


def verify_active_bundle(root, trust_root, target_platform, *, require_unexpired=False):
    """Recheck an already activated bundle, including an expired catalog's signature.

    This is only for restoring an existing Agent. The Agent itself continues to
    reject expired catalogs for new installations and preparations.
    """
    root = Path(root)
    for directory in (root, root / 'bin', root / 'plugins'):
        if directory.is_symlink() or not directory.is_dir():
            raise PluginBundleError('active plugin bundle is not a real directory')
    catalog_path = root / 'plugins/plugin-catalog.json'
    signature_path = root / 'plugins/plugin-catalog.json.sig'
    agent_path = root / 'bin/tp-agent'
    for path, maximum in ((catalog_path, MAX_CATALOG_BYTES), (signature_path, MAX_SIGNATURE_BYTES),
                          (agent_path, MAX_AGENT_BYTES)):
        _check_active_asset(path, maximum)
    try:
        raw = catalog_path.read_bytes()
        verifier = plugin_catalog._verifier()
        verifier.verify_signature(raw, signature_path.read_bytes(), verifier.load_trust_root(trust_root))
        catalog = json.loads(raw)
        if catalog.get('schema') != plugin_catalog.SCHEMA or type(catalog.get('expires_at')) is not int:
            raise ValueError('invalid catalog')
        for entry in catalog['plugins']:
            plugin_catalog.check_entry(entry)
        plugin_catalog.validate_catalog_bundle(catalog)
        entries = _validate_catalog(catalog, target_platform)
    except Exception as error:  # noqa: BLE001 - all verifier errors fail closed.
        raise PluginBundleError('active plugin catalog signature or schema is invalid') from error
    if require_unexpired and int(time.time()) >= catalog['expires_at']:
        raise PluginBundleError('pending catalog expired before activation')
    if _sha256(agent_path) != catalog['agent_sha256']:
        raise PluginBundleError('active plugin Agent digest mismatch')
    for entry in entries:
        if entry.get('delivery') == 'on-demand':
            continue
        archive = image_archive(root, entry['id'])
        _check_active_asset(archive, MAX_IMAGE_ARCHIVE_BYTES)
        if _sha256(archive) != entry['image_archive_sha256']:
            raise PluginBundleError('active %s image archive digest mismatch' % entry['id'])
    return catalog
