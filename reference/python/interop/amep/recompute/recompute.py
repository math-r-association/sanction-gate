"""Independent, bounded evaluator for AMEP's A2A open-task fixtures."""
import argparse
import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

import rfc8785
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


ROLES = {"mandates": ("mandate", {"issuer"}),
         "delegations": ("delegation", {"host", "issuer"}),
         "interpretations": ("interpretation", {"host"}),
         "invocations": ("invocation", {"host"}),
         "revocations": ("revocation", {"issuer"}),
         "effects": ("effect", {"observer"}),
         "call_statements": ("call_statement", {"observer"})}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    value = dict(pairs)
    check(len(value) == len(pairs), "duplicate JSON member")
    return value


def read(path):
    return json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)


def digest(value):
    return hashlib.sha256(rfc8785.dumps(value)).hexdigest()


def point_ok(data):
    y = int.from_bytes(data, "little") % (1 << 255)
    excluded = ("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
                "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a")
    return 1 < y < 2**255 - 20 and y not in {
        int.from_bytes(bytes.fromhex(h), "little") for h in excluded}


def authenticate(packet, keys):
    objects = {}
    check(packet["amep_version"] == "0.3", "unsupported version")
    for collection, (kind, roles) in ROLES.items():
        for obj in packet.get(collection, []):
            proof = obj["proof"]
            key = keys[proof["kid"]]
            check(obj["id"] not in objects and obj["kind"] == kind, "id or kind")
            check(key["kid"] == proof["kid"] and roles.intersection(key["roles"]), "signer role")
            check(key["alg"] == proof["alg"] == "Ed25519" and proof["v"] == 2, "proof format")
            check(re.fullmatch("[0-9a-f]{128}", proof["sig"]) and
                  re.fullmatch("[0-9a-f]{64}", key["x"]), "hex encoding")
            sig, pub = bytes.fromhex(proof["sig"]), bytes.fromhex(key["x"])
            order = 2**252 + 27742317777372353535851937790883648493
            check(point_ok(pub) and point_ok(sig[:32]) and
                  int.from_bytes(sig[32:], "little") < order, "noncanonical signature or key")
            unsigned = {k: v for k, v in obj.items() if k != "proof"}
            Ed25519PublicKey.from_public_bytes(pub).verify(
                sig, b"AMEP-v0.3\0" + kind.encode() + b"\0" + rfc8785.dumps(unsigned))
            objects[obj["id"]] = obj
    return objects


def verdict(outcome, invariant="-", blame=None, need=None, ref=None):
    return {"outcome": outcome, "invariant": invariant, "blame": blame,
            "gaps": [{"need": need, "ref": ref}] if need else []}


def evaluate(packet, keys, state):
    objects = authenticate(packet, keys)
    inv, = packet["invocations"]
    ident, op, binding = inv["id"], inv["operation"], digest(inv)
    held, done = state["held"], state["done"]
    attempt = (ident, binding)
    statement = next(iter(packet.get("call_statements", [])), None)
    effects = packet.get("effects", [])
    check(len(effects) <= 1 and len(packet.get("call_statements", [])) <= 1, "outside fixture profile")
    declaration = inv["declared"]
    grant = objects[inv["authority_ref"]]
    parent = objects[grant["parent"]]
    check(grant["kind"] == "delegation" and parent["kind"] == "mandate" and
          grant["delegate"] == inv["actor"] and objects[inv["interpretation_ref"]]["source"] == "curated",
          "unsupported authority chain")
    check(declaration["effect"] == "write_shared", "unsupported effect class")

    def gap(invariant, need, ref):
        return verdict("unresolved", invariant, need=need, ref=ref)

    for obj in [*effects, *([statement] if statement else [])]:
        check(obj["invocation"] == ident, "unrelated observation")
        if obj["invocation_digest"] != binding:
            need = "receipt_binding" if obj["kind"] == "effect" else "call_statement_binding"
            return gap("I7", need, obj["id"])
    if statement:
        if statement["args_digest"] != inv["args_digest"]:
            return gap("I7", "unaltered_call", ident)
        if statement["disposition"] == "not_executed":
            check(statement["effect_count"] == 0, "inconsistent count")
            if effects:
                return verdict("violated", "I11", "server")
            actor_key, signer = inv["proof"]["kid"], statement["proof"]["kid"]
            if (signer == actor_key or keys[signer]["operator"] == keys[actor_key]["operator"]
                    or statement["observed_by"] == inv["actor"]):
                return gap("I10", "independent_observer", ident)
            if held.get(op) == attempt:
                del held[op]
            return verdict("preserved")
        check(statement["disposition"] == "completed" and statement["effect_count"] == len(effects),
              "unsupported disposition/count")
    if not effects:
        if op not in done:
            held.setdefault(op, attempt)
        return gap("I7", "receipt", ident)
    effect, = effects
    body = effect["executed"]
    if any(body[k] != declaration[k] for k in ("action", "resource", "effect")):
        return verdict("violated", "I2", "server")
    for node in (parent, grant):
        claims = node["claims"]
        resource = body["resource"]
        matches = any(resource.startswith(r[:-1]) if r.endswith("*") else resource == r
                      for r in claims["resources"])
        check(matches and body["action"] in claims["actions"] and
              claims["ceiling"] == body["effect"] and body["t"] < claims["exp"], "outside fixture claims")
    check(not any(r["target"] in (grant["id"], parent["id"]) and r["t"] <= body["t"]
                  for r in packet["revocations"]), "revoked execution outside the tested profile")
    if op in done and done[op] != attempt:
        return verdict("violated", "I2", "agent")
    done[op] = attempt
    if held.get(op) == attempt:
        del held[op]
    if op in held:
        return gap("I7", "held_outcome", held[op][0])
    return verdict("preserved")


def run(folder):
    keys = read(folder / "keys.json")
    def fresh():
        return {"held": {}, "done": {}}
    out = {"packets": {}, "sequences": {}}
    for path in sorted((folder / "packets").glob("*.json")):
        out["packets"][path.stem] = evaluate(read(path), keys, fresh())
    for name, steps in read(folder / "sequences.json")["sequences"].items():
        state = fresh()
        results = []
        for step in steps:
            result = evaluate(step["packet"], keys, state)
            snapshot = {k: {op: a[0] for op, a in entries.items()} for k, entries in state.items()}
            results.append({"step": step["step"], **result, "state_after": deepcopy(snapshot)})
        out["sequences"][name] = results
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.fixture), indent=2))
