"""Read/verify-only explicit historical signed connector release selection.

This is NOT a platform install or an active bundle. It deliberately does not
change the updater's pinned helper, default catalog, Agent or Docker state.
Only an exact public release tag, signed catalog hash and on-demand connector
ID/version are accepted; no alternate origin, unsigned fallback or version
resolution. CE/Agent selected-generation version pinning is a separate contract.
"""
from dataclasses import dataclass
import os
import hashlib
import json
import time
from pathlib import Path
import re
import shutil
import stat
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

import connector_bundle as bundle
import plugin_catalog

_OFFICIAL_TRUST_SHA256 = '2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
_TAG = re.compile(r'plugin-connectors-v(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\Z')
_VERSION = re.compile(r'(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\Z')
_HOSTS = frozenset(('github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'))
PluginBundleError = bundle.PluginBundleError


@dataclass(frozen=True)
class VerifiedConnectorRelease:
    """Private review files only, intentionally not a StagedPluginBundle."""
    review_dir: Path
    catalog_path: Path
    signature_path: Path
    archive_path: Path
    release_tag: str
    plugin_id: str
    version: str
    target_platform: str
    image_store: str
    catalog_sha256: str
    image_archive_sha256: str
    image_archive_size: int
    image_id: str


def _trusted_asset_url(url):
    try:q=urlsplit(url);port=q.port
    except ValueError:raise PluginBundleError('invalid connector release asset URL') from None
    if q.scheme!='https' or q.hostname not in _HOSTS or q.username or q.password or q.fragment or port not in (None,443):
        raise PluginBundleError('connector release asset redirect outside trusted HTTPS origin')
    return q


