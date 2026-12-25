# Ordered single-field segments

A disk writer can use a compact directory when a chunk has at least 4,096
documents, no deletes, no typed schema, the default analyzer and one identical
text field name of at most 23 bytes. Each document may also have an opaque
stored string. Tags and numbers require the general directory. IDs must be
strictly increasing, ASCII and a fixed width of 1–256 bytes.

## Reading and writing

The segment and `CURRENT` set bit `0x01000000` on layout 3. Older readers
reject the required extension. A transaction can mix general and compact
segments. The manifest keeps this guard across incremental updates; a full
rewrite recomputes it. `compact` preserves increasing ID order for disjoint
ranges. Eligibility is checked again for each output chunk.

For an index that starts with disjoint flat ranges in increasing ID order,
an update need only store the newer live IDs in a hash map. On open, each
newer ID or deletion masks the matching base row. Point reads consult the
map first, then the still-visible base rows. A full rewrite with up to
262,144 live edits sorts their map slots and merges them into the ordered
stream. Larger edits use the ordinary segment traversal. A suffix merge
still preserves deletes needed to hide older documents.

The directory uses little-endian integers. Its first 32 bytes contain the
generation (u64), the end of the postings, the FST length and CRC32, the row
and word counts (five u32s), the ID layout and the number of common codes
(two u16s). The field name follows as a length-prefixed UTF-8 string.
The remaining sections, in order, are:

1. Up to 127 common u16 ordinals. Select from the first 32,768 terms by
   descending document frequency, then by ascending ordinal.
2. The low nine bits of the ID layout give the byte width. With the high
   bits zero, concatenate every ID. Otherwise the high bits give the width
   of a consecutive decimal suffix (1–18 digits, ID width at most 23).
   Store the first ID only. The reader checks that the last number fits
   without carrying into the prefix. Gaps require literal IDs.
3. Three u32s per row: exclusive record end shifted left one bit with a
   gzip flag in the low bit, CRC32 over ID and record bytes, token count.
4. Four u32s per term: exclusive posting end, document frequency, CRC32
   of the posting list and exclusive word end within the vocabulary.
5. The concatenated UTF-8 vocabulary. All word ends must lie on character
   boundaries and words must be strictly increasing in byte order.

Posting and record ends are offsets into the data region after the directory.
The reader checks boundaries, order, counts, code selection and the FST
checksum when opening. It keeps lengths contiguous, reads term offsets from
the mapping and checks posting and record checksums on access. `verify`
also rebuilds the canonical FST and reads every posting list and record.

A record beginning with byte `3` holds the original text byte count, a
space-delimited sequence of codes, then the ordinary length-prefixed
stored string. Each code reconstructs one word; insert one ASCII space
between codes. Codes 0–126 select common words. A high bit introduces a
two-byte big-endian ordinal with that bit removed. Code 127 escapes one
length-prefixed literal, including an empty literal for repeated or trailing
spaces. Only exact surface strings use the dictionary. This preserves
case, punctuation, non-ASCII text and whitespace. The writer also supports
ordinary standalone records and compares larger payloads with gzip.

## Search

For disjoint ordered ID ranges, a named single-field term or disjunction
can rank `(range, row)` pairs and materialize the IDs on the final page.
Field length and frequency select reusable BM25 factors. A bitmap tracks
the touched rows in each 4,096-row window, including rows with score zero.
Top-k can skip windows with a losing upper bound. Highly skewed list sizes
fall back to the existing [MaxScore collector](execution.md). Exact counts
still include losing rows.

Two distinct terms at fixed phrase positions use an ordered intersection.
Short position lists can be matched with shifted bit sets. Other cases
retain explicit positions, including repeated terms and slop. The scoring
and membership tests compare disk results with the general in-memory path.
