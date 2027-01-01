"""Prepare this installer's native service identities; never copy test-host secrets."""
import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import hashlib
import importlib.util
import re
import tempfile
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit, quote
import uuid

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'config/native'
CELL = 'community'
INSTANCE = 'community-mosquitto'
CLIENT = 'tp-community-backend'
_UPDATE_FILES = None
MANAGED_PROTOCOLS = {
    'http-adapter': ('HTTP', 'TP_HTTP_MQTT', None),
    'modbus': ('MODBUS', 'TP_MODBUS_MQTT', 'modbus-managed'),
}
# Extra community migrations the backend's own startup does not apply. Each group is tied to the marker (source directory in the
# same image) of the feature that ships it: marker present => every file of the group must be in the image. To add a migration,
# add a line here (sql/33.sql: plugin runtime identities (T4); sql/34.sql + 35.sql: plugin installation records and tenant menu).
EXTRA_SQL_REQUIREMENTS = (
    ('internal/pluginidentity', ('33.sql',)),
    ('internal/plugininstall', ('34.sql', '35.sql')),
)
EXTRA_COMMUNITY_SQL = tuple(name for _, names in EXTRA_SQL_REQUIREMENTS for name in names)
EXTRA_COMMUNITY_COMPONENT = 'community-ext'
# VERSION_NUMBER is not usable as the marker (it stays 25 while 33.sql exists) and image tags may be arbitrary local tags.


def command(*args, data=None):
    result = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=ROOT)
    if result.returncode:
        # Child output and arguments may contain interpolated credentials (for
        # example a database URL). Do not propagate either into installer logs.
        raise RuntimeError(f'Native preparation command failed (exit {result.returncode})')
    return result.stdout.decode().strip()


