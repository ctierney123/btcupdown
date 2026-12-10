"""Label taker and maker rows that share a transaction hash."""


class LiquidityRoleLabeler:
    """Mark which wallet was the aggressor.

    The taker list comes from taker_only=true.
    The second list comes from taker_only=false and contains both sides.
    A wallet already present on the taker list is not stored again.
    The remaining wallets on that transaction are makers.
    """

    def label(self, taker_rows: list[dict], other_rows: list[dict] | None) -> list[dict]:
        """Return taker rows plus maker rows that are not already present."""
        labeled: list[dict] = []
        taker_keys: set[tuple[str, str]] = set()
        for raw in taker_rows:
            row = dict(raw)
            row["liquidity_role"] = "taker"
            labeled.append(row)
            taker_keys.add((row["transaction_hash"], row["proxy_wallet"]))
        if other_rows:
            labeled.extend(self._makers(other_rows, taker_keys))
        return self._dedupe(labeled)

    def _makers(self, other_rows: list[dict], taker_keys: set[tuple[str, str]]) -> list[dict]:
        """Copy rows whose wallet was not the taker on that transaction."""
        makers: list[dict] = []
        for raw in other_rows:
            key = (raw["transaction_hash"], raw["proxy_wallet"])
            if key in taker_keys:
                continue
            row = dict(raw)
            row["liquidity_role"] = "maker"
            makers.append(row)
        return makers

    def _dedupe(self, rows: list[dict]) -> list[dict]:
        """Drop a repeated wallet on the same transaction and role."""
        seen: set[tuple[str, str, str]] = set()
        unique: list[dict] = []
        for row in rows:
            key = (row["transaction_hash"], row["proxy_wallet"], row["liquidity_role"])
            if key in seen:
                continue
            seen.add(key)
            unique.append(row)
        return unique
