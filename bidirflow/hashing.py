"""Vectorised 64-bit hashing used by every sketch.

Accounts are mapped to uint64 ids; an unordered account pair (plus the asset it
moves) is mapped to a single key, and the direction of the transfer becomes a
sign. That sign is what lets one Count-Sketch track the *net* flow of a pair.
"""

import hashlib

import numpy as np

_U = np.uint64


def splitmix64(x):
    """SplitMix64 finaliser on a uint64 array (wrap-around arithmetic)."""
    x = np.asarray(x, dtype=np.uint64)
    with np.errstate(over="ignore"):
        x = x + _U(0x9E3779B97F4A7C15)
        x = (x ^ (x >> _U(30))) * _U(0xBF58476D1CE4E5B9)
        x = (x ^ (x >> _U(27))) * _U(0x94D049BB133111EB)
    return x ^ (x >> _U(31))


def addr_to_id(addrs):
    """Ethereum addresses (hex strings) -> uint64 ids (low 64 bits of the address)."""
    return np.fromiter((int(a[-16:], 16) for a in addrs), dtype=np.uint64, count=len(addrs))


def str_to_id(names):
    """Arbitrary account names (e.g. bank account numbers) -> uint64 ids."""
    return np.fromiter(
        (int.from_bytes(hashlib.blake2b(str(n).encode(), digest_size=8).digest(), "little") for n in names),
        dtype=np.uint64, count=len(names))


def _asset_salt(asset):
    return splitmix64(np.asarray(asset, dtype=np.uint64) + _U(0x5EED))


def pair_keys(src, dst, asset):
    """Key of the unordered pair {src, dst} for one asset, and the transfer's sign.

    sign = +1 when the transfer goes from the smaller id to the larger id, -1 otherwise.
    """
    src = np.asarray(src, dtype=np.uint64)
    dst = np.asarray(dst, dtype=np.uint64)
    lo = np.minimum(src, dst)
    hi = np.maximum(src, dst)
    keys = splitmix64(splitmix64(lo ^ _asset_salt(asset)) ^ hi)
    signs = np.where(src == lo, 1.0, -1.0)
    return keys, signs


def directed_keys(src, dst, asset):
    """Key of the directed edge src -> dst for one asset (used by baselines)."""
    src = np.asarray(src, dtype=np.uint64)
    dst = np.asarray(dst, dtype=np.uint64)
    return splitmix64(splitmix64(src ^ _asset_salt(asset)) + dst)


def node_keys(node, asset):
    """Key of (account, asset)."""
    return splitmix64(np.asarray(node, dtype=np.uint64) ^ _asset_salt(asset) ^ _U(0xA11CE))


def row_hash(keys, seed):
    return splitmix64(keys ^ _U(seed))