def image_has_marker(container, marker):
    """True/False when the image clearly has/lacks the marker; raises if that cannot be determined."""
    with tempfile.TemporaryDirectory(prefix='tp-marker-') as temp:
        result = subprocess.run(['docker', 'cp', container + ':/go/src/app/' + marker, temp + '/m'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=ROOT)
    if result.returncode == 0: return True
    if b'could not find the file' in result.stderr.lower() or b'no such file' in result.stderr.lower(): return False
    raise RuntimeError('Cannot tell whether the backend image ships ' + marker + ' (marker probe failed); refusing to guess')


def image_markers(container):
    return {marker for marker, _ in EXTRA_SQL_REQUIREMENTS if image_has_marker(container, marker)}


def required_extra_sql(community, markers, image, requirements=EXTRA_SQL_REQUIREMENTS):
    """Return the extra migration files to apply. For each group whose marker is in `markers` (the image has that feature) every
    file must exist, otherwise fail. A group whose marker is absent is skipped with a log line; files that exist are still applied."""
    problems, present = [], []
    for marker, names in requirements:
        for name in names:
            if (community / name).is_file():
                present.append(community / name)
            elif marker in markers:
                problems.append('sql/' + name + ' (image contains ' + marker + ')')
            else:
                print('Backend image ' + image + ' predates ' + marker + '; skipping sql/' + name, flush=True)
    if problems:
        raise RuntimeError('Backend image ' + image + ' is missing required migration ' + ', '.join(problems)
                           + '; the image was packaged incorrectly. Refusing to continue.')
    return present


def validate_thingsvis_database(config):
    """Reject unsupported datasource before generating credentials or starting services.

    This guard covers the current ThingsVis service only; it does not certify a
    platform storage profile or inspect any external database.
    """
    service = config.get('services', {}).get('thingsvis-server')
    if not isinstance(service, dict):
        raise RuntimeError('ThingsVis service is missing from the selected Compose configuration')
    environment = service.get('environment')
    if isinstance(environment, list):
        values = [entry.partition('=') for entry in environment if isinstance(entry, str)]
        matches = [value for key, separator, value in values if key == 'DATABASE_URL' and separator]
        if len(matches) != 1:
            raise RuntimeError('ThingsVis DATABASE_URL is missing or ambiguous in the selected Compose configuration')
        environment = {'DATABASE_URL': matches[0]}
    if not isinstance(environment, dict):
        raise RuntimeError('ThingsVis database configuration is missing from the selected Compose configuration')
    database_url = environment.get('DATABASE_URL')
    if not isinstance(database_url, str):
        raise RuntimeError('ThingsVis DATABASE_URL is missing from the selected Compose configuration')
    # Do not echo DATABASE_URL: it can contain credentials.
    parsed_url = urlsplit(database_url)
    if parsed_url.scheme not in ('postgres', 'postgresql') or not parsed_url.hostname or '$' in parsed_url.hostname:
        raise RuntimeError('ThingsVis currently supports only a PostgreSQL datasource in this installer')


def validate_supported_backend_database(config):
    """Conservative guard for the currently shipped PG backend configuration.

    This does not certify the complete platform profile or an external server.
    New provider configuration requires an explicit reviewed contract.
    """
    services = config.get('services', {})
    backend = services.get('backend') if isinstance(services, dict) else None
    if not isinstance(backend, dict):
        raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
    env = backend.get('environment')
    if isinstance(env, list):
        parsed = {}
        for item in env:
            if not isinstance(item, str) or '=' not in item:
                raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
            key, value = item.split('=', 1)
            if key in parsed:
                raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
            parsed[key] = value
        env = parsed
    if not isinstance(env, dict):
        raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
    # Keep accepting legacy-only installed Compose files during upgrade preflight.
    # New defaults carry both contracts until the published v1.3.0 image is retired.
    legacy_required = ('GOTP_DB_PSQL_HOST', 'GOTP_DB_PSQL_PORT', 'GOTP_DB_PSQL_USERNAME', 'GOTP_DB_PSQL_DBNAME')
    if any(not isinstance(env.get(key), (str, int)) or not str(env[key]).strip() or '$' in str(env[key]) for key in legacy_required):
        raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
    if env['GOTP_DB_PSQL_HOST'] == 'postgres' and not isinstance(services.get('postgres'), dict):
        raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
    relational_required = (
        'GOTP_RELATIONAL_POSTGRES_PLATFORM_HOST', 'GOTP_RELATIONAL_POSTGRES_PLATFORM_PORT',
        'GOTP_RELATIONAL_POSTGRES_PLATFORM_DATABASE', 'GOTP_RELATIONAL_POSTGRES_PLATFORM_USERNAME',
        'GOTP_RELATIONAL_POSTGRES_PLATFORM_PASSWORD',
    )
    relational_keys = [key for key in env if key.startswith('GOTP_RELATIONAL_')]
    if relational_keys:
        if env.get('GOTP_RELATIONAL_DRIVER') != 'postgres' or any(
            not isinstance(env.get(key), (str, int)) or not str(env[key]).strip() or
            ('$' in str(env[key]) and not key.endswith('_PASSWORD'))
            for key in relational_required
        ):
            raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
        if env['GOTP_RELATIONAL_POSTGRES_PLATFORM_HOST'] == 'postgres' and not isinstance(services.get('postgres'), dict):
            raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
    for key, value in env.items():
        upper = str(key).upper()
        if upper.startswith(('GOTP_DB_MYSQL_', 'GOTP_DB_MARIADB_')) and value not in (None, ''):
            raise RuntimeError('A MySQL backend is not supported by this installer')
        if upper in ('GOTP_RELATIONAL_DRIVER', 'GOTP_DB_PSQL_DBTYPE', 'GOTP_DB_DRIVER', 'GOTP_DB_PROVIDER', 'GOTP_DB_TYPE', 'DB_DRIVER', 'DB_PROVIDER', 'DB_TYPE', 'DATABASE_TYPE', 'DATABASE_PROVIDER', 'DATABASE_DRIVER') and str(value).lower() not in ('postgres', 'postgresql', 'pg'):
            raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')
        if upper == 'DATABASE_URL' and (not isinstance(value, str) or urlsplit(value).scheme not in ('postgres', 'postgresql')):
            raise RuntimeError('Cannot confirm the supported PostgreSQL backend configuration')


def check_thingsvis_database(uninterpolated=False):
    args = ['docker', 'compose', 'config']
    try:
        rendered = command(*args, '--format', 'json')
    except RuntimeError:
        if not uninterpolated:
            raise
        rendered = command(*args, '--no-interpolate', '--format', 'json')
    config = json.loads(rendered)
    validate_thingsvis_database(config)
    validate_supported_backend_database(config)


def sql(database, statement):
    return command('docker', 'compose', 'exec', '-T', 'postgres', 'psql', '-X', '-qAt',
                   '-U', 'postgres', '-d', database, '-v', 'ON_ERROR_STOP=1', data=statement.encode())


def update_files():
    """Load the existing reviewed updater only after datasource preflight."""
    global _UPDATE_FILES
    if _UPDATE_FILES is None:
        spec = importlib.util.spec_from_file_location('tp_native_update_files', Path(__file__).with_name('update.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _UPDATE_FILES = module
    return _UPDATE_FILES


def save(name, value, broker=False, lock_held=False):
    # Formal install/upgrade holds the updater's process lock. Reuse its
    # durable replacement implementation: writing an existing 0440 broker
    # file in place fails for supported non-root Docker Desktop installs.
    files = update_files()
    path = files.safe_target(CONFIG, ('broker/' if broker else '') + name)
    original = files.file_info(path)
    ownership = original
    if broker and os.name == 'posix' and os.geteuid() == 0:
        ownership = {'uid': 1883, 'gid': 1883}
    write_configuration_file(path, (json.dumps(value, indent=2) + '\n').encode('utf-8'),
                             0o440 if broker else 0o600, ownership, lock_held=lock_held)


def write_configuration_file(path, content, mode, ownership=None, lock_held=False):
    files = update_files()
    original = files.file_info(path)
    owner = ownership if ownership is not None else original
    # Avoid unnecessary inode changes for configuration that is already exact.
    if original is not None and path.read_bytes() == content and original['mode'] == mode:
        if owner is None or os.name == 'nt' or (original['uid'], original['gid']) == (owner['uid'], owner['gid']):
            return
    if (ROOT / '.thingspanel-update/journal.json').exists():
        transaction = files.Transaction(ROOT)
        relative = path.relative_to(ROOT).as_posix()
        data = transaction.load()
        if data and data['phase'] == 'activation_started' and os.environ.get('TP_INSTALLER_ACTIVE_OPERATION') == data['operation']:
            transaction.write_activation_file(relative, content, mode, owner)
        elif data and data['phase'] in ('complete', 'recovered') and relative == 'config/native/broker/services.json':
            # Preserve the existing explicit device-scope refresh command.
            # This is one atomic resource projection, not an install retry or
            # identity change; serialize it against any new installer run.
            if lock_held:
                latest = transaction.load()
                if latest is None or latest['phase'] not in ('complete', 'recovered'):
                    raise RuntimeError('Installation state changed; broker refresh was not applied')
                files.durable_bytes(path, content, mode, owner)
            else:
                with files.update_lock(transaction.state):
                    latest = transaction.load()
                    if latest is None or latest['phase'] not in ('complete', 'recovered'):
                        raise RuntimeError('Installation state changed; broker refresh was not applied')
                    files.durable_bytes(path, content, mode, owner)
        else:
            raise RuntimeError('Configuration requires an active installer operation; preserve unresolved installation state')
    else:
        files.durable_bytes(path, content, mode, owner)


def configure_community_key():
    files = update_files()
    key = files.safe_target(CONFIG, 'community-login.pem')
    info = files.file_info(key)
    if info is not None:
        if os.name == 'posix' and info['mode'] & 0o077:
            raise RuntimeError('Existing community key is not private')
        if not key.read_bytes().startswith(b'-----BEGIN RSA PRIVATE KEY-----'):
            raise RuntimeError('Invalid community key format; preserve existing configuration')
        command('openssl', 'rsa', '-in', str(key), '-check', '-noout')
        return
    with tempfile.TemporaryDirectory(prefix='tp-community-key-') as tmp:
        path = Path(tmp) / 'key.pem'
        options = ['-traditional'] if command('openssl', 'version').startswith(('OpenSSL 3.', 'OpenSSL 4.')) else []
        command('openssl', 'genrsa', *options, '-out', str(path), '2048')
        data = path.read_bytes()
        if not data.startswith(b'-----BEGIN RSA PRIVATE KEY-----'):
            raise RuntimeError('OpenSSL must produce a PKCS#1 key')
        write_configuration_file(key, data, 0o600)


def configure_broker_tls():
    files = update_files()
    identity = files.safe_target(CONFIG, 'broker/owner.pem')
    cert = files.safe_target(CONFIG, 'broker/owner.crt')
    if files.file_info(identity) is None:
        if files.file_info(cert) is not None:
            raise RuntimeError('Broker TLS private identity is missing; preserve the certificate for review')
        with tempfile.TemporaryDirectory(prefix='tp-broker-tls-') as temporary:
            key, public = Path(temporary) / 'key.pem', Path(temporary) / 'cert.pem'
            command('openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '3650',
                    '-subj', '/CN=broker-owner', '-addext', 'subjectAltName=DNS:broker-owner,IP:127.0.0.1',
                    '-keyout', str(key), '-out', str(public))
            owner = {'uid': 1883, 'gid': 1883} if os.name == 'posix' and os.geteuid() == 0 else None
            # Keep the identity intact if setup exits before distributing the public certificate.
            write_configuration_file(identity, key.read_bytes() + public.read_bytes(), 0o440, owner)
    if files.file_info(cert) is None:
        public = command('openssl', 'x509', '-in', str(identity), '-outform', 'PEM')
        write_configuration_file(cert, (public + '\n').encode('ascii'), 0o444)


def secret_value(value, key, from_dotenv=False):
    if value is None:
        return None
    if from_dotenv:
        value = value.strip()
        literal = value.startswith("'") and value.endswith("'")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('\"', "'"):
            value = value[1:-1]
        if ('$' in value and not literal) or '\\' in value or ' #' in value:
            raise RuntimeError(key + ' must be a stable literal .env value; existing configuration was not changed')
    if len(value) < 32 or any(character in value for character in ('\n', '\r', '\x00')):
        raise RuntimeError(key + ' must contain at least 32 characters; existing configuration was not changed')
    return value


def deployment_secret(current, key):
    """Keep a deployment service credential stable across install and upgrade."""
    saved = current.get(key)
    supplied = os.environ.get(key)

    saved_value, supplied_value = secret_value(saved, key, True), secret_value(supplied, key)
    if saved_value is not None and supplied_value is not None and saved_value != supplied_value:
        raise RuntimeError(key + ' conflicts with the existing deployment; existing configuration was not changed')
    if saved is not None:
        return saved  # Preserve quoting; removing it can enable Compose interpolation.
    if supplied_value is not None:
        if re.fullmatch(r'[A-Za-z0-9_+=./-]+', supplied_value) is None:
            raise RuntimeError(key + ' needs an unambiguous .env encoding; existing configuration was not changed')
        return supplied_value
    return secrets.token_hex(32)


def thingsvis_auth_settings(current):
    """Rotate once only when the verified-SSO artifact is explicitly selected.

    The target is a release-owner assertion bound to its reviewed image lock;
    it is not a claim that this installer has verified a registry signature.
    """
    policy = 'verified-sso-v1'
    recorded = current.get('TP_THINGSVIS_AUTH_POLICY', '')
    target = os.environ.get('TP_THINGSVIS_AUTH_POLICY_TARGET', current.get('TP_THINGSVIS_AUTH_POLICY_TARGET', ''))
    selected = os.environ.get('TP_THINGSVIS_IMAGE', current.get('TP_THINGSVIS_IMAGE', ''))
    local_id = os.environ.get('TP_THINGSVIS_LOCAL_IMAGE_ID', current.get('TP_THINGSVIS_LOCAL_IMAGE_ID', ''))
    if local_id and (not selected or re.fullmatch(r'sha256:[0-9a-f]{64}', local_id) is None):
        raise RuntimeError('A local ThingsVis image requires its exact Docker image ID and selected image')
    selection = {'TP_THINGSVIS_IMAGE': selected} if selected else {}
    if local_id or 'TP_THINGSVIS_LOCAL_IMAGE_ID' in current or 'TP_THINGSVIS_LOCAL_IMAGE_ID' in os.environ:
        selection['TP_THINGSVIS_LOCAL_IMAGE_ID'] = local_id
    if recorded not in ('', policy) or target not in ('', policy):
        raise RuntimeError('Unknown ThingsVis auth policy; preserve the existing deployment')
    if recorded and target != policy:
        raise RuntimeError('A secured ThingsVis deployment cannot silently downgrade its auth policy')
    if target == policy:
        if not selected or selected.split('@', 1)[0].endswith(':v1.0.23'):
            raise RuntimeError('Select the reviewed secure ThingsVis image before upgrading the auth policy')
        # Prior accept-all SSO could mint signed tokens even with a strong
        # custom key. No old key is safe to carry across this policy boundary.
        if not recorded:
            if 'TP_THINGSVIS_AUTH_SECRET' in os.environ:
                raise RuntimeError('An exported auth secret would override the rotated .env identity; remove that override before the policy upgrade')
            values = {'TP_THINGSVIS_AUTH_SECRET': secrets.token_hex(32),
                      'TP_THINGSVIS_AUTH_POLICY': policy, 'TP_THINGSVIS_AUTH_POLICY_TARGET': policy}
            values.update(selection)
            return values
        if not current.get('TP_THINGSVIS_AUTH_SECRET'):
            raise RuntimeError('The secured ThingsVis auth identity is missing; preserve the deployment')
    values = {'TP_THINGSVIS_AUTH_SECRET': deployment_secret(current, 'TP_THINGSVIS_AUTH_SECRET')}
    values.update(selection)
    return values


def configure():
    if (ROOT / '.thingspanel-update/journal.json').exists():
        transaction = update_files().Transaction(ROOT)
        data = transaction.load()
        active = data and data['phase'] == 'activation_started' and os.environ.get('TP_INSTALLER_ACTIVE_OPERATION') == data['operation']
        if not active and (data is None or data['phase'] not in ('complete', 'recovered')):
            raise RuntimeError('Native preparation requires the active installer operation; preserve unresolved installation state')
    CONFIG.mkdir(parents=True, exist_ok=True)
    envfile = ROOT / '.env'
    text = envfile.read_text(encoding='utf-8') if envfile.exists() else ''
    current = dict(line.split('=', 1) for line in text.splitlines() if '=' in line and not line.startswith('#'))
    auth_keys = ('TP_THINGSVIS_AUTH_SECRET', 'TP_THINGSVIS_AUTH_POLICY', 'TP_THINGSVIS_AUTH_POLICY_TARGET', 'TP_THINGSVIS_IMAGE', 'TP_THINGSVIS_LOCAL_IMAGE_ID')
    for key in auth_keys:
        matches = [line.split('=', 1)[1] for line in text.splitlines()
                   if '=' in line and line.split('=', 1)[0].strip() == key]
        if len(matches) > 1:
            raise RuntimeError('Ambiguous ThingsVis auth configuration; existing configuration was not changed')
        if matches:
            current[key] = matches[0]
    auth = thingsvis_auth_settings(current)
    integration_keys = ('TP_MARKETINSTALL_PROVIDER_TOKEN', 'TP_MARKETINSTALL_THINGSVIS_IDENTITY_TOKEN',
                        'TP_MARKETINSTALL_THINGSVIS_TOKEN')
    integration = {key: deployment_secret(current, key) for key in integration_keys}
    if len({secret_value(value, key, True) for key, value in integration.items()}) != len(integration):
        raise RuntimeError('Market installation service credentials must be distinct; existing configuration was not changed')
    defaults = {'TP_DATABASE_PASSWORD': 'postgresThingsPanel', 'TP_NATIVE_DB_PASSWORD': current.get('TP_DATABASE_PASSWORD', 'postgresThingsPanel'),
                'TP_BROKER_DATABASE_DSN': 'host=postgres user=postgres password=' + current.get('TP_DATABASE_PASSWORD', 'postgresThingsPanel') + ' dbname=ThingsPanel port=5432 sslmode=disable',
                'TP_JWT_KEY': secrets.token_hex(32), 'TP_AUTOMATION_TOKEN': secrets.token_hex(32),
                'TP_MQTT_USER': 'tp-community-platform', 'TP_MQTT_PASSWORD': secrets.token_hex(32),
                'TP_PROTOCOL_MQTT_USER': 'tp-community-protocols', 'TP_PROTOCOL_MQTT_PASSWORD': secrets.token_hex(32),
                'TP_DEPLOYMENT_ID': 'community', 'TP_BROKER_CELL': CELL, 'TP_BROKER_INSTANCE': INSTANCE, 'TP_MQTT_CLIENT_ID': CLIENT,
                'TP_NOTIFICATION_KEYRING_B64': base64.b64encode(json.dumps({'main': base64.b64encode(secrets.token_bytes(32)).decode()}).encode()).decode()}
    for key in ('TP_BROKER_EVIDENCE_TOKEN', 'TP_BROKER_PUBLISHED_EVIDENCE_TOKEN', 'TP_NATIVE_READINGS_PASSWORD', 'TP_NATIVE_SIMULATOR_PASSWORD'):
        defaults[key] = deployment_secret(current, key)
    dep = current.get('TP_DEPLOYMENT_ID', defaults['TP_DEPLOYMENT_ID'])
    defaults['TP_GATEWAY_RUNTIME_PROVIDER_ID'] = str(uuid.uuid5(uuid.NAMESPACE_OID, 'thingspanel/community/runtime/' + dep))
    if current.get('TP_GATEWAY_RUNTIME_PROVIDER_ID', defaults['TP_GATEWAY_RUNTIME_PROVIDER_ID']) != defaults['TP_GATEWAY_RUNTIME_PROVIDER_ID']:
        raise RuntimeError('Gateway runtime provider does not match this deployment')
    reader_password = current.get('TP_NATIVE_READINGS_PASSWORD', defaults['TP_NATIVE_READINGS_PASSWORD'])
    defaults['TP_NATIVE_READINGS_DSN'] = 'postgresql://tp_native_readings:' + quote(reader_password, safe='') + '@postgres:5432/ThingsPanel?sslmode=disable'
    for name, role, database, _ in BUSINESS_ROLES:
        key = 'TP_' + name + '_PASSWORD'
        defaults[key] = deployment_secret(current, key)
        password = quote(current.get(key, defaults[key]), safe='')
        defaults['TP_' + name + '_DSN'] = f'postgresql://{role}:{password}@postgres:5432/{database}?sslmode=disable'
    simulator_password = current.get('TP_NATIVE_SIMULATOR_PASSWORD', defaults['TP_NATIVE_SIMULATOR_PASSWORD'])
    defaults['TP_NATIVE_SIMULATOR_DSN'] = 'postgresql://tp_native_simulator:' + quote(simulator_password, safe='') + '@postgres:5432/ThingsPanel?sslmode=disable'
    defaults['TP_MODBUS_DIRECT_ALLOWED_TARGETS'] = 'disabled'
    defaults['METADATA_CREDENTIAL_KEYRING_B64'] = base64.b64encode(
        json.dumps({'main': base64.b64encode(secrets.token_bytes(32)).decode()}).encode()).decode()
    if os.name == 'nt' and not (ROOT / '.tp-agent/state/state.json').exists():
        defaults['TP_AGENT_RUN_MOUNT'] = 'agent_run'
    for plugin in ('SMTP', 'UNIPUSH', 'WEBHOOK'):
        key = 'TP_NOTIFICATION_' + plugin + '_ADAPTER_TOKEN'
        defaults[key] = deployment_secret(current, key)
    defaults['METADATA_CREDENTIAL_ACTIVE_KEY_REF'] = 'main'
    for identifier, prefix, _ in MANAGED_PROTOCOLS.values():
        defaults[prefix + '_USER'] = 'tp-community-' + identifier.lower()
        defaults[prefix + '_PASSWORD'] = secrets.token_hex(32)
    accounts = [current.get(key, value) for key, value in defaults.items()
                if key in ('TP_MQTT_USER', 'TP_PROTOCOL_MQTT_USER') or
                key in {prefix + '_USER' for _, prefix, _ in MANAGED_PROTOCOLS.values()}]
    if len(set(accounts)) != len(accounts) or any(not account.strip() for account in accounts):
        raise RuntimeError('Platform and protocol MQTT accounts must be distinct and nonempty')
    notification_keys = ('TP_NOTIFICATION_SERVICE_TOKEN', 'TP_NOTIFICATION_READER_TOKEN')
    notification = {key: deployment_secret(current, key) for key in notification_keys}
    if len({secret_value(value, key, True) for key, value in notification.items()}) != len(notification):
        raise RuntimeError('Notification service and directory credentials must be distinct')
    defaults.update(notification)
    defaults.update(auth)
    defaults.update(integration)
    lines = text.splitlines()
    for key, value in defaults.items():
        if key not in current:
            lines.append(key + '=' + value)
            current[key] = value
        elif key in auth and current[key] != value:
            lines = [key + '=' + value if '=' in line and line.split('=', 1)[0].strip() == key else line for line in lines]
            current[key] = value
    updated = ('\n'.join(lines) + '\n').encode('utf-8')
    files = update_files()
    tokenfile = files.safe_target(CONFIG, 'broker/plugin-token')
    legacy_token = files.safe_target(CONFIG, 'plugin-token')
    token_source = tokenfile if files.file_info(tokenfile) is not None else legacy_token
    token = token_source.read_text(encoding='ascii').strip() if files.file_info(token_source) is not None else secrets.token_hex(32)
    if len(token) < 32 or any(ch.isspace() for ch in token):
        raise RuntimeError('Existing broker identity is invalid; preserve it for review')
    services_file = files.safe_target(CONFIG, 'broker/services.json')
    legacy_services = files.safe_target(CONFIG, 'services.json')
    services_source = services_file if files.file_info(services_file) is not None else legacy_services
    initial_services = json.loads(services_source.read_text(encoding='utf-8')) if files.file_info(services_source) is not None else [service(current, [])]
    if not isinstance(initial_services, list):
        raise RuntimeError('Existing broker services configuration is invalid; preserve it for review')
    owners_file = files.safe_target(CONFIG, 'broker/owner-tokens.json')
    legacy_owners = files.safe_target(CONFIG, 'owner-tokens.json')
    owners_source = owners_file if files.file_info(owners_file) is not None else legacy_owners
    owners = json.loads(owners_source.read_text(encoding='utf-8')) if files.file_info(owners_source) is not None else [
        {'token': token, 'broker_cell': current['TP_BROKER_CELL'], 'broker_instance': current['TP_BROKER_INSTANCE']}]
    matching = [item for item in owners if isinstance(item, dict) and item.get('token') == token] if isinstance(owners, list) else []
    if len(matching) != 1 or matching[0].get('broker_cell') != current['TP_BROKER_CELL'] or matching[0].get('broker_instance') != current['TP_BROKER_INSTANCE']:
        raise RuntimeError('Existing broker owner identity conflicts with configuration; preserve it for review')
    if updated != text.encode('utf-8'):
        write_configuration_file(envfile, updated, 0o600)
    else:
        envfile.chmod(0o600)
    token_owner = {'uid': 1883, 'gid': 1883} if os.name == 'posix' and os.geteuid() == 0 else files.file_info(tokenfile)
    write_configuration_file(tokenfile, token.encode('ascii'), 0o440, token_owner)
    save('owner-tokens.json', owners, True)
    # An empty initial scope only subscribes; it cannot issue unscoped commands.
    if files.file_info(services_file) is None:
        save('services.json', initial_services, True)
    if os.name == 'posix' and os.geteuid() == 0:
        # Both broker containers read files as UID/GID 1883. A private
        # installer umask must not prevent that group from traversing the mount.
        broker_dir = services_file.parent
        os.chown(broker_dir, 0, 1883)
        broker_dir.chmod(0o750)
    configure_broker_tls()
    configure_community_key()
    certificate = CONFIG / 'internal.crt'
    if not certificate.exists():
        command('openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '3650',
                '-subj', '/CN=frontend', '-addext', 'subjectAltName=DNS:frontend',
                '-keyout', str(CONFIG / 'internal.key'), '-out', str(certificate))
        (CONFIG / 'internal.key').chmod(0o600)
    system_ca = Path('/etc/ssl/certs/ca-certificates.crt')
    bundle = (system_ca.read_bytes() if system_ca.exists() else b'') + b'\n' + certificate.read_bytes()
    for name in ('notification-smtp', 'notification-unipush', 'notification-webhook', 'notification-dingtalk', 'notification-aliyunsms', 'notification-aliyunvoice', 'notification-wecom', 'notification-gateway'):
        identity = CONFIG / (name + '.pem')
        if not identity.exists():
            with tempfile.TemporaryDirectory(prefix='tp-notification-tls-') as temp:
                key, cert = Path(temp) / 'key.pem', Path(temp) / 'cert.pem'
                command('openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '3650',
                        '-subj', '/CN=' + name, '-addext', 'subjectAltName=DNS:' + name,
                        '-keyout', str(key), '-out', str(cert))
                files.durable_bytes(identity, cert.read_bytes() + key.read_bytes(), 0o600)
        public = command('openssl', 'x509', '-in', str(identity), '-outform', 'PEM')
        bundle += b'\n' + public.encode('ascii') + b'\n'
    (CONFIG / 'internal-ca.pem').write_bytes(bundle)
    configure_platform_owner(current)
    return current


def configure_platform_owner(env):
    config = {'databaseURL': 'postgresql://postgres:' + quote(env['TP_DATABASE_PASSWORD'], safe='') + '@postgres:5432/ThingsPanel?sslmode=disable',
              'expectedDatabase': 'ThingsPanel', 'schema': 'public',
              'messagesFile': '/run/config/platform-messages.yaml',
              'gatewayRedisURL': 'redis://:redis@redis:6379/1'}
    save('platform-owner.json', config)
    certificate = CONFIG / 'internal.crt'
    broker_ca = CONFIG / 'broker/owner.crt'
    write_configuration_file(CONFIG / 'reader-ca.pem', certificate.read_bytes() + b'\n' + broker_ca.read_bytes(), 0o644)


def provision_native_readings(env):
    password = env['TP_NATIVE_READINGS_PASSWORD']
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,256}', password):
        raise RuntimeError('Native readings password is invalid')
    grants = {'devices': 'id,tenant_id',
              'telemetry_current_datas': 'device_id,tenant_id,key,ts,number_v,bool_v,string_v',
              'telemetry_datas': 'device_id,tenant_id,key,ts,number_v,bool_v,string_v',
              'attribute_datas': 'id,device_id,tenant_id,key,ts,number_v,bool_v,string_v',
              'event_datas': 'id,tenant_id,device_id,identify,ts,data'}
    body = "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='tp_native_readings') THEN CREATE ROLE tp_native_readings LOGIN; END IF; END $$;\n"
    body += "DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='tp_native_readings' AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls)) OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname='tp_native_readings') THEN RAISE EXCEPTION 'Native reader role has unexpected privileges'; END IF; END $$;\n"
    body += "ALTER ROLE tp_native_readings PASSWORD '" + password + "'; GRANT CONNECT ON DATABASE \"ThingsPanel\" TO tp_native_readings; GRANT USAGE ON SCHEMA public TO tp_native_readings;\n"
    for table, columns in grants.items():
        body += 'GRANT SELECT (' + columns + ') ON public.' + table + ' TO tp_native_readings;\n'
    sql('ThingsPanel', body)


# The runtime locks rows during admission. PostgreSQL requires UPDATE on at
# least one column for SELECT FOR SHARE/UPDATE, even without a data change.
CONTROL_GRANTS = """
GRANT SELECT (id,tenant_id,state,deleted_at), UPDATE (id) ON public.device_id_reservations TO tp_native_control;
GRANT SELECT (id,tenant_id,status) ON public.users TO tp_native_control;
GRANT SELECT (ptype,v0,v1,v2) ON public.casbin_rule TO tp_native_control;
GRANT SELECT (id,tenant_id,is_enabled,activate_flag,parent_id,device_config_id,device_number,sub_device_addr,protocol,access_way,service_access_id), UPDATE (id) ON public.devices TO tp_native_control;
GRANT SELECT (id,tenant_id,device_type,device_template_id,protocol_type,protocol_config,additional_info,other_config), UPDATE (id) ON public.device_configs TO tp_native_control;
GRANT SELECT (id,direction,source_topic,target_topic,priority,data_identifier,device_config_id,enabled) ON public.device_topic_mappings TO tp_native_control;
GRANT SELECT (id,device_template_id,data_identifier,data_name,params,additional_info,tenant_id), UPDATE (id) ON public.device_model_commands TO tp_native_control;
GRANT SELECT (id,device_config_id,script_type,enable_flag,content), UPDATE (id) ON public.data_scripts TO tp_native_control;
GRANT SELECT (tenant_id,device_id,broker_cell,route_epoch,phase), UPDATE (route_epoch) ON public.broker_transport_bindings TO tp_native_control;
GRANT SELECT,INSERT,UPDATE (id) ON public.broker_command_requests TO tp_native_control;
GRANT INSERT ON public.command_set_logs TO tp_native_control;
GRANT SELECT,INSERT ON public.expected_admissions TO tp_native_control;
GRANT SELECT,INSERT,DELETE,UPDATE (id) ON public.expected_datas TO tp_native_control;
GRANT SELECT (tenant_id,device_id,expected_id),INSERT,DELETE ON public.broker_expected_context TO tp_native_control;
GRANT SELECT (tenant_id,device_id,id,state,last_error,intent,idempotency_key) ON public.broker_command_requests TO tp_native_readings;
GRANT SELECT (tenant_id,device_id,id,status,message,send_type) ON public.expected_datas TO tp_native_readings;
"""

COMMAND_RECEIPTS = """
GRANT SELECT (tenant_id,device_id,id,state,last_error,intent,idempotency_key,canonical_request,canonical_sha256,caller_id)
ON public.broker_command_requests TO tp_command_receipts;
"""

ALARM_RECEIPTS = """
CREATE OR REPLACE VIEW public.tp_alarm_notification_receipts WITH (security_barrier=true) AS
SELECT n.tenant_id, n.source_deployment_id, n.source_event_id, n.action_id,
       n.id AS notification_id, d.ordinal, n.intake_status, d.id AS delivery_id,
       d.dispatch_status, d.delivery_status,
       (coalesce((to_jsonb(d)->>'simulated')::boolean,false) OR coalesce(c.config->>'mode'='simulate',false)) AS simulated,
       coalesce(d.attempt_count,0)>0 AND EXISTS (
           SELECT FROM public.notification_receipt_inbox i
           WHERE (i.tenant_id,i.instance_id,i.delivery_id,i.provider_message_id) =
                 (d.tenant_id,d.instance_id,d.id,d.provider_message_id)
             AND i.processing_status='matched' AND i.receipt_status='delivered') AS matched
FROM public.notification_requests n
JOIN public.notification_idempotency k ON k.resource_id=n.id AND k.tenant_id=n.tenant_id
    AND k.request_digest=n.intent_digest AND k.idempotency_key=n.action_id
    AND k.operation='source' AND k.resource_type='notification'
LEFT JOIN public.notification_deliveries d ON d.request_id=n.id AND d.tenant_id=n.tenant_id
LEFT JOIN public.notification_instance_configs c ON (c.tenant_id,c.instance_id,c.config_version) =
    (d.tenant_id,d.instance_id,d.config_version)
WHERE n.source_id=n.source_event_id AND n.source_type='alarm';
REVOKE ALL ON public.tp_alarm_notification_receipts FROM PUBLIC;
GRANT SELECT ON public.tp_alarm_notification_receipts TO tp_alarm_receipts;
"""

BUSINESS_ROLES = (
    ('NATIVE_CONTROL', 'tp_native_control', 'ThingsPanel', CONTROL_GRANTS),
    ('COMMAND_RECEIPTS', 'tp_command_receipts', 'ThingsPanel', COMMAND_RECEIPTS),
    ('ALARM_RECEIPTS', 'tp_alarm_receipts', 'notification', ALARM_RECEIPTS),
)


def provision_business(env):
    for name, role, database, grants in BUSINESS_ROLES:
        password = env['TP_' + name + '_PASSWORD']
        if not re.fullmatch(r'[A-Za-z0-9_-]{32,256}', password):
            raise RuntimeError('Invalid credential for ' + role)
        sql(database, f"""
BEGIN;
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{role}') THEN
        CREATE ROLE {role} LOGIN;
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='{role}' AND
               (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls))
       OR EXISTS (SELECT FROM pg_auth_members WHERE member='{role}'::regrole) THEN
        RAISE EXCEPTION 'Unexpected privileges for {role}';
    END IF;
END $$;
ALTER ROLE {role} PASSWORD '{password}';
GRANT CONNECT ON DATABASE "{database}" TO {role};
GRANT USAGE ON SCHEMA public TO {role};
{grants}
COMMIT;
""")


def provision_native_simulator(env):
    password = env['TP_NATIVE_SIMULATOR_PASSWORD']
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,256}', password):
        raise RuntimeError('Native simulator password is invalid')
    body = "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='tp_native_simulator') THEN CREATE ROLE tp_native_simulator LOGIN; END IF; END $$;\n"
    body += "DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='tp_native_simulator' AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls)) OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname='tp_native_simulator') THEN RAISE EXCEPTION 'Native reader role has unexpected privileges'; END IF; END $$;\n"
    body += "ALTER ROLE tp_native_simulator PASSWORD '" + password + "'; GRANT CONNECT ON DATABASE \"ThingsPanel\" TO tp_native_simulator; GRANT USAGE ON SCHEMA public TO tp_native_simulator;\n"
    for table, columns in {'devices': 'id,tenant_id,voucher', 'users': 'id,tenant_id,status', 'casbin_rule': 'ptype,v0,v1,v2'}.items():
        body += 'GRANT SELECT (' + columns + ') ON public.' + table + ' TO tp_native_simulator;\n'
    sql('ThingsPanel', body)


def service(env, targets):
    publish = ['devices/command/+/+', 'gateway/command/+/+', 'devices/telemetry/control/+', 'gateway/telemetry/control/+',
               'devices/attributes/get/+', 'gateway/attributes/get/+', 'devices/attributes/set/+/+', 'gateway/attributes/set/+/+',
               'devices/attributes/response/+/+', 'gateway/attributes/response/+/+', 'devices/event/response/+/+', 'gateway/event/response/+/+'] if targets else []
    return {'username': env['TP_MQTT_USER'], 'password': env['TP_MQTT_PASSWORD'], 'broker_cell': env['TP_BROKER_CELL'], 'broker_instance': env['TP_BROKER_INSTANCE'],
            'allowed_client_ids': [env['TP_MQTT_CLIENT_ID'], 'tp-community-readiness'], 'allowed_device_ids': [item['id'] for item in targets],
            'allowed_tenant_ids': sorted({item['tenant_id'] for item in targets}),
            'principal': {'tenant_id': 'platform', 'device_id': 'community-backend', 'principal_kind': 'service'},
            'policy': {'publish': publish, 'subscribe': ['tp-internal/ingress/v1/#', 'tp-internal/state/v1/#'], 'max_payload': 1048576, 'max_qos': 1, 'retain_profile': 'live-ingress'},
            'policy_version': 'installer-v1', 'mapping_version': 'standard-v1'}


def scope_services(env, targets, plugins, managed):
    """Broker service identities for the given device scopes (pure; no I/O).

    The platform account issues commands to MQTT devices *and* to plugin (service
    access) devices: a command for a plugin device is published by the Broker owner
    on the plugin's prefixed topic, and the owner silently drops it when the device
    is not in the platform account's scope (T7b finding 3). The protocol account
    only ever covers plugin devices.
    """
    platform_scope, seen = [], set()
    managed_targets = [item for items in managed.values() for item in items]
    for item in list(targets) + list(plugins) + managed_targets:
        if item['id'] not in seen:
            seen.add(item['id'])
            platform_scope.append(item)
    plugin = service(env, [])
    plugin.update(username=env['TP_PROTOCOL_MQTT_USER'], password=env['TP_PROTOCOL_MQTT_PASSWORD'],
                  allowed_client_ids=[], allow_any_client_id=True, plugin_socket=True,
                  allowed_device_ids=[item['id'] for item in plugins],
                  allowed_tenant_ids=sorted({item['tenant_id'] for item in plugins}))
    plugin['principal']['device_id'] = 'community-protocols'
    plugin['policy']['subscribe'] = []
    services = [service(env, platform_scope), plugin]
    for plugin_id, devices in managed.items():
        identifier, prefix, client_id = MANAGED_PROTOCOLS[plugin_id]
        principal = service(env, [])
        principal.update(username=env[prefix + '_USER'], password=env[prefix + '_PASSWORD'],
                         allowed_client_ids=[client_id] if client_id else [],
                         allow_any_client_id=client_id is None, plugin_socket=True,
                         allowed_device_ids=[device['id'] for device in devices],
                         allowed_tenant_ids=sorted({device['tenant_id'] for device in devices}))
        principal['principal']['device_id'] = 'community-' + identifier.lower()
        principal['policy']['subscribe'] = []
        services.append(principal)
    return services


def query_managed_scopes():
    available = sql('ThingsPanel', """SELECT to_regclass('public.plugin_installations') IS NOT NULL
        AND to_regclass('public.plugin_runtime_identities') IS NOT NULL;""")
    if available != 't':
        return {}

    # Provision a live installation even with no devices so its MQTT client can
    # connect. For Modbus, registration follows health, so grants arrive on the
    # next reconciliation after the two managed protocol rows have been written.
    return json.loads(sql('ThingsPanel', """
        WITH live AS (
            SELECT i.plugin_id
            FROM plugin_installations i
            JOIN plugin_runtime_identities r ON r.plugin_instance = i.plugin_id
                AND r.tenant_id = i.tenant_id AND r.generation = i.generation
            WHERE i.tenant_id = '' AND i.desired = 'enabled'
                AND i.state IN ('installing', 'enabled')
                AND r.revoked_at IS NULL AND r.expires_at > CURRENT_TIMESTAMP
                AND ((i.plugin_id = 'http-adapter' AND r.service_identifier = 'HTTP')
                    OR (i.plugin_id = 'modbus' AND r.service_identifier = 'MODBUS'))
            GROUP BY i.plugin_id HAVING count(*) = 1
        ), eligible AS (
            SELECT d.id, d.tenant_id, d.parent_id, c.protocol_type, c.device_type, c.id AS config_id
            FROM devices d JOIN device_configs c ON c.id = d.device_config_id AND c.tenant_id = d.tenant_id
            WHERE d.is_enabled = 'enabled' AND d.activate_flag = 'active'
                AND NULLIF(btrim(d.service_access_id), '') IS NULL
        ), modbus AS (
            SELECT e.* FROM eligible e JOIN devices d ON d.id = e.id AND d.tenant_id = e.tenant_id
            WHERE e.protocol_type IN ('MODBUS_TCP', 'MODBUS_RTU')
                AND d.access_way IS DISTINCT FROM 'B'
                AND EXISTS (
                    SELECT 1 FROM service_plugins p WHERE p.service_identifier = e.protocol_type
                    AND p.service_type = 1 AND p.service_config::jsonb->>'managed_plugin_id' = 'modbus'
                )
                AND NOT EXISTS (
                    SELECT 1 FROM device_topic_mappings m
                    WHERE CAST(m.device_config_id AS text) = CAST(e.config_id AS text) AND m.enabled = TRUE
                )
        ), grants AS (
            SELECT 'http-adapter' AS plugin_id, id, tenant_id FROM eligible
                WHERE protocol_type = 'HTTP' AND device_type = '1'
            UNION ALL
            SELECT 'modbus', id, tenant_id FROM modbus WHERE device_type = '2' OR (device_type = '1' AND protocol_type = 'MODBUS_TCP')
            UNION ALL
            SELECT 'modbus', child.id, child.tenant_id FROM modbus child
                JOIN modbus gateway ON gateway.id = child.parent_id AND gateway.tenant_id = child.tenant_id
                    AND gateway.protocol_type = child.protocol_type AND gateway.device_type = '2'
                WHERE child.device_type = '3'
        )
        SELECT coalesce(json_object_agg(live.plugin_id, coalesce((
            SELECT json_agg(json_build_object('id', g.id, 'tenant_id', g.tenant_id) ORDER BY g.id)
            FROM grants g WHERE g.plugin_id = live.plugin_id
        ), '[]'::json)), '{}'::json) FROM live;
    """))


def query_scopes():
    targets = json.loads(sql('ThingsPanel', "SELECT coalesce(json_agg(t),'[]') FROM (SELECT d.id,d.tenant_id FROM devices d LEFT JOIN device_configs c ON c.id=d.device_config_id AND c.tenant_id=d.tenant_id WHERE d.is_enabled='enabled' AND d.activate_flag='active' AND (d.parent_id IS NULL OR d.parent_id='') AND (d.service_access_id IS NULL OR d.service_access_id='') AND coalesce(d.access_way,'A')<>'B' AND coalesce(c.protocol_type,'MQTT') IN ('MQTT','') ORDER BY d.id)t;"))
    if len(targets) > 256: raise RuntimeError('Broker service target scope exceeds 256; provision separate reviewed service identities')
    plugins = json.loads(sql('ThingsPanel', "SELECT coalesce(json_agg(t),'[]') FROM (SELECT d.id,d.tenant_id FROM devices d LEFT JOIN device_configs c ON c.id=d.device_config_id AND c.tenant_id=d.tenant_id WHERE d.is_enabled='enabled' AND d.activate_flag='active' AND ((d.service_access_id IS NOT NULL AND d.service_access_id<>'') OR (c.protocol_type IS NOT NULL AND c.protocol_type NOT IN ('MQTT',''))) ORDER BY d.id)t;"))
    if len(plugins) > 256: raise RuntimeError('Protocol plugin scope exceeds 256 devices')
    managed = query_managed_scopes()
    if any(len(devices) > 256 for devices in managed.values()):
        raise RuntimeError('Managed protocol plugin scope exceeds 256 devices')
    return targets, plugins, managed


def refresh(env):
    targets, plugins, managed = query_scopes()
    save('services.json', scope_services(env, targets, plugins, managed), True)
    print('MQTT command allowlist refreshed for ' + str(len(targets)) + ' devices and ' + str(len(plugins)) + ' plugin devices; restart broker-owner and mosquitto to load it.')


def current_services():
    files = update_files()
    path = files.safe_target(CONFIG, 'broker/services.json')
    if files.file_info(path) is None:
        path = files.safe_target(CONFIG, 'services.json')
    return json.loads(path.read_text(encoding='utf-8')) if files.file_info(path) is not None else None


def sync_scope(env, restart=None):
    """Refresh the Broker device scope; only when it changed, restart broker-owner and then mosquitto.

    mosquitto shares broker-owner's network namespace, so the order is fixed:
    owner first (it reads services.json at start), mosquitto second. Returns True when something changed.
    """
    restart = restart or (lambda service_name: (
        command('docker', 'compose', 'up', '-d', '--no-deps', '--force-recreate', service_name)
        if service_name == 'mosquitto' else command('docker', 'compose', 'restart', service_name)))
    files = update_files()
    state = ROOT / '.thingspanel-update'
    files.private_directory(state)
    # Serialize the full compare/write/restart/ack sequence with installer
    # activation and other scope workers. The watcher retries a busy lock.
    with files.update_lock(state):
        if (state / 'journal.json').exists():
            record = files.Transaction(ROOT).load()
            if not record or record['phase'] not in ('complete', 'recovered'):
                raise RuntimeError('Scope refresh requires a completed installer operation')
        targets, plugins, managed = query_scopes()
        wanted = scope_services(env, targets, plugins, managed)
        current = current_services()
        changed = current != wanted
        fingerprint = hashlib.sha256(json.dumps(wanted, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        pending = read_scope_restart_pending(files)
        if not changed and pending is None:
            print('Broker device scope unchanged (' + str(len(targets)) + ' devices, ' + str(len(plugins)) + ' plugin devices).')
            return False

        if changed or pending != fingerprint:
            # Record intent before changing services.json. A process crash or
            # partial Docker restart leaves this marker for the next watcher pass.
            write_scope_restart_pending(files, fingerprint)
        if changed:
            save('services.json', wanted, True, lock_held=True)
            print('Broker device scope changed (' + str(len(targets)) + ' devices, ' + str(len(plugins)) + ' plugin devices); restarting broker-owner, then mosquitto.', flush=True)
        else:
            print('Retrying pending Broker scope restarts.', flush=True)
        for name in ('broker-owner', 'mosquitto'):
            restart(name)
        clear_scope_restart_pending(files)
        return changed


def read_scope_restart_pending(files=None):
    files = files or update_files()
    path = files.safe_target(ROOT, 'config/native/broker/.scope-sync-restart.json')
    if files.file_info(path) is None:
        return None
    value = json.loads(path.read_text(encoding='utf-8'))
    fingerprint = value.get('sha256') if isinstance(value, dict) else None
    if not isinstance(fingerprint, str) or re.fullmatch(r'[0-9a-f]{64}', fingerprint) is None:
        raise RuntimeError('Invalid pending Broker scope restart record')
    return fingerprint


def write_scope_restart_pending(files, fingerprint):
    path = files.safe_target(ROOT, 'config/native/broker/.scope-sync-restart.json')
    files.durable_bytes(path,
                        (json.dumps({'sha256': fingerprint}, sort_keys=True) + '\n').encode(), 0o600)


def clear_scope_restart_pending(files):
    path = files.safe_target(ROOT, 'config/native/broker/.scope-sync-restart.json')
    if files.file_info(path) is None:
        return
    path.unlink()
    files.fsync_directory(path.parent)


def bootstrap():
    """Apply SQL shipped in the selected backend image; never reinitialize data."""
    command('docker', 'compose', 'up', '-d', '--wait', '--wait-timeout', '120', 'postgres', 'redis')
    with tempfile.TemporaryDirectory(prefix='tp-installer-') as temp:
        stage = Path(temp)
        image = command('docker', 'compose', 'config', '--format', 'json')
        image = json.loads(image)['services']['backend']['image']
        version = command('docker', 'run', '--rm', '--entrypoint', '/go/src/app/ThingsPanel-Go', image, '--version')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,127}', version):
            raise RuntimeError('Backend image returned invalid version metadata')
        container = command('docker', 'create', '--entrypoint', '/bin/true', image)
        try:
            markers = image_markers(container)
            for source, target in [('sql', 'community'), ('encore-api/automation/migrations', 'automation'),
                                   ('encore-api/devicemetadata/migrations', 'device_metadata'),
                                   ('encore-api/l3-core/notification/migrations', 'notification'), ('pkg/global/global.go', 'global.go'), ('configs/messages.yaml', 'platform-messages.yaml'),
                                   ('encore-api/l3-core/connectorcatalog/migrations', 'connector_runtime')]:
                try:
                    command('docker', 'cp', container + ':/go/src/app/' + source, str(stage / target))
                except RuntimeError as error:
                    raise RuntimeError('Could not copy /go/src/app/' + source + ' from backend image ' + image) from error
        finally:
            command('docker', 'rm', container)
        write_configuration_file(CONFIG / 'platform-messages.yaml', (stage / 'platform-messages.yaml').read_bytes(), 0o600)
        target_version = int(re.search(r'VERSION_NUMBER\s*=\s*(\d+)', (stage / 'global.go').read_text()).group(1))
        # CasbinInit runs before CheckVersion in the backend and creates this adapter table.
        sql('ThingsPanel', 'CREATE TABLE IF NOT EXISTS casbin_rule(id bigserial PRIMARY KEY,ptype varchar(100),v0 varchar(100),v1 varchar(100),v2 varchar(100),v3 varchar(100),v4 varchar(100),v5 varchar(100));')
        # Match the application's own sys_version protocol; 1.sql only runs on a new database.
        sql('ThingsPanel', "CREATE TABLE IF NOT EXISTS sys_version(version_number INT NOT NULL DEFAULT 0 PRIMARY KEY,version varchar(255) NOT NULL); INSERT INTO sys_version SELECT 0,'0.0.0' WHERE NOT EXISTS(SELECT 1 FROM sys_version);")
        current = int(sql('ThingsPanel', 'SELECT version_number FROM sys_version'))
        if current > target_version: raise RuntimeError('Installed database is newer than selected backend image')
        for number in range(current + 1, target_version + 1):
            content = (stage / 'community' / (str(number) + '.sql')).read_text()
            sql('ThingsPanel', "BEGIN; SET LOCAL lock_timeout='30s';\n" + content + "\nUPDATE sys_version SET version_number=" + str(number) + ",version='" + version + "'; COMMIT;")
        # Schema files newer than sys_version's VERSION_NUMBER that the backend does not apply by itself at startup.
        # Idempotent (CREATE ... IF NOT EXISTS) and checksum-recorded. Old image: skip + log. New image missing it: fail.
        apply_migrations('ThingsPanel', EXTRA_COMMUNITY_COMPONENT, required_extra_sql(stage / 'community', markers, image))
        apply_migrations('ThingsPanel', 'broker', sorted((stage / 'community/broker').glob('[0-9]*.sql'), key=lambda p: int(p.name.split('_')[0])))
        # Older backend images do not ship native admission or receipt support.
        admission_schema = stage / 'community/broker/expected_admissions.sql'
        supports_control = admission_schema.is_file()
        if supports_control:
            # Native control grants reference the permanent identity fence before
            # backend startup normally applies its embedded component migration.
            # Use the exact migration shipped in this same image, never a stub
            # table or a weaker fence. Keep the old-image path unchanged.
            prepare_control_schema(stage / 'community', admission_schema)
        for database in ['device_metadata', 'automation', 'notification', 'connector_runtime']:
            if sql('postgres', "SELECT count(*) FROM pg_database WHERE datname='" + database + "'") == '0':
                sql('postgres', 'CREATE DATABASE "' + database + '"')
            sql(database, 'CREATE EXTENSION IF NOT EXISTS pgcrypto')
            paths = sorted((stage / database).glob('*.up.sql'), key=lambda p: int(p.name.split('_')[0]))
            if sql(database, "SELECT to_regclass('public.schema_migrations') IS NOT NULL") == 't':
                if sql(database, 'SELECT count(*) FROM schema_migrations WHERE dirty=true') != '0':
                    raise RuntimeError('Native database has an unfinished migration: ' + database)
                installed = int(sql(database, 'SELECT coalesce(max(version),0) FROM schema_migrations'))
                if installed > max(int(p.name.split('_')[0]) for p in paths):
                    raise RuntimeError('Native database is newer than selected image: ' + database)
            apply_migrations(database, database, paths)
            sql(database, 'CREATE TABLE IF NOT EXISTS schema_migrations(version bigint PRIMARY KEY,dirty boolean NOT NULL); DELETE FROM schema_migrations; INSERT INTO schema_migrations VALUES(' + str(max(int(p.name.split('_')[0]) for p in paths)) + ',false);')
    env = dict(line.split('=', 1) for line in (ROOT / '.env').read_text().splitlines() if '=' in line and not line.startswith('#'))
    provision_native_readings(env)
    provision_native_simulator(env)
    if supports_control:
        provision_business(env)
    print('Community, Broker and native database migrations are ready.')


def prepare_control_schema(community, admission_schema):
    identity_schema = community / '31.sql'
    if not identity_schema.is_file():
        raise RuntimeError('Native control requires backend image sql/31.sql; refusing to continue.')
    apply_migrations('ThingsPanel', EXTRA_COMMUNITY_COMPONENT, [identity_schema])
    sql('ThingsPanel', admission_schema.read_text(encoding='utf-8'))


def apply_migrations(database, component, paths):
    sql(database, 'CREATE TABLE IF NOT EXISTS installer_migrations(component text NOT NULL,version int NOT NULL,checksum text NOT NULL,PRIMARY KEY(component,version))')
    for path in paths:
        number = int(re.match(r'\d+', path.name).group())
        content = path.read_text().replace('\r\n', '\n')
        checksum = hashlib.sha256(content.encode()).hexdigest()
        recorded = sql(database, "SELECT checksum FROM installer_migrations WHERE component='" + component + "' AND version=" + str(number))
        if recorded:
            if recorded != checksum: raise RuntimeError('Migration checksum mismatch: ' + component + '/' + path.name)
            continue
        # A pre-existing native database without this installer's ledger needs its native version respected.
        if component not in ('broker', EXTRA_COMMUNITY_COMPONENT) and sql(database, "SELECT to_regclass('public.schema_migrations') IS NOT NULL") == 't':
            native_version = sql(database, 'SELECT coalesce(max(version),0) FROM schema_migrations WHERE dirty=false')
            if int(native_version) >= number:
                sql(database, "INSERT INTO installer_migrations VALUES('" + component + "'," + str(number) + ",'" + checksum + "')")
                continue
        sql(database, "BEGIN; SET LOCAL lock_timeout='30s';\n" + content + "\nINSERT INTO installer_migrations VALUES('" + component + "'," + str(number) + ",'" + checksum + "'); COMMIT;")


def verify():
    rendered = json.loads(command('docker', 'compose', 'config', '--format', 'json'))
    published = {row['target']: int(row['published']) for row in rendered['services']['frontend']['ports']}
    endpoints = [
        ('/api/v1/sys_version', 200),
        ('/automation-core/v1/health', 200),
        ('/api/v2/notification-groups', 401),
        ('/api/v2/devices', 401),
        ('/api/v2/device-access-templates', 401),
        ('/api/v2/device-groups', 401),
        ('/api/v2/device-group-tree', 401),
    ]
    last_error = ''
    for attempt in range(60):
        try:
            for path, expected in endpoints:
                try:
                    with urllib.request.urlopen('http://127.0.0.1:' + str(published[8080]) + path, timeout=4) as response:
                        status = response.status
                        if status != expected: raise RuntimeError(path + ': HTTP ' + str(status))
                        json.load(response)
                except urllib.error.HTTPError as error:
                    status = error.code
                    if status != expected: raise RuntimeError(path + ': HTTP ' + str(status))
                    json.loads(error.read())
                if status != expected: raise RuntimeError('Endpoint not ready')
            rows = [json.loads(line) for line in command('docker', 'compose', 'ps', '--all', '--format', 'json').splitlines()]
            if len(rows) == 1 and isinstance(rows[0], list): rows = rows[0]
            if any(row.get('State') != 'running' for row in rows): raise RuntimeError('Container not running')
            # Ingress remains available before the administrator installs a plugin.
            for target in (19090, 1502):
                with socket.create_connection(('127.0.0.1', published[target]), timeout=2):
                    pass
            command('docker', 'compose', 'exec', '-T', 'automation-scheduler', 'test', '-f', '/tmp/last-tick-ok')
            expected_plugins = ["thingspanel.smtp", "thingspanel.unipush"]
            if "notification-webhook" in rendered["services"]:
                expected_plugins.append("thingspanel.legacywebhook")
            ids = ", ".join("'" + value + "'" for value in expected_plugins)
            plugins = sql('notification', "SELECT count(DISTINCT plugin_id) FROM notification_plugin_registrations "
                          "WHERE plugin_id IN (" + ids + ")")
            if plugins != str(len(expected_plugins)):
                raise RuntimeError('Default notification plugins are not registered yet')
            print('Web API, native API, notification auth and scheduler are ready.')
            return
        except (RuntimeError, ValueError, OSError) as error:
            last_error = str(error)
            time.sleep(2)
    raise RuntimeError('Installation verification failed: ' + last_error + '; inspect docker compose logs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--refresh-devices', action='store_true')
    parser.add_argument('--sync-scope', action='store_true', help='refresh the Broker device scope and restart broker-owner, mosquitto only if it changed')
    parser.add_argument('--bootstrap', action='store_true')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--pull', action='store_true')
    args = parser.parse_args()
    # A fresh install has no generated secrets yet, so required Compose
    # interpolation cannot run until configure() has created the .env file.
    check_thingsvis_database(uninterpolated=True)
    if args.sync_scope:
        if any((args.pull, args.bootstrap, args.refresh_devices, args.verify)):
            parser.error('--sync-scope must run independently')
        # Scope reconciliation consumes existing credentials. TLS and other
        # installer-owned configuration must only be written during activation.
        env_text = (ROOT / '.env').read_text(encoding='utf-8')
        env = dict(line.split('=', 1) for line in env_text.splitlines()
                   if '=' in line and not line.startswith('#'))
        sync_scope(env)
        raise SystemExit(0)
    env = configure()
    check_thingsvis_database()
    if args.pull: update_files().pull_service_images(ROOT)
    if args.bootstrap: bootstrap()
    if args.refresh_devices: refresh(env)
    if args.verify: verify()
    print('Native service configuration prepared. Credentials remain in local .env and config/native/.')
