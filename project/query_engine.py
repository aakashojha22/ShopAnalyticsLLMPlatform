"""
DuckDB query layer over the Hive-partitioned Parquet dataset.

Usage:
    qe = QueryEngine()
    df = qe.query("SELECT region, AVG(osa) FROM shop_audits WHERE company_id IN ('C001') GROUP BY region")
"""
from pathlib import Path
import duckdb
import pandas as pd

PARQUET_ROOT = Path(__file__).parent / "data" / "parquet" / "shop_audits"


class DataNotReadyError(RuntimeError):
    """Raised when the Parquet dataset hasn't been generated yet."""


class QueryEngine:
    """
    Thin wrapper around an in-memory DuckDB connection that exposes the
    Parquet dataset as a SQL view named `shop_audits`.
    """

    def __init__(self, parquet_root: Path = PARQUET_ROOT):
        self.parquet_root = Path(parquet_root)
        self._con = None

    @property
    def con(self):
        if self._con is None:
            self._con = self._build_connection()
        return self._con

    def _build_connection(self):
        if not self.parquet_root.exists() or not any(self.parquet_root.glob("**/*.parquet")):
            raise DataNotReadyError(
                f"No Parquet files found under {self.parquet_root}. "
                f"Generate the dataset first: python scripts/generate_large_parquet.py"
            )
        con = duckdb.connect(database=":memory:")
        # Register the partitioned dataset as a view
        glob = str(self.parquet_root / "**/*.parquet").replace("'", "''")
        con.execute(f"""
            CREATE OR REPLACE VIEW shop_audits AS
            SELECT * FROM read_parquet('{glob}', hive_partitioning=true)
        """)
        return con

    def query(self, sql: str, max_rows: int = 10_000) -> pd.DataFrame:
        """Run a SELECT and return at most max_rows rows as a DataFrame."""
        df = self.con.execute(sql).fetch_df()
        if len(df) > max_rows:
            df = df.head(max_rows)
        return df

    def schema_summary(self) -> str:
        """Return a compact text summary of the shop_audits schema for prompts."""
        rows = self.con.execute("DESCRIBE shop_audits").fetchall()
        lines = [f"  - {r[0]}  ({r[1]})" for r in rows]
        return "Table: shop_audits\n" + "\n".join(lines)


# Singleton — one connection per Flask process
_engine = None
def get_engine() -> QueryEngine:
    global _engine
    if _engine is None:
        _engine = QueryEngine()
    return _engine
