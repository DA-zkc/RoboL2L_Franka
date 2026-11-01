"""Typed JSON for the public CaP boundary; never deserialize Python objects."""
from collections.abc import Mapping
import dataclasses
from enum import Enum
import math


def types():
    from cap_harness import contracts, errors
    return {name: value for module in (contracts, errors) for name, value in vars(module).items()
            if isinstance(value, type) and (dataclasses.is_dataclass(value) or issubclass(value, Enum))
            and value.__module__ == module.__name__}


def encode(value):
    import numpy as np
    from cap_harness.providers.wire import encode_numpy
    if isinstance(value, Enum):
        return {"enum": type(value).__name__, "value": value.value}
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(float(value)) else {"float": str(float(value))}
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.ndarray):
        if value.dtype.hasobject:
            raise ValueError("object arrays are forbidden")
        return {"array": encode_numpy(value)}
    if dataclasses.is_dataclass(value):
        name = type(value).__name__
        if name not in types():
            raise ValueError(f"unsupported public type: {name}")
        return {"type": name, "fields": {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}}
    if isinstance(value, Mapping):
        return {"map": {str(k): encode(v) for k, v in value.items()}}
    if isinstance(value, (tuple, list)):
        return {"sequence": [encode(x) for x in value], "tuple": isinstance(value, tuple)}
    raise ValueError(f"unsupported wire value: {type(value).__name__}")


def decode(value):
    from cap_harness.providers.wire import decode_numpy
    if not isinstance(value, dict):
        return value
    if "array" in value:
        return decode_numpy(value["array"])
    if "enum" in value:
        cls = types().get(value["enum"])
        if cls is None:
            raise ValueError("unknown enum type")
        if not issubclass(cls, Enum):
            raise ValueError("not an enum")
        return cls(value["value"])
    if "type" in value:
        cls = types().get(value["type"])
        if cls is None:
            raise ValueError("unknown contract type")
        if not dataclasses.is_dataclass(cls):
            raise ValueError("not a contract")
        return cls(**{k: decode(v) for k, v in value["fields"].items()})
    if "map" in value:
        return {k: decode(v) for k, v in value["map"].items()}
    if "sequence" in value:
        seq = [decode(x) for x in value["sequence"]]
        return tuple(seq) if value.get("tuple") else seq
    if "float" in value and value["float"] in ("nan", "inf", "-inf"):
        return float(value["float"])
    raise ValueError("unknown wire object")
