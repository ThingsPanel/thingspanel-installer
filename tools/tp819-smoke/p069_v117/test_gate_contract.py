"""Offline checks of exact gate functions, without importing hosted-only runner."""
import ast
import pathlib
import unittest

TREE = ast.parse(pathlib.Path(__file__).with_name("acceptance.py").read_text())
FUNCS = ("registered_probe", "page_for_access", "assert_unbound_probe")
NODES = [next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name) for name in FUNCS]
CODE = compile(ast.fix_missing_locations(ast.Module(body=NODES, type_ignores=[])), "<exact-test-gate>", "exec")


class GateContract(unittest.TestCase):
    def setup_gate(self, original_list, probe_page, access_rows):
        calls = []
        def api(method, path, token, query):
            assert method == "GET" and token == "tenant-user"
            calls.append((path, query))
            if path == "/api/v1/service/access/list":
                assert query == {"service_plugin_id":"plugin","page":1,"page_size":10}
                return {"list":access_rows}
            assert path == "/api/v1/device"
            assert query["page"] == 1 and query["page_size"] == 10
            return original_list if query["service_access_id"] == "original" else probe_page
        scope = dict(api=api, tenant="tenant-user", info={"access_id":"original","voucher":"old"}, plugin_id="plugin", probe_id="probe", voucher="fresh", device="owner")
        exec(CODE, scope)
        return scope, calls

    def test_positive_and_delete_readback(self):
        original={"id":"original","voucher":"old","service_plugin_id":"plugin","tenant_id":"tenant"}
        probe={"id":"probe","voucher":"fresh","service_plugin_id":"plugin","tenant_id":"tenant"}
        scope, calls=self.setup_gate({"total":1,"list":[{"id":"owner"}]}, {"total":0,"list":[]}, [original,probe])
        self.assertTrue(scope["registered_probe"]())
        scope["assert_unbound_probe"]()
        self.assertEqual([p for p,_ in calls], ["/api/v1/service/access/list","/api/v1/device","/api/v1/device"])
        scope,_=self.setup_gate({"total":1,"list":[{"id":"owner"}]}, {"total":0,"list":None}, [original])
        self.assertFalse(scope["registered_probe"]())
        scope["assert_unbound_probe"]()

    def test_fail_closed_wrong_or_hidden_metadata(self):
        original={"id":"original","voucher":"old","service_plugin_id":"plugin","tenant_id":"tenant"}
        probe={"id":"probe","voucher":"fresh","service_plugin_id":"plugin","tenant_id":"tenant"}
        for patch in ({"voucher":"redacted"},{"tenant_id":"foreign"},{"service_plugin_id":"other"},{"tenant_id":None}):
            scope,_=self.setup_gate({}, {}, [original,{**probe, **patch}])
            with self.assertRaises(AssertionError): scope["registered_probe"]()
        scope,_=self.setup_gate({}, {}, [{**original,"voucher":"wrong"},probe])
        with self.assertRaises(AssertionError): scope["registered_probe"]()

    def test_fail_closed_wrong_device_list_or_filter(self):
        positive={"total":1,"list":[{"id":"owner"}]}
        for bad_positive, bad_probe in (
            ({"total":0,"list":[]},{"total":0,"list":[]}),
            ({"total":1,"list":[{"id":"other"}]},{"total":0,"list":[]}),
            (positive,{"total":1,"list":[{"id":"owner"}]}),
            (positive,{"total":0}),
            (positive,[]),
        ):
            scope,_=self.setup_gate(bad_positive, bad_probe, [])
            with self.assertRaises((AssertionError,TypeError,KeyError)): scope["assert_unbound_probe"]()

if __name__=="__main__": unittest.main()
