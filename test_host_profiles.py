"""Host contract regression checks. Run with python -B test_host_profiles.py."""
from hashlib import sha256
import unittest

import host_profiles as product


class Profiles(unittest.TestCase):
    def test_local(self):
        home = f".bnai/instances/{product.ENTRY}.json"
        identity = dict(product=product.PRODUCT, source=product.SOURCE, version=product.VERSION,
                        entry=product.ENTRY, mode="local", project="P", instance="A")
        arguments = dict(mode="local", instance="A", target="P", home=home)
        self.assertEqual(product.supported_operation(identity, **arguments), "inventory")
        full = dict(identity, review_source="b"*40)
        self.assertEqual(product.supported_operation(full, **arguments), "review")
        for field in identity:
            with self.subTest(field=field), self.assertRaises(ValueError):
                product.supported_operation(dict(identity, **{field: "wrong"}), **arguments)
        with self.assertRaises(ValueError):
            product.supported_operation(identity, **dict(arguments, home="../escape"))

    def test_github(self):
        trunk = "refs/heads/trunk"
        for mode in ("default", "dedicated"):
            branch = trunk if mode == "default" else "refs/heads/" + product.PRODUCT
            path = "agents/" + product.PRODUCT + "/"
            identity = dict(schema=1, product=product.PRODUCT, source=product.SOURCE,
                            version=product.VERSION, entry=product.ENTRY, instance="A",
                            repository_id=42, repository="sample/demo", mode=mode, ref=branch,
                            path=path, target_ref=trunk, target_commit="a"*40,
                            operation=product.OPERATION)
            args = dict(mode=mode, instance="A", target=(42, "sample/demo", trunk, "a"*40),
                        home=(branch, path), default_ref=trunk)
            self.assertEqual(product.supported_operation(identity, **args), product.OPERATION)
            with self.assertRaises(ValueError):
                product.supported_operation({}, **args)
            with self.assertRaises(ValueError):
                product.supported_operation(dict(identity, target_commit="b"*40), **args)
            if mode == "default":
                with self.assertRaises(ValueError):
                    product.supported_operation(identity, **dict(args, default_ref="refs/heads/new"))
            files = {name: b"fixture" for name in product.OUTPUTS}
            identity["outputs"] = {name: sha256(data).hexdigest() for name, data in files.items()}
            product.verify_outputs(identity, files)
            files.popitem()
            with self.assertRaises(ValueError):
                product.verify_outputs(identity, files)


if __name__ == "__main__":
    unittest.main()
