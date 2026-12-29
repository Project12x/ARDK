"""Lossless, length-delimited updates for a resident buffer of 16-bit words."""


def encode_word_delta(previous: bytes, current: bytes) -> bytes:
    """Encode equal, nonempty buffers of up to 65535 complete words.

    Records are big-endian u16 skip and positive copy counts in words,
    relative to the previous record's end, then verbatim current bytes.
    Supply len(result) // 2 separately. There is no terminator.
    """
    if not isinstance(previous, bytes) or not isinstance(current, bytes):
        raise TypeError("word delta requires bytes")
    if len(previous) != len(current) or not 0 < len(current) <= 2 * 65535 or len(current) % 2:
        raise ValueError("expected equal buffers of 1..65535 whole words")

    result = bytearray()
    cursor = 0
    start = end = 0

    def emit() -> None:
        result.extend(((start - cursor) // 2).to_bytes(2, "big"))
        result.extend(((end - start) // 2).to_bytes(2, "big"))
        result.extend(current[start:end])

    for pos in range(0, len(current), 2):
        if previous[pos:pos + 2] == current[pos:pos + 2]:
            continue
        # Copying up to four unchanged bytes costs at most one new header.
        if end and pos - end > 4:
            emit()
            cursor = end
        if end == cursor:
            start = pos
        end = pos + 2
    if end:
        emit()
    if len(result) > 2 * 65535:
        raise ValueError("encoded delta exceeds 65535 words")
    return bytes(result)
