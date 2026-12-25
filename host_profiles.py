"""Product support for verified host-managed installations. No storage or network I/O."""
from hashlib import sha256
import re

PRODUCT = "Code-Stack"
VERSION = "0.0.3.4-dev"
SOURCE = "b125b99f7327752d0e71faa945ce1993cad9b6fd"
ENTRY = "stack"
OPERATION = "review"
OUTPUTS = {"REPORT.md", "receipt.json", "code-stack.json"}


def supported_operation(identity, *, mode, instance, target, home, default_ref=None):
    """Compare a manifest with independently observed values before using the product.

    For local state pass the identity extended with its enclosing instance ID.
    The host independently verifies package bytes, authority, state and freshness.
    """
    if mode not in ("dedicated", "default", "local") or not instance:
        raise ValueError("Unknown home or missing instance")
    expected = dict(product=PRODUCT, entry=ENTRY, version=VERSION, source=SOURCE,
                    instance=instance, mode=mode)
    if mode == "local":
        if not target or home != f".bnai/instances/{ENTRY}.json":
            raise ValueError("Wrong local project or state path")
        expected.update(project=target)
    else:
        repository_id, repository, target_ref, commit = target
        installation_ref, path = home
        if (type(repository_id) is not int or repository_id <= 0 or not repository
                or not re.fullmatch(r"[0-9a-f]{40}", commit)
                or not target_ref.startswith("refs/heads/") or path != f"agents/{PRODUCT}/"):
            raise ValueError("Incomplete GitHub binding")
        if mode == "dedicated":
            if installation_ref != f"refs/heads/{PRODUCT}" or installation_ref == target_ref:
                raise ValueError("Dedicated home must be separate")
        elif not default_ref or installation_ref != default_ref or target_ref != default_ref:
            raise ValueError("Default branch changed")
        expected.update(schema=1, repository_id=repository_id, repository=repository,
                        target_ref=target_ref, target_commit=commit, ref=installation_ref,
                        path=path, operation=OPERATION)
    for key, value in expected.items():
        if identity.get(key) != value or type(identity[key]) is not type(value):
            raise ValueError(f"Installation mismatch: {key}")
    if mode == "local":
        if "review_source" not in identity:
            return "inventory"
        if not re.fullmatch(r"[a-f0-9]{40}", identity["review_source"]):
            raise ValueError("Missing folder engine pin")
    return OPERATION


def verify_outputs(identity, files):
    """Verify the complete GitHub result set against a trusted installation."""
    hashes = {name: sha256(data).hexdigest() for name, data in files.items()}
    if set(files) != OUTPUTS or hashes != identity.get("outputs"):
        raise ValueError("Missing or changed product result")
