"""CI only. Exercise the pinned migration in a fresh disposable PostgreSQL 14 service."""
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys

spec = importlib.util.spec_from_file_location(
    'voucher_updater', Path(__file__).resolve().parents[1] / 'config/native/update.py')
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


def check(container):
    if os.environ.get('GITHUB_ACTIONS') != 'true' or not re.fullmatch('[a-f0-9]{64}', container):
        raise RuntimeError('This fixture requires an isolated GitHub Actions PostgreSQL service')

    def sql(statement):
        raw = statement if isinstance(statement, bytes) else statement.encode()
        return subprocess.check_output(
            ['docker', 'exec', '-i', container, 'psql', '-X', '-qAt', '-U', 'postgres', '-d', 'voucher_fixture',
             '-v', 'ON_ERROR_STOP=1'], input=raw).decode().strip()

    def apply_twice():
        sql(update.VOUCHER_148_SQL)
        sql(update.VOUCHER_148_SQL)

    apply_twice()
    sql("""CREATE SCHEMA unrelated;
        CREATE TABLE unrelated.service_access (voucher varchar(999));
        CREATE TABLE public.service_access (id int PRIMARY KEY, keep varchar(999) NOT NULL);
        INSERT INTO public.service_access VALUES(1,'原值');""")
    apply_twice()
    describe = """SELECT table_schema || '.' || column_name || ':' || data_type || ':' ||
                  coalesce(character_maximum_length::text, '') FROM information_schema.columns
                  WHERE table_name='service_access' AND column_name IN ('voucher','keep')
                  ORDER BY table_schema,column_name"""
    sql("""ALTER TABLE public.service_access ADD COLUMN voucher varchar(999);
        UPDATE public.service_access SET voucher=repeat('证',999);
        INSERT INTO public.service_access VALUES(2,'空',NULL),(3,'空串',''),(4,'空格','  sample  ');""")
    rows = 'SELECT json_agg(t ORDER BY id) FROM public.service_access t'
    before = sql(rows)
    apply_twice()
    assert sql(rows) == before
    assert sql(describe).splitlines() == ['public.keep:character varying:999', 'public.voucher:text:',
                                        'unrelated.voucher:character varying:999']
    sql("INSERT INTO public.service_access VALUES(5,'证书',repeat('A',16384))")
    assert sql('SELECT length(voucher) FROM public.service_access WHERE id=5') == '16384'
    apply_twice()
    for kind in ('varchar(998)', 'varchar(1000)', 'varchar', 'char(999)', 'text'):
        sql('CREATE TABLE public.sample (voucher ' + kind + ');'
            'ALTER TABLE public.service_access RENAME TO retained;'
            'ALTER TABLE public.sample RENAME TO service_access;')
        expected = sql(describe)
        apply_twice()
        assert sql(describe) == expected
        sql('DROP TABLE public.service_access; ALTER TABLE public.retained RENAME TO service_access;')
    assert sql('SELECT length(voucher) FROM public.service_access WHERE id=5') == '16384'
    print('PostgreSQL compatibility checks passed')


if __name__ == '__main__':
    check(sys.argv[1])
