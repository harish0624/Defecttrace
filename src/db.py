
import sqlite3
import json
import uuid
import pandas as pd

from pathlib import Path
from src.data_loader import load_all


ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = ROOT_DIR / "database" / "defecttrace.db"


def get_connection():

    DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    conn = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def initialize_database():

    conn = get_connection()

    conn.executescript("""

    CREATE TABLE IF NOT EXISTS inspection_records (
        board_id TEXT PRIMARY KEY,
        timestamp TEXT,
        line TEXT,
        shift TEXT,
        operator_id TEXT,
        batch_id TEXT,
        param_id TEXT,
        aoi_result TEXT,
        defect_type TEXT,
        defect_location TEXT,
        stencil_age_hrs REAL,
        squeegee_pressure_kgf REAL,
        reflow_peak_temp_c REAL,
        reflow_zone4_temp_c REAL,
        belt_speed_cm_min REAL,
        placement_offset_um REAL,
        humidity_pct REAL,
        ambient_temp_c REAL,
        supplier_id TEXT,
        is_defect INTEGER
    );

    CREATE TABLE IF NOT EXISTS suppliers (
        supplier_id TEXT PRIMARY KEY,
        name TEXT,
        country TEXT,
        historical_ppm REAL,
        on_time_rate REAL
    );

    CREATE TABLE IF NOT EXISTS operators (
        operator_id TEXT PRIMARY KEY,
        name TEXT,
        experience_years REAL
    );

    CREATE TABLE IF NOT EXISTS batches (
        batch_id TEXT PRIMARY KEY,
        component TEXT,
        supplier_id TEXT,
        received_date TEXT,
        qty INTEGER
    );

    CREATE TABLE IF NOT EXISTS past_cases (
        case_id TEXT PRIMARY KEY,
        date TEXT,
        line TEXT,
        defect_type TEXT,
        root_cause TEXT,
        capa_taken TEXT,
        outcome TEXT
    );

    CREATE TABLE IF NOT EXISTS capa_log (
        capa_id TEXT PRIMARY KEY,
        date TEXT,
        line TEXT,
        action TEXT,
        owner_team TEXT
    );

    CREATE TABLE IF NOT EXISTS investigations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        investigation_id TEXT UNIQUE NOT NULL,
        board_id TEXT,
        status TEXT DEFAULT 'Pending',
        summary TEXT,
        root_cause TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS agent_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        investigation_id TEXT NOT NULL,
        agent_name TEXT NOT NULL,
        status TEXT,
        output TEXT,
        execution_time REAL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS corrective_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        investigation_id TEXT NOT NULL,
        action TEXT NOT NULL,
        responsible_department TEXT,
        priority TEXT,
        status TEXT DEFAULT 'Proposed',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE INDEX IF NOT EXISTS idx_inspection_batch
    ON inspection_records(batch_id);

    CREATE INDEX IF NOT EXISTS idx_inspection_defect
    ON inspection_records(defect_type);

    CREATE INDEX IF NOT EXISTS idx_inspection_line
    ON inspection_records(line);

    CREATE INDEX IF NOT EXISTS idx_investigation_board
    ON investigations(board_id);

    """)

    conn.commit()
    conn.close()


def import_manufacturing_data():

    initialize_database()

    df, tables = load_all()

    df = df.copy()

    df["timestamp"] = (
        df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    )

    df["is_defect"] = df["is_defect"].astype(int)

    conn = get_connection()

    try:

        raw_tables = {
            "inspection_records": df,
            "suppliers": tables["suppliers"],
            "operators": tables["operators"],
            "batches": tables["batches"],
            "past_cases": tables["past_cases"],
            "capa_log": tables["capa_log"]
        }

        for table_name, dataframe in raw_tables.items():

            dataframe = dataframe.copy()

            for column in dataframe.columns:

                if hasattr(dataframe[column].dtype, "kind") and (
                    dataframe[column].dtype.kind == "M"
                ):

                    dataframe[column] = (
                        dataframe[column].astype(str)
                    )

            dataframe = dataframe.astype(object).where(
                dataframe.notna(),
                None
            )

            conn.execute(
                f"DELETE FROM {table_name}"
            )

            dataframe.to_sql(
                table_name,
                conn,
                if_exists="append",
                index=False
            )

        conn.commit()

        print("Manufacturing data imported successfully!")

        for table_name in raw_tables:

            count = conn.execute(
                f"SELECT COUNT(*) FROM {table_name}"
            ).fetchone()[0]

            print(f"{table_name}: {count} records")

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()


def get_batch_records(batch_id):

    conn = get_connection()

    try:

        rows = conn.execute(
            """
            SELECT *
            FROM inspection_records
            WHERE batch_id = ?
            """,
            (batch_id,)
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


def get_board_record(board_id):

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT *
            FROM inspection_records
            WHERE board_id = ?
            """,
            (board_id,)
        ).fetchone()

        return dict(row) if row else None

    finally:
        conn.close()


def create_investigation(board_id):

    investigation_id = (
        "INV-" + uuid.uuid4().hex[:8].upper()
    )

    conn = get_connection()

    try:

        conn.execute(
            """
            INSERT INTO investigations (
                investigation_id,
                board_id,
                status
            )
            VALUES (?, ?, ?)
            """,
            (
                investigation_id,
                board_id,
                "Running"
            )
        )

        conn.commit()

        return investigation_id

    finally:
        conn.close()


def log_agent_result(
    investigation_id,
    agent_name,
    status,
    output,
    execution_time=0
):

    conn = get_connection()

    try:

        if not isinstance(output, str):

            output = json.dumps(
                output,
                default=str
            )

        conn.execute(
            """
            INSERT INTO agent_logs (
                investigation_id,
                agent_name,
                status,
                output,
                execution_time
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                investigation_id,
                agent_name,
                status,
                output,
                execution_time
            )
        )

        conn.commit()

    finally:
        conn.close()


def fetch_all(query, params=()):

    conn = get_connection()

    try:

        rows = conn.execute(
            query,
            params
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()

def load_analysis_data():
    conn = get_connection()

    try:
        df = pd.read_sql_query(
            "SELECT * FROM inspection_records", conn
        )

        df["timestamp"] = pd.to_datetime(
            df["timestamp"], errors="coerce"
        )

        df["is_defect"] = (
            df["is_defect"].fillna(0).astype(bool)
        )

        tables = {}

        for name in [
            "suppliers",
            "operators",
            "batches",
            "past_cases",
            "capa_log"
        ]:
            tables[name] = pd.read_sql_query(
                f"SELECT * FROM {name}", conn
            )

        tables["past_cases"]["date"] = pd.to_datetime(
            tables["past_cases"]["date"], errors="coerce"
        )

        tables["capa_log"]["date"] = pd.to_datetime(
            tables["capa_log"]["date"], errors="coerce"
        )

        tables["batches"]["received_date"] = pd.to_datetime(
            tables["batches"]["received_date"], errors="coerce"
        )

        return df, tables

    finally:
        conn.close()
