# From observation positions to a picklist

`inventory` freezes the configuration and known class labels. `exposure` normalizes scanner rows into one ordered set of facts per registered tile. `population` reduces complete or partial batches into counts, while emitting the sequence ordered by the manifest and maintaining a separate identity for physical evidence. A covered position has no positive observation. An unreported tile is still missing.

`alphabet` interprets installed word tables and validates canonical tables for mobile readers. `cassette` seals the words into the binary body and sets the exact useful bit count. A prefix may end in zero. Only trailing bits after the header's useful count are fill. A checksum protects the entire byte frame and a separate sequence fingerprint verifies the relationship between decoded labels and the ordered list of positions.

`shelf` uses transactions for multiple scan submissions and provides independently stored cassette and device output records. A conflicting tile aborts all writes in the request. Mount and tape serials are immutable after adoption. The receipt key adds a physical desk to the case and cassette serial. The shelf validates submitted cassette bytes against the frozen membership and ordered observations.

`readers` loads the file, checks its local slot capacity and its installed formats, and replays the payload. Sorting walks the physically ordered positions, assigning a drawer based on each actual decoded legend label. The result contains per-drawer loads and the tape checksum, allowing store workers to reconcile a rack without recreating the scanner state. An unsupported frame leaves the desk without a receipt.
