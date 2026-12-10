"""Write and merge parquet tables."""

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


class ParquetTableStore:
    """Write a list of row dicts to one parquet file.

    The write goes to a temporary file first.
    The temporary file replaces the destination after the write succeeds.
    """

    def write(self, path: Path, rows: list[dict], schema: pa.Schema) -> None:
        """Replace path with the rows."""
        path.parent.mkdir(parents=True, exist_ok=True)
        table = pa.Table.from_pylist(rows, schema=schema)
        partial = path.with_name(path.name + ".tmp")
        try:
            pq.write_table(table, partial, compression="zstd")
            partial.replace(path)
        except Exception:
            partial.unlink(missing_ok=True)
            raise

    def merge_by_key(
        self,
        path: Path,
        rows: list[dict],
        schema: pa.Schema,
        key: str,
    ) -> None:
        """Upsert rows into an existing table.

        key is the column that identifies a row.
        A new row replaces an old row with the same key.
        The merged table is sorted by that key.
        """
        merged: dict[str, dict] = {}
        if path.exists():
            for old in pq.read_table(path).to_pylist():
                merged[str(old[key])] = old
        for row in rows:
            merged[str(row[key])] = row
        ordered = [merged[name] for name in sorted(merged)]
        self.write(path, ordered, schema)


class ParquetAppender:
    """Append row batches to one parquet file.

    The writer opens on the first non-empty batch.
    close finishes the file footer.
    A caller uses this for a live session that flushes more than once.
    """

    def __init__(self, path: Path, schema: pa.Schema) -> None:
        self._path = path
        self._schema = schema
        self._writer: pq.ParquetWriter | None = None

    def write(self, rows: list[dict]) -> None:
        """Append rows. An empty list does not open the file."""
        if not rows:
            return
        if self._writer is None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._writer = pq.ParquetWriter(
                self._path, self._schema, compression="zstd"
            )
        table = pa.Table.from_pylist(rows, schema=self._schema)
        self._writer.write_table(table)

    def close(self) -> None:
        """Close the writer when it was opened."""
        if self._writer is not None:
            self._writer.close()
            self._writer = None