class _ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _trusted_asset_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_release_asset(url, destination, max_bytes, *, timeout=90):
    """HTTPS GitHub release asset only, checking every redirect before request."""
    q=_trusted_asset_url(url)
    if q.hostname!='github.com' or not url.startswith(bundle.DEFAULT_RELEASE_BASE_URL+'/') or q.query:
        raise PluginBundleError('connector release asset must use fixed official release origin')
    destination=Path(destination)
    created=False
    try:
        request=Request(url,headers={'User-Agent':'ThingsPanel-Connector-Release-Review/1'})
        with build_opener(_ReleaseRedirect()).open(request,timeout=timeout) as response:
            _trusted_asset_url(response.geturl())
            length=response.headers.get('Content-Length')
            if length is not None:
                try: announced=int(length)
                except ValueError:raise PluginBundleError('connector asset Content-Length invalid') from None
                if not 0<announced<=max_bytes:
                    raise PluginBundleError('connector asset exceeds signed size bound')
            fd=os.open(str(destination),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
            created=True
            count=0
            with os.fdopen(fd,'wb') as output:
                while True:
                    block=response.read(bundle.CHUNK_SIZE)
                    if not block:break
                    count+=len(block)
                    if count>max_bytes:raise PluginBundleError('connector asset exceeds signed size bound')
                    output.write(block)
                if not count or (length is not None and count!=announced):
                    raise PluginBundleError('connector asset length mismatch')
                output.flush();os.fsync(output.fileno())
    except BaseException as e:
        if created:destination.unlink(missing_ok=True)
        if isinstance(e,PluginBundleError) or not isinstance(e,Exception):raise
        raise PluginBundleError('connector release asset download failed') from e


def _checked_trust_root(trust_root,parent):
    key=Path(trust_root)
    try:info=key.lstat()
    except OSError as e:raise PluginBundleError('official stock trust root unavailable') from e
    if not key.is_absolute() or not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or not 0<info.st_size<=4096:
        raise PluginBundleError('official stock trust root must be absolute external regular file')
    key=key.resolve()
    try:key.relative_to(parent)
    except ValueError:pass
    else:raise PluginBundleError('official stock trust root must be outside release review directory')
    # Read a bounded exact copy and pin its bytes; use a private immutable snapshot
    # for the verifier rather than trusting later reads of an external path.
    fd=os.open(key,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as stream:
        raw=stream.read(4097)
    if len(raw)>4096 or hashlib.sha256(raw).hexdigest()!=_OFFICIAL_TRUST_SHA256:
        raise PluginBundleError('official stock trust root pin mismatch')
    return raw


def select_connector_release(target_platform, *, release_tag, plugin_id, version,
                             expected_catalog_sha256, trust_root, stage_parent,
                             containerd=False, downloader=None):
    """Fetch exactly one explicitly pinned public connector archive for review.

    expected_catalog_sha256 must come from an independently approved immutable
    release receipt, not the fetched response. The existing stock signature
    verifier is mandatory and an expired catalog is refused. The optional
    downloader is a local deterministic testing seam, not an alternate origin
    or trust option; every result is still cryptographically verified. No Agent
    binary, other plugin archive, Pages bundle or active pointer is accessed.
    Review output must never be activated directly.
    """
    if not isinstance(target_platform,str) or target_platform not in bundle.SUPPORTED_PLATFORMS or type(containerd) is not bool:
        raise PluginBundleError('unsupported target platform or image store')
    if not isinstance(release_tag,str) or not _TAG.fullmatch(release_tag):
        raise PluginBundleError('exact official connector release tag required')
    if not isinstance(plugin_id,str) or not bundle.PLUGIN_ID_RE.fullmatch(plugin_id):
        raise PluginBundleError('exact plugin ID required')
    if not isinstance(version,str) or not _VERSION.fullmatch(version):
        raise PluginBundleError('exact plain semantic plugin version required')
    if not bundle._valid_digest(expected_catalog_sha256):
        raise PluginBundleError('exact approved signed catalog SHA256 required')
    parent=bundle._safe_stage_parent(stage_parent)
    trust_bytes=_checked_trust_root(trust_root,parent)
    root=Path(tempfile.mkdtemp(prefix='tp-connector-release-review-',dir=parent))
    os.chmod(root,0o700)
    fetch=downloader or _download_release_asset
    try:
        arch=target_platform.split('/',1)[1]
        store='containerd' if containerd else 'classic'
        name=f'catalog-linux-{arch}'+('-containerd' if containerd else '')+'.json'
        catalog_path=root/name;signature_path=root/(name+'.sig')
        release_url=bundle.DEFAULT_RELEASE_BASE_URL+'/'+release_tag
        bundle._download(fetch,release_url+'/'+name,catalog_path,bundle.MAX_CATALOG_BYTES)
        if bundle._sha256(catalog_path)!=expected_catalog_sha256:
            raise PluginBundleError('approved signed catalog bytes do not match release')
        bundle._download(fetch,release_url+'/'+name+'.sig',signature_path,bundle.MAX_SIGNATURE_BYTES)
        key=root/'.stock-root-verify.pem'
        fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(trust_bytes)
        def unique(pairs):
            result={}
            for k,v in pairs:
                if k in result:raise ValueError('duplicate signed catalog property')
                result[k]=v
            return result
        try:
            catalog=plugin_catalog.load_verified(catalog_path,key)
            if catalog!=json.loads(catalog_path.read_bytes(),object_pairs_hook=unique):
                raise ValueError('signed catalog parse mismatch')
        except Exception as error:raise PluginBundleError('connector catalog signature or schema invalid') from error
        finally:key.unlink(missing_ok=True)
        if bundle._sha256(catalog_path)!=expected_catalog_sha256:
            raise PluginBundleError('catalog changed during verification')
        if type(catalog.get('published_at')) is not int or type(catalog.get('expires_at')) is not int or not catalog['published_at']<=int(time.time())<catalog['expires_at']:
            raise PluginBundleError('signed connector catalog is not currently valid')
        entries=bundle._validate_catalog(catalog,target_platform)
        if catalog['release_tag']!=release_tag or catalog.get('image_store','classic')!=store:
            raise PluginBundleError('signed release tag or image store mismatch')
        names=[bundle._release_image_name(e['id'],arch) for e in entries]
        if len(names)!=len(set(names)):
            raise PluginBundleError('signed release asset names collide')
        matches=[e for e in entries if e['id']==plugin_id and e.get('version')==version]
        if len(matches)!=1 or matches[0].get('delivery')!='on-demand':
            raise PluginBundleError('exact signed on-demand connector version not found')
        entry=matches[0];size=entry['image_archive_size']
        archive_name=bundle._release_image_name(plugin_id,arch);archive_path=root/archive_name
        bundle._download(fetch,release_url+'/'+archive_name,archive_path,size)
        if archive_path.stat().st_size!=size or bundle._sha256(archive_path)!=entry['image_archive_sha256']:
            raise PluginBundleError('selected archive differs from signed image size or digest')
        return VerifiedConnectorRelease(root,catalog_path,signature_path,archive_path,release_tag,plugin_id,version,
                                        target_platform,store,expected_catalog_sha256,entry['image_archive_sha256'],
                                        size,entry['image_id'])
    except BaseException:
        shutil.rmtree(root,ignore_errors=True)
        raise
