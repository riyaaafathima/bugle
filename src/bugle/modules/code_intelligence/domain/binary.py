BINARY_SNIFF_BYTES = 8000


def looks_binary(sample: bytes) -> bool:
    """Classify content from its first bytes, the way Git does: a NUL means binary.

    Callers should pass at most ``BINARY_SNIFF_BYTES`` from the start of the file.
    UTF-16 and UTF-32 text contains NULs and is therefore treated as binary.
    """
    return b"\x00" in sample
